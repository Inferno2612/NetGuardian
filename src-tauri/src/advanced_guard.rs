//! Расширенная read-only-диагностика Claude.
//!
//! Наблюдение не завершает процессы, не останавливает службы и не меняет WFP.
//! В интерфейс попадают только компоненты, для которых найдена связь с пакетом,
//! деревом процессов Claude или событиями запуска. Снимок не сохраняется на диск.

use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager, State};
use tokio::sync::{Mutex, MutexGuard};

use crate::claude_guard::{package_from_path, scan_claude, DiagnosticSnapshot};
use crate::AppState;

const OBSERVATION_SECONDS: u64 = 15;
const MAX_LAUNCH_EVENTS: usize = 500;

#[derive(Debug, Clone, Serialize)]
pub struct ServiceEvidence {
    pub name: String,
    pub display_name: String,
    pub state: String,
    pub start_mode: String,
    pub process_id: u32,
    pub executable_path: Option<String>,
    pub required_services: Vec<String>,
    pub dependent_services: Vec<String>,
    /// confirmed — путь/служба Claude; probable — связь с деревом или событием.
    pub relation: String,
    pub evidence: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct LaunchEvent {
    pub process_name: String,
    pub process_id: u32,
    pub parent_process_id: u32,
    pub executable_path: Option<String>,
    pub observed_at: u64,
    pub relation: String,
    pub evidence: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct NetworkEvidence {
    pub protocol: String,
    pub state: String,
    pub local_address: String,
    pub local_port: u16,
    pub remote_address: String,
    pub remote_port: u16,
    pub owner_process_id: u32,
    pub process_name: String,
    pub relation: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct AdvancedSnapshot {
    pub captured_at: u64,
    pub observation_seconds: u64,
    pub initial_process_count: usize,
    /// manual | startup | schedule — только источник запуска диагностики.
    pub trigger: String,
    pub snapshot: DiagnosticSnapshot,
    pub services: Vec<ServiceEvidence>,
    pub launch_events: Vec<LaunchEvent>,
    pub connections: Vec<NetworkEvidence>,
    pub warnings: Vec<String>,
}

#[derive(Debug, Deserialize)]
struct RawService {
    name: String,
    #[serde(default)]
    display_name: String,
    #[serde(default)]
    state: String,
    #[serde(default)]
    start_mode: String,
    #[serde(default)]
    process_id: u32,
    executable_path: Option<String>,
    #[serde(default)]
    required_services: Vec<String>,
    #[serde(default)]
    dependent_services: Vec<String>,
}

#[derive(Debug, Deserialize)]
struct RawLaunchEvent {
    process_name: String,
    process_id: u32,
    parent_process_id: u32,
    executable_path: Option<String>,
    observed_at: u64,
}

#[derive(Debug, Deserialize)]
struct RawTcpConnection {
    #[serde(default)]
    state: String,
    #[serde(default)]
    local_address: String,
    #[serde(default)]
    local_port: u16,
    #[serde(default)]
    remote_address: String,
    #[serde(default)]
    remote_port: u16,
    owning_process: u32,
}

#[derive(Debug, Deserialize)]
struct RawUdpEndpoint {
    #[serde(default)]
    local_address: String,
    #[serde(default)]
    local_port: u16,
    owning_process: u32,
}

#[derive(Debug, Deserialize)]
struct RawCapture {
    #[serde(default)]
    services: Vec<RawService>,
    #[serde(default)]
    launch_events: Vec<RawLaunchEvent>,
    #[serde(default)]
    tcp: Vec<RawTcpConnection>,
    #[serde(default)]
    udp: Vec<RawUdpEndpoint>,
    #[serde(default)]
    warnings: Vec<String>,
}

fn path_key(path: &str) -> String {
    path.trim().replace('/', "\\").to_lowercase()
}

fn belongs_to_claude_package(path: Option<&str>) -> bool {
    path.and_then(|path| package_from_path(Path::new(path)))
        .is_some()
}

const CAPTURE_SCRIPT: &str = r#"
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$duration = __DURATION__
$source = 'NetGuardian-Claude-' + [guid]::NewGuid().ToString('N')
$launchEvents = [System.Collections.Generic.List[object]]::new()
$warnings = [System.Collections.Generic.List[string]]::new()
$registered = $false

function Record-LaunchEvent($evt) {
    if ($script:launchEvents.Count -ge 500) { return }
    $e = $evt.SourceEventArgs.NewEvent
    $processId = [uint32]$e.ProcessID
    $live = Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction SilentlyContinue
    $script:launchEvents.Add([pscustomobject]@{
        process_name = [string]$e.ProcessName
        process_id = $processId
        parent_process_id = [uint32]$e.ParentProcessID
        executable_path = if ($null -ne $live) { $live.ExecutablePath } else { $null }
        observed_at = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    }) | Out-Null
}

try {
    try {
        $registration = Register-CimIndicationEvent -ClassName Win32_ProcessStartTrace -SourceIdentifier $source
        $registered = $true
    } catch {
        $warnings.Add('Журнал запусков недоступен (обычно нужны права администратора): ' + $_.Exception.Message) | Out-Null
    }

    if ($registered) {
        $deadline = [DateTime]::UtcNow.AddSeconds($duration)
        while ([DateTime]::UtcNow -lt $deadline) {
            $evt = Wait-Event -SourceIdentifier $source -Timeout 1 -ErrorAction SilentlyContinue
            if ($null -ne $evt) {
                Record-LaunchEvent $evt
                Remove-Event -EventIdentifier $evt.EventIdentifier -ErrorAction SilentlyContinue
            }
        }
    } else {
        Start-Sleep -Seconds $duration
    }
} finally {
    if ($registered) {
        while ($true) {
            $pending = Get-Event -SourceIdentifier $source -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($null -eq $pending) { break }
            Record-LaunchEvent $pending
            Remove-Event -EventIdentifier $pending.EventIdentifier -ErrorAction SilentlyContinue
        }
        Unregister-Event -SourceIdentifier $source -ErrorAction SilentlyContinue
    }
}

$services = @()
try {
    $graph = @{}
    Get-Service -ErrorAction SilentlyContinue | ForEach-Object {
        $graph[$_.Name] = [pscustomobject]@{
            required = @($_.RequiredServices | ForEach-Object { $_.Name })
            dependent = @($_.DependentServices | ForEach-Object { $_.Name })
        }
    }
    $services = @(Get-CimInstance Win32_Service -ErrorAction Stop | ForEach-Object {
        $rawPath = [string]$_.PathName
        $exePath = $null
        if ($rawPath -match '^\s*"([^"]+\.exe)"') {
            $exePath = $matches[1]
        } elseif ($rawPath -match '^\s*(.*?\.exe)(?:\s|$)') {
            $exePath = $matches[1]
        }
        $required = @()
        $dependent = @()
        if ($graph.ContainsKey($_.Name)) {
            $required = $graph[$_.Name].required
            $dependent = $graph[$_.Name].dependent
        }
        [pscustomobject]@{
            name = [string]$_.Name
            display_name = [string]$_.DisplayName
            state = [string]$_.State
            start_mode = [string]$_.StartMode
            process_id = [uint32]$_.ProcessId
            executable_path = $exePath
            required_services = @($required)
            dependent_services = @($dependent)
        }
    })
} catch {
    $warnings.Add('Не удалось прочитать карту служб: ' + $_.Exception.Message) | Out-Null
}

$tcp = @()
try {
    $tcp = @(Get-NetTCPConnection -ErrorAction Stop | ForEach-Object {
        [pscustomobject]@{
            state = [string]$_.State
            local_address = [string]$_.LocalAddress
            local_port = [uint16]$_.LocalPort
            remote_address = [string]$_.RemoteAddress
            remote_port = [uint16]$_.RemotePort
            owning_process = [uint32]$_.OwningProcess
        }
    })
} catch {
    $warnings.Add('Не удалось прочитать TCP-соединения: ' + $_.Exception.Message) | Out-Null
}

$udp = @()
try {
    $udp = @(Get-NetUDPEndpoint -ErrorAction Stop | ForEach-Object {
        [pscustomobject]@{
            local_address = [string]$_.LocalAddress
            local_port = [uint16]$_.LocalPort
            owning_process = [uint32]$_.OwningProcess
        }
    })
} catch {
    $warnings.Add('Не удалось прочитать UDP-конечные точки: ' + $_.Exception.Message) | Out-Null
}

[pscustomobject]@{
    services = @($services)
    launch_events = @($launchEvents)
    tcp = @($tcp)
    udp = @($udp)
    warnings = @($warnings)
} | ConvertTo-Json -Depth 6 -Compress
"#;

#[cfg(windows)]
fn run_capture() -> Result<RawCapture, String> {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;

    let root = std::env::var_os("SystemRoot").unwrap_or_else(|| r"C:\Windows".into());
    let powershell = Path::new(&root)
        .join("System32")
        .join("WindowsPowerShell")
        .join("v1.0")
        .join("powershell.exe");
    let script = CAPTURE_SCRIPT.replace("__DURATION__", &OBSERVATION_SECONDS.to_string());
    let output = std::process::Command::new(powershell)
        .args([
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            &script,
        ])
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(|error| format!("Не удалось запустить PowerShell для диагностики: {error}"))?;
    if !output.status.success() {
        let error = String::from_utf8_lossy(&output.stderr);
        return Err(format!(
            "Расширенный снимок завершился с ошибкой: {}",
            error.trim()
        ));
    }
    serde_json::from_slice(&output.stdout)
        .map_err(|error| format!("Не удалось разобрать результат расширенного снимка: {error}"))
}

#[cfg(not(windows))]
fn run_capture() -> Result<RawCapture, String> {
    Err("Расширенная диагностика доступна только в Windows".into())
}

fn advanced_snapshot() -> Result<AdvancedSnapshot, String> {
    let before = scan_claude();
    let capture = run_capture()?;
    let after = scan_claude();

    let mut root_pids = HashSet::new();
    let mut known_pids = HashSet::new();
    let mut core_paths = HashSet::new();
    let mut process_names = HashMap::<u32, String>::new();
    for snapshot in [&before, &after] {
        for process in &snapshot.processes {
            known_pids.insert(process.process_id);
            process_names.insert(process.process_id, process.name.clone());
            if process.relation == "core" {
                root_pids.insert(process.process_id);
                if let Some(path) = &process.executable_path {
                    core_paths.insert(path_key(path));
                }
            }
        }
    }

    // Сначала восстанавливаем только доказанные цепочки событий. Повторные
    // проходы нужны для внучатых процессов, чей родитель уже завершился.
    let mut launch_events = Vec::new();
    let mut launch_pids = HashSet::new();
    let mut confirmed_launch_pids = HashSet::new();
    let mut raw_events = capture.launch_events;
    raw_events.sort_by_key(|event| (event.observed_at, event.process_id));
    raw_events.truncate(MAX_LAUNCH_EVENTS);
    let mut remaining = raw_events;
    loop {
        let mut next = Vec::new();
        let mut progressed = false;
        for event in remaining {
            let in_package = belongs_to_claude_package(event.executable_path.as_deref());
            let parent_known = known_pids.contains(&event.parent_process_id)
                || launch_pids.contains(&event.parent_process_id);
            if !in_package && !parent_known {
                next.push(event);
                continue;
            }
            let (relation, evidence) = if in_package {
                confirmed_launch_pids.insert(event.process_id);
                (
                    "confirmed".to_string(),
                    "Исполняемый файл принадлежит пакету Claude".to_string(),
                )
            } else {
                (
                    "probable".to_string(),
                    format!(
                        "Родительский PID {} связан с Claude",
                        event.parent_process_id
                    ),
                )
            };
            process_names.insert(event.process_id, event.process_name.clone());
            launch_pids.insert(event.process_id);
            launch_events.push(LaunchEvent {
                process_name: event.process_name,
                process_id: event.process_id,
                parent_process_id: event.parent_process_id,
                executable_path: event.executable_path,
                observed_at: event.observed_at,
                relation,
                evidence,
            });
            progressed = true;
        }
        if !progressed {
            break;
        }
        remaining = next;
    }

    let known_services: HashSet<String> = after
        .services
        .iter()
        .map(|service| service.name.to_lowercase())
        .collect();
    let mut services = Vec::new();
    let mut confirmed_service_pids = HashSet::new();
    let mut probable_service_pids = HashSet::new();
    for service in capture.services {
        let package_path = belongs_to_claude_package(service.executable_path.as_deref());
        let observed_path = service
            .executable_path
            .as_deref()
            .map(path_key)
            .map(|path| core_paths.contains(&path))
            .unwrap_or(false);
        let root_pid = service.process_id != 0 && root_pids.contains(&service.process_id);
        let known_service = known_services.contains(&service.name.to_lowercase());
        let related_pid = service.process_id != 0
            && (known_pids.contains(&service.process_id)
                || launch_pids.contains(&service.process_id));
        let confirmed = package_path || observed_path || root_pid || known_service;
        if !confirmed && !related_pid {
            continue;
        }
        let (relation, evidence) = if confirmed {
            if service.process_id != 0 {
                confirmed_service_pids.insert(service.process_id);
            }
            let evidence = if package_path {
                "Путь службы находится внутри пакета Claude"
            } else if observed_path {
                "Путь совпадает с наблюдаемым процессом Claude"
            } else if known_service {
                "Служба подтверждена обычным снимком Claude"
            } else {
                "PID службы совпадает с корневым процессом Claude"
            };
            ("confirmed".to_string(), evidence.to_string())
        } else {
            if service.process_id != 0 {
                probable_service_pids.insert(service.process_id);
            }
            (
                "probable".to_string(),
                "PID службы найден в дереве или журнале запусков Claude".to_string(),
            )
        };
        process_names.insert(
            service.process_id,
            service
                .executable_path
                .as_deref()
                .and_then(|path| Path::new(path).file_name())
                .and_then(|name| name.to_str())
                .unwrap_or(&service.name)
                .to_string(),
        );
        services.push(ServiceEvidence {
            name: service.name,
            display_name: service.display_name,
            state: service.state,
            start_mode: service.start_mode,
            process_id: service.process_id,
            executable_path: service.executable_path,
            required_services: service.required_services,
            dependent_services: service.dependent_services,
            relation,
            evidence,
        });
    }
    services.sort_by(|a, b| a.name.cmp(&b.name));

    let mut connections = Vec::new();
    for tcp in capture.tcp {
        let relation = if confirmed_launch_pids.contains(&tcp.owning_process)
            || confirmed_service_pids.contains(&tcp.owning_process)
            || root_pids.contains(&tcp.owning_process)
        {
            "confirmed"
        } else if known_pids.contains(&tcp.owning_process)
            || launch_pids.contains(&tcp.owning_process)
            || probable_service_pids.contains(&tcp.owning_process)
        {
            "probable"
        } else {
            continue;
        };
        connections.push(NetworkEvidence {
            protocol: "TCP".into(),
            state: tcp.state,
            local_address: tcp.local_address,
            local_port: tcp.local_port,
            remote_address: tcp.remote_address,
            remote_port: tcp.remote_port,
            owner_process_id: tcp.owning_process,
            process_name: process_names
                .get(&tcp.owning_process)
                .cloned()
                .unwrap_or_else(|| "неизвестно".into()),
            relation: relation.into(),
        });
    }
    for udp in capture.udp {
        let relation = if confirmed_launch_pids.contains(&udp.owning_process)
            || confirmed_service_pids.contains(&udp.owning_process)
            || root_pids.contains(&udp.owning_process)
        {
            "confirmed"
        } else if known_pids.contains(&udp.owning_process)
            || launch_pids.contains(&udp.owning_process)
            || probable_service_pids.contains(&udp.owning_process)
        {
            "probable"
        } else {
            continue;
        };
        connections.push(NetworkEvidence {
            protocol: "UDP".into(),
            state: "bound".into(),
            local_address: udp.local_address,
            local_port: udp.local_port,
            remote_address: String::new(),
            remote_port: 0,
            owner_process_id: udp.owning_process,
            process_name: process_names
                .get(&udp.owning_process)
                .cloned()
                .unwrap_or_else(|| "неизвестно".into()),
            relation: relation.into(),
        });
    }
    connections.sort_by(|a, b| {
        (a.owner_process_id, &a.protocol, a.local_port).cmp(&(
            b.owner_process_id,
            &b.protocol,
            b.local_port,
        ))
    });

    Ok(AdvancedSnapshot {
        captured_at: after.captured_at,
        observation_seconds: OBSERVATION_SECONDS,
        initial_process_count: before.processes.len(),
        trigger: "manual".into(),
        snapshot: after,
        services,
        launch_events,
        connections,
        warnings: capture.warnings,
    })
}

#[derive(Debug, Clone, Serialize)]
pub struct SnapshotHistoryEntry {
    pub file_name: String,
    pub captured_at: u64,
    pub trigger: String,
    pub initial_process_count: usize,
    pub final_process_count: usize,
    pub service_count: usize,
    pub running_service_count: usize,
    pub launch_event_count: usize,
    pub connection_count: usize,
    pub has_activity: bool,
}

fn snapshots_dir() -> Result<PathBuf, String> {
    let path = netguardian_core::config::config_dir().join("snapshots");
    fs::create_dir_all(&path).map_err(|error| {
        format!(
            "Не удалось создать папку снимков {}: {error}",
            path.display()
        )
    })?;
    Ok(path)
}

fn save_snapshot(snapshot: &AdvancedSnapshot) -> Result<(), String> {
    let trigger: String = snapshot
        .trigger
        .chars()
        .map(|ch| if ch.is_ascii_alphanumeric() { ch } else { '-' })
        .collect();
    let path = snapshots_dir()?.join(format!("claude-{}-{trigger}.json", snapshot.captured_at));
    let tmp_path = path.with_extension("tmp");
    let data = serde_json::to_string_pretty(snapshot)
        .map_err(|error| format!("Не удалось сериализовать снимок: {error}"))?;
    fs::write(&tmp_path, data)
        .map_err(|error| format!("Не удалось записать снимок {}: {error}", tmp_path.display()))?;
    fs::rename(&tmp_path, &path)
        .map_err(|error| format!("Не удалось сохранить снимок {}: {error}", path.display()))
}

fn history_entry(path: &Path, value: &serde_json::Value) -> Option<SnapshotHistoryEntry> {
    let captured_at = value.get("captured_at")?.as_u64()?;
    let count = |key: &str| {
        value
            .get(key)
            .and_then(serde_json::Value::as_array)
            .map_or(0, Vec::len)
    };
    let final_process_count = value
        .pointer("/snapshot/processes")
        .and_then(serde_json::Value::as_array)
        .map_or(0, Vec::len);
    let running_service_count = value
        .get("services")
        .and_then(serde_json::Value::as_array)
        .map(|services| {
            services
                .iter()
                .filter(|service| {
                    service
                        .get("state")
                        .and_then(serde_json::Value::as_str)
                        .map(|state| state.eq_ignore_ascii_case("running"))
                        .unwrap_or(false)
                })
                .count()
        })
        .unwrap_or(0);
    let service_count = count("services");
    let launch_event_count = count("launch_events");
    let connection_count = count("connections");
    Some(SnapshotHistoryEntry {
        file_name: path.file_name()?.to_string_lossy().into_owned(),
        captured_at,
        trigger: value
            .get("trigger")
            .and_then(serde_json::Value::as_str)
            .unwrap_or("manual")
            .into(),
        initial_process_count: value
            .get("initial_process_count")
            .and_then(serde_json::Value::as_u64)
            .unwrap_or(0) as usize,
        final_process_count,
        service_count,
        running_service_count,
        launch_event_count,
        connection_count,
        has_activity: final_process_count > 0
            || running_service_count > 0
            || launch_event_count > 0
            || connection_count > 0,
    })
}

#[tauri::command]
pub fn claude_snapshot_history() -> Result<Vec<SnapshotHistoryEntry>, String> {
    let mut entries = Vec::new();
    for item in fs::read_dir(snapshots_dir()?)
        .map_err(|error| format!("Не удалось прочитать историю снимков: {error}"))?
    {
        let Ok(item) = item else { continue };
        let path = item.path();
        if !path
            .extension()
            .and_then(|extension| extension.to_str())
            .map(|extension| extension.eq_ignore_ascii_case("json"))
            .unwrap_or(false)
        {
            continue;
        }
        let Ok(data) = fs::read(&path) else { continue };
        let Ok(value) = serde_json::from_slice::<serde_json::Value>(&data) else {
            continue;
        };
        if let Some(entry) = history_entry(&path, &value) {
            entries.push(entry);
        }
    }
    entries.sort_by(|a, b| {
        b.captured_at
            .cmp(&a.captured_at)
            .then_with(|| b.file_name.cmp(&a.file_name))
    });
    Ok(entries)
}

#[tauri::command]
pub fn claude_open_snapshots_folder() -> Result<(), String> {
    let path = snapshots_dir()?;
    #[cfg(windows)]
    {
        std::process::Command::new("explorer.exe")
            .arg(&path)
            .spawn()
            .map_err(|error| format!("Не удалось открыть Проводник: {error}"))?;
        Ok(())
    }
    #[cfg(not(windows))]
    {
        let _ = path;
        Err("Открытие папки снимков пока доступно только в Windows".into())
    }
}

#[derive(Default)]
pub(crate) struct DiagnosticState {
    /// Один PowerShell-наблюдатель за раз: ручные и автоматические запуски
    /// сериализуются, чтобы не дублировать глобальную подписку на события.
    capture_lock: Mutex<()>,
    latest: std::sync::Mutex<Option<AdvancedSnapshot>>,
}

async fn run_and_store(
    state: &AppState,
    trigger: &str,
    _guard: MutexGuard<'_, ()>,
) -> Result<AdvancedSnapshot, String> {
    let mut snapshot = tauri::async_runtime::spawn_blocking(advanced_snapshot)
        .await
        .map_err(|error| format!("Задача расширенной диагностики прервана: {error}"))??;
    snapshot.trigger = trigger.into();
    if let Err(error) = save_snapshot(&snapshot) {
        // Диагностический результат важнее ошибки архивации: показываем его,
        // но явно сообщаем, что в историю на диск он не попал.
        snapshot.warnings.push(error);
    }
    *state.advanced.latest.lock().unwrap() = Some(snapshot.clone());
    Ok(snapshot)
}

#[tauri::command]
pub async fn claude_advanced_snapshot(
    state: State<'_, AppState>,
) -> Result<AdvancedSnapshot, String> {
    let guard = state.advanced.capture_lock.lock().await;
    run_and_store(&state, "manual", guard).await
}

#[tauri::command]
pub fn claude_latest_advanced_snapshot(state: State<'_, AppState>) -> Option<AdvancedSnapshot> {
    state.advanced.latest.lock().unwrap().clone()
}

fn automation_configuration(app: &AppHandle) -> (bool, u64, bool) {
    let state = app.state::<AppState>();
    let cfg = state.config.lock().unwrap();
    let interval = cfg.claude_snapshot_interval_minutes;
    let interval = if netguardian_core::config::is_valid_claude_snapshot_interval(interval) {
        interval
    } else {
        0
    };
    let wfp_ready = cfg.blocked_apps.iter().any(|app| {
        app.exe_name.eq_ignore_ascii_case("claude.exe") && app.enabled && app.wfp_enabled
    });
    (cfg.claude_snapshot_on_startup, interval, wfp_ready)
}

async fn run_automatic_capture(app: &AppHandle, trigger: &'static str) {
    let state = app.state::<AppState>();
    // Если пользователь уже запустил наблюдение вручную, автоматический запуск
    // не ставится в очередь: следующий плановый цикл состоится позже.
    let Ok(guard) = state.advanced.capture_lock.try_lock() else {
        return;
    };
    let _ = app.emit("claude-advanced-started", trigger);
    match run_and_store(&state, trigger, guard).await {
        Ok(snapshot) => {
            let _ = app.emit("claude-advanced-snapshot", &snapshot);
        }
        Err(error) => {
            let _ = app.emit("claude-advanced-error", error);
        }
    }
}

/// Фоновая автоматизация диагностики. Снимки остаются read-only: планировщик
/// не меняет профиль, не завершает процессы и не затрагивает WFP-фильтры.
pub(crate) async fn run_monitor(app: AppHandle) {
    let (on_startup, mut interval, mut wfp_ready) = automation_configuration(&app);
    let mut next_due = Instant::now() + Duration::from_secs(interval * 60);

    if on_startup && wfp_ready {
        run_automatic_capture(&app, "startup").await;
        next_due = Instant::now() + Duration::from_secs(interval * 60);
    }

    loop {
        tokio::time::sleep(Duration::from_secs(1)).await;
        let (_, new_interval, new_wfp_ready) = automation_configuration(&app);
        let now = Instant::now();

        // Изменение интервала или включение/выключение WFP начинает новый
        // полный период. Это исключает немедленный «нагоняющий» запуск.
        if new_interval != interval || new_wfp_ready != wfp_ready {
            interval = new_interval;
            wfp_ready = new_wfp_ready;
            next_due = now + Duration::from_secs(interval * 60);
        }

        if interval == 0 || !wfp_ready || now < next_due {
            continue;
        }

        run_automatic_capture(&app, "schedule").await;
        next_due = Instant::now() + Duration::from_secs(interval * 60);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn package_detection_is_version_and_machine_independent() {
        assert!(belongs_to_claude_package(Some(
            r"D:\Any User\WindowsApps\Claude_99.1.2.0_x64__otherpublisher\app\Claude.exe"
        )));
        assert!(!belongs_to_claude_package(Some(r"C:\Tools\node.exe")));
        assert!(!belongs_to_claude_package(None));
    }

    #[test]
    fn history_summary_distinguishes_clean_and_active_snapshots() {
        let path = Path::new("claude-123-startup.json");
        let clean = serde_json::json!({
            "captured_at": 123,
            "trigger": "startup",
            "initial_process_count": 4,
            "snapshot": { "processes": [] },
            "services": [{ "state": "Stopped" }],
            "launch_events": [],
            "connections": []
        });
        let entry = history_entry(path, &clean).expect("clean history entry");
        assert_eq!(entry.initial_process_count, 4);
        assert_eq!(entry.final_process_count, 0);
        assert_eq!(entry.service_count, 1);
        assert!(!entry.has_activity);

        let active = serde_json::json!({
            "captured_at": 124,
            "snapshot": { "processes": [] },
            "services": [{ "state": "Running" }],
            "launch_events": [],
            "connections": []
        });
        assert!(
            history_entry(path, &active)
                .expect("active history entry")
                .has_activity
        );
    }
}
