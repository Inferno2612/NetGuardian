//! Диагностика Claude Desktop и индивидуальный профиль полного завершения.
//!
//! Сканирование и симуляция не изменяют систему. В профиль попадают только
//! известные корни Claude; универсальные интерпретаторы (node/python/cmd)
//! показываются как потомки, но самостоятельными корнями не становятся.

use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};
use sysinfo::System;
use tauri::State;

use netguardian_core::config::{BlockedApp, ShutdownProfile};

use crate::termination::{query_service, refresh_processes, stop_service, target_pids, ServiceSnapshot};
use crate::AppState;

const CLAUDE_EXE: &str = "claude.exe";
const COWORK_EXE: &str = "cowork-svc.exe";
const NATIVE_HOST_EXE: &str = "chrome-native-host.exe";
const COWORK_SERVICE: &str = "CoworkVMService";
const CORE_PROCESSES: &[&str] = &[CLAUDE_EXE, COWORK_EXE, NATIVE_HOST_EXE];

#[derive(Debug, Clone, Serialize)]
pub struct PackageSnapshot {
    pub name: String,
    pub version: String,
    pub family: String,
    pub install_location: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct ObservedProcess {
    pub name: String,
    pub process_id: u32,
    pub parent_process_id: Option<u32>,
    pub executable_path: Option<String>,
    pub start_time: u64,
    /// "core" — известный корень Claude; "descendant" — его потомок.
    pub relation: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct DiagnosticSnapshot {
    pub captured_at: u64,
    pub package: Option<PackageSnapshot>,
    pub processes: Vec<ObservedProcess>,
    pub services: Vec<ServiceSnapshot>,
    pub virtual_machines: Vec<String>,
    pub warnings: Vec<String>,
}

#[derive(Debug, Deserialize)]
pub struct SaveClaudeProfileRequest {
    pub process_names: Vec<String>,
    pub service_names: Vec<String>,
    pub approved_helpers: Vec<String>,
    pub package_family: Option<String>,
    #[serde(default = "default_kill_descendants")]
    pub kill_descendants: bool,
}

fn default_kill_descendants() -> bool {
    true
}

#[derive(Debug, Clone, Serialize)]
pub struct ShutdownPlan {
    pub processes: Vec<ObservedProcess>,
    pub services: Vec<ServiceSnapshot>,
    pub warnings: Vec<String>,
    pub requires_admin: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct ShutdownReport {
    pub stopped_services: Vec<String>,
    pub terminated_processes: Vec<String>,
    pub errors: Vec<String>,
    pub remaining: Vec<ObservedProcess>,
}

fn diagnostic_app(package_family: Option<String>) -> BlockedApp {
    BlockedApp {
        exe_name: CLAUDE_EXE.into(),
        display_name: "Claude".into(),
        enabled: true,
        ifeo_enabled: false,
        shutdown_profile: Some(ShutdownProfile {
            process_names: CORE_PROCESSES.iter().map(|name| name.to_string()).collect(),
            service_names: vec![COWORK_SERVICE.into()],
            package_family,
            kill_descendants: true,
            approved_helpers: Vec::new(),
        }),
        wfp_enabled: false,
        executable_paths: Vec::new(),
    }
}

fn now_unix() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_secs())
        .unwrap_or(0)
}

fn process_snapshot(
    sys: &System,
    pid: sysinfo::Pid,
    roots: &HashSet<sysinfo::Pid>,
) -> Option<ObservedProcess> {
    let process = sys.process(pid)?;
    Some(ObservedProcess {
        name: process.name().to_string_lossy().to_string(),
        process_id: pid.as_u32(),
        parent_process_id: process.parent().map(|parent| parent.as_u32()),
        executable_path: process.exe().map(|path| path.display().to_string()),
        start_time: process.start_time(),
        relation: if roots.contains(&pid) {
            "core".into()
        } else {
            "descendant".into()
        },
    })
}

pub(crate) fn package_from_path(path: &Path) -> Option<PackageSnapshot> {
    let components: Vec<_> = path.components().collect();
    for (index, component) in components.iter().enumerate() {
        let folder = component.as_os_str().to_string_lossy().to_string();
        let lower = folder.to_lowercase();
        if !lower.starts_with("claude_") {
            continue;
        }
        let parts: Vec<_> = folder.split('_').collect();
        if parts.len() < 3 {
            continue;
        }
        let install_location: PathBuf = components[..=index].iter().collect();
        return Some(PackageSnapshot {
            name: "Claude".into(),
            version: parts[1].to_string(),
            family: format!("Claude_{}", parts[parts.len() - 1]),
            install_location: install_location.display().to_string(),
        });
    }
    None
}

fn find_package(sys: &System) -> Option<PackageSnapshot> {
    sys.processes()
        .values()
        .filter_map(|process| process.exe())
        .find_map(package_from_path)
}

fn hcs_virtual_machines(warnings: &mut Vec<String>) -> Vec<String> {
    #[cfg(windows)]
    {
        let root = std::env::var_os("SystemRoot").unwrap_or_else(|| r"C:\Windows".into());
        let hcsdiag = PathBuf::from(root).join("System32").join("hcsdiag.exe");
        if !hcsdiag.exists() {
            return Vec::new();
        }
        match std::process::Command::new(&hcsdiag).arg("list").output() {
            Ok(output) if output.status.success() => String::from_utf8_lossy(&output.stdout)
                .lines()
                .map(str::trim)
                .filter(|line| !line.is_empty())
                .take(100)
                .map(str::to_string)
                .collect(),
            Ok(output) => {
                warnings.push(format!(
                    "hcsdiag list завершился с кодом {:?}: {}",
                    output.status.code(),
                    String::from_utf8_lossy(&output.stderr).trim()
                ));
                Vec::new()
            }
            Err(error) => {
                warnings.push(format!("Не удалось выполнить hcsdiag list: {error}"));
                Vec::new()
            }
        }
    }
    #[cfg(not(windows))]
    {
        let _ = warnings;
        Vec::new()
    }
}

pub fn scan_claude() -> DiagnosticSnapshot {
    let mut sys = System::new();
    refresh_processes(&mut sys);
    let app = diagnostic_app(None);
    let (seeds, targets) = target_pids(&sys, &app);
    let roots: HashSet<_> = seeds.into_iter().collect();
    let package = find_package(&sys);
    let processes = targets
        .iter()
        .filter_map(|pid| process_snapshot(&sys, *pid, &roots))
        .collect();

    let mut warnings = Vec::new();
    let mut services = Vec::new();
    match query_service(COWORK_SERVICE) {
        Ok(Some(service)) => services.push(service),
        Ok(None) => {}
        Err(error) => warnings.push(error),
    }
    let virtual_machines = hcs_virtual_machines(&mut warnings);

    DiagnosticSnapshot {
        captured_at: now_unix(),
        package,
        processes,
        services,
        virtual_machines,
        warnings,
    }
}

fn discover_claude_executable_paths() -> Vec<String> {
    let mut sys = System::new();
    refresh_processes(&mut sys);
    let paths = sys
        .processes()
        .values()
        .filter_map(|process| {
            let name = crate::termination::normalize(&process.name().to_string_lossy());
            if !CORE_PROCESSES.contains(&name.as_str()) {
                return None;
            }
            let path = process.exe()?;
            package_from_path(path)?;
            Some(path.display().to_string())
        });
    crate::wfp::dedup_paths(paths)
}

fn configured_claude(state: &State<AppState>) -> Result<BlockedApp, String> {
    state
        .config
        .lock()
        .unwrap()
        .blocked_apps
        .iter()
        .find(|app| app.exe_name.eq_ignore_ascii_case(CLAUDE_EXE) && app.shutdown_profile.is_some())
        .cloned()
        .ok_or_else(|| "Сначала сохраните профиль диагностики Claude".into())
}

fn plan_for(app: &BlockedApp) -> ShutdownPlan {
    let mut sys = System::new();
    refresh_processes(&mut sys);
    let (seeds, targets) = target_pids(&sys, app);
    let roots: HashSet<_> = seeds.into_iter().collect();
    let processes = targets
        .iter()
        .filter_map(|pid| process_snapshot(&sys, *pid, &roots))
        .collect();
    let mut warnings = Vec::new();
    let mut services = Vec::new();
    if let Some(profile) = &app.shutdown_profile {
        for name in &profile.service_names {
            match query_service(name) {
                Ok(Some(service)) => services.push(service),
                Ok(None) => {}
                Err(error) => warnings.push(error),
            }
        }
    }
    let requires_admin = !services.is_empty() && !netguardian_core::elevation::is_admin();
    ShutdownPlan {
        processes,
        services,
        warnings,
        requires_admin,
    }
}

#[tauri::command]
pub fn claude_diagnostic_snapshot() -> DiagnosticSnapshot {
    scan_claude()
}

#[tauri::command]
pub fn claude_save_profile(
    state: State<AppState>,
    request: SaveClaudeProfileRequest,
) -> Result<(), String> {
    let normalize = |value: &str| crate::termination::normalize(value);
    let process_names: Vec<String> = request
        .process_names
        .iter()
        .map(|name| normalize(name))
        .filter(|name| CORE_PROCESSES.contains(&name.as_str()))
        .collect::<HashSet<_>>()
        .into_iter()
        .collect();
    if !process_names.contains(&CLAUDE_EXE.to_string()) {
        return Err("В профиле должен остаться корневой процесс claude.exe".into());
    }
    if request
        .service_names
        .iter()
        .any(|name| !name.eq_ignore_ascii_case(COWORK_SERVICE))
    {
        return Err("В профиль можно добавить только CoworkVMService".into());
    }
    let service_names = if request.service_names.is_empty() {
        Vec::new()
    } else {
        vec![COWORK_SERVICE.into()]
    };

    let approved_helpers: Vec<String> = request
        .approved_helpers
        .iter()
        .map(|name| normalize(name))
        .filter(|name| !CORE_PROCESSES.contains(&name.as_str()))
        .filter(|name| {
            !matches!(
                name.as_str(),
                "explorer.exe" | "services.exe" | "svchost.exe" | "lsass.exe" | "csrss.exe"
            )
        })
        .collect::<HashSet<_>>()
        .into_iter()
        .collect();

    let profile = ShutdownProfile {
        process_names,
        service_names,
        package_family: request.package_family,
        kill_descendants: request.kill_descendants,
        approved_helpers,
    };

    let mut config = state.config.lock().unwrap();
    if let Some(app) = config
        .blocked_apps
        .iter_mut()
        .find(|app| app.exe_name.eq_ignore_ascii_case(CLAUDE_EXE))
    {
        app.display_name = "Claude".into();
        app.enabled = true;
        app.shutdown_profile = Some(profile);
        app.executable_paths = crate::wfp::dedup_paths(
            app.executable_paths
                .iter()
                .cloned()
                .chain(discover_claude_executable_paths()),
        );
    } else {
        config.blocked_apps.push(BlockedApp {
            exe_name: CLAUDE_EXE.into(),
            display_name: "Claude".into(),
            enabled: true,
            ifeo_enabled: false,
            shutdown_profile: Some(profile),
            wfp_enabled: false,
            executable_paths: discover_claude_executable_paths(),
        });
    }
    netguardian_core::config::save_config(&config).map_err(|error| error.to_string())
}

#[tauri::command]
pub fn claude_simulate_shutdown(state: State<AppState>) -> Result<ShutdownPlan, String> {
    let app = configured_claude(&state)?;
    Ok(plan_for(&app))
}

/// Ручной запуск по явной кнопке пользователя. Сначала завершаются клиентские
/// процессы, затем службы: иначе ещё живой Claude может сразу запустить
/// CoworkVMService повторно через её именованный канал. После короткой паузы
/// выполняется контрольный снимок; конфигурация автозапуска не изменяется.
#[tauri::command]
pub fn claude_execute_shutdown(state: State<AppState>) -> Result<ShutdownReport, String> {
    let app = configured_claude(&state)?;
    let profile = app
        .shutdown_profile
        .clone()
        .ok_or_else(|| "Профиль полного завершения не найден".to_string())?;
    if !profile.service_names.is_empty() && !netguardian_core::elevation::is_admin() {
        return Err("Для остановки CoworkVMService перезапустите NetGuardian от администратора".into());
    }

    let mut errors = Vec::new();
    let mut sys = System::new();
    refresh_processes(&mut sys);
    let (_, targets) = target_pids(&sys, &app);
    let service_pids = crate::termination::active_service_pids(&profile.service_names);
    let mut terminated_processes = Vec::new();
    // Сначала потомки, затем родители: меньше шансов на повторное порождение.
    for pid in targets.iter().rev() {
        let Some(process) = sys.process(*pid) else {
            continue;
        };
        let description = format!("{} ({})", process.name().to_string_lossy(), pid);
        if service_pids.contains(pid) {
            // Активную службу пока не трогаем: её остановим через SCM только
            // после исчезновения клиентов, способных вызвать новый запуск.
            continue;
        }
        if process.kill() {
            terminated_processes.push(description);
        } else {
            errors.push(format!("Не удалось завершить {description}"));
        }
    }

    let mut stopped_services = Vec::new();
    for service in &profile.service_names {
        match stop_service(service) {
            Ok(true) => stopped_services.push(service.clone()),
            Ok(false) => {}
            Err(error) => errors.push(error),
        }
    }

    std::thread::sleep(std::time::Duration::from_millis(600));
    let remaining = plan_for(&app).processes;
    Ok(ShutdownReport {
        stopped_services,
        terminated_processes,
        errors,
        remaining,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn extracts_version_independent_package_family() {
        let path = Path::new(
            r"C:\Program Files\WindowsApps\Claude_19.9903.1.0_x64__pzs8sxrjxfjjc\app\Claude.exe",
        );
        let package = package_from_path(path).expect("package");
        assert_eq!(package.version, "19.9903.1.0");
        assert_eq!(package.family, "Claude_pzs8sxrjxfjjc");
    }

    #[test]
    fn ignores_unrelated_paths() {
        assert!(package_from_path(Path::new(r"C:\Tools\node.exe")).is_none());
    }
}
