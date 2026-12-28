//! Общие безопасные операции над процессами и службами Windows.
//!
//! Правила профиля намеренно не содержат PID: перед завершением каждый раз
//! заново строится список корней и их потомков. Сам NetGuardian, его цепочка
//! родителей/потомков и критичные процессы Windows всегда исключаются.

use std::collections::{HashMap, HashSet};

use serde::Serialize;
use sysinfo::{Pid, Process, ProcessRefreshKind, ProcessesToUpdate, System, UpdateKind};

use netguardian_core::config::BlockedApp;

const PROTECTED_NAMES: &[&str] = &[
    "system.exe",
    "registry.exe",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "explorer.exe",
    "dwm.exe",
    "fontdrvhost.exe",
    // Браузер может быть запущен из Claude для авторизации или открытия
    // ссылки. Даже при такой родословной завершать его целиком нельзя.
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "arc.exe",
];

pub fn normalize(name: &str) -> String {
    let n = name.trim().to_lowercase();
    if n.ends_with(".exe") {
        n
    } else {
        format!("{n}.exe")
    }
}

pub fn normalized_name(process: &Process) -> Option<String> {
    process.name().to_str().map(normalize)
}

pub fn refresh_processes(sys: &mut System) {
    sys.refresh_processes_specifics(
        ProcessesToUpdate::All,
        true,
        ProcessRefreshKind::new().with_exe(UpdateKind::OnlyIfNotSet),
    );
}

pub fn children_map(sys: &System) -> HashMap<Pid, Vec<Pid>> {
    let mut children: HashMap<Pid, Vec<Pid>> = HashMap::new();
    for (pid, process) in sys.processes() {
        if let Some(parent) = process.parent() {
            children.entry(parent).or_default().push(*pid);
        }
    }
    children
}

pub fn protected_pids(sys: &System) -> HashSet<Pid> {
    let mut protected = HashSet::new();
    if let Ok(own) = sysinfo::get_current_pid() {
        protected.insert(own);
        let mut current = sys.process(own).and_then(|p| p.parent());
        while let Some(pid) = current {
            if !protected.insert(pid) {
                break;
            }
            current = sys.process(pid).and_then(|p| p.parent());
        }
    }

    for (pid, process) in sys.processes() {
        if let Some(name) = normalized_name(process) {
            if PROTECTED_NAMES.contains(&name.as_str()) {
                protected.insert(*pid);
            }
        }
    }

    if let Ok(own) = sysinfo::get_current_pid() {
        for (pid, _) in sys.processes() {
            let mut current = Some(*pid);
            let mut hops = 0;
            while let Some(candidate) = current {
                if candidate == own {
                    protected.insert(*pid);
                    break;
                }
                hops += 1;
                if hops > 64 {
                    break;
                }
                current = sys.process(candidate).and_then(|p| p.parent());
            }
        }
    }
    protected
}

pub fn collect_tree(
    seeds: &[Pid],
    children: &HashMap<Pid, Vec<Pid>>,
    protected: &HashSet<Pid>,
) -> Vec<Pid> {
    let mut visited = HashSet::new();
    let mut order = Vec::new();
    let mut stack = seeds.to_vec();

    while let Some(pid) = stack.pop() {
        if protected.contains(&pid) || !visited.insert(pid) {
            continue;
        }
        order.push(pid);
        if let Some(kids) = children.get(&pid) {
            stack.extend(kids.iter().copied());
        }
    }
    order
}

/// Находит все корни профиля (не только BlockedApp::exe_name) и их потомков.
/// Возвращает отдельно корни и полный список целей для журнала/симуляции.
pub fn target_pids(sys: &System, app: &BlockedApp) -> (Vec<Pid>, Vec<Pid>) {
    let mut names: HashSet<String> = std::iter::once(normalize(&app.exe_name)).collect();
    let kill_descendants = if let Some(profile) = &app.shutdown_profile {
        names.extend(profile.process_names.iter().map(|name| normalize(name)));
        profile.kill_descendants
    } else {
        true
    };

    let mut seeds = Vec::new();
    for (pid, process) in sys.processes() {
        if normalized_name(process)
            .map(|name| names.contains(&name))
            .unwrap_or(false)
        {
            seeds.push(*pid);
        }
    }
    seeds.sort_by_key(|pid| pid.as_u32());
    seeds.dedup();

    let protected = protected_pids(sys);
    let targets = if kill_descendants {
        collect_tree(&seeds, &children_map(sys), &protected)
    } else {
        seeds
            .iter()
            .copied()
            .filter(|pid| !protected.contains(pid))
            .collect()
    };
    (seeds, targets)
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct ServiceSnapshot {
    pub name: String,
    pub state: String,
    pub process_id: u32,
}

#[cfg(windows)]
mod service_imp {
    use std::time::{Duration, Instant};

    use super::ServiceSnapshot;
    use windows::core::PCWSTR;
    use windows::Win32::System::Services::{
        CloseServiceHandle, ControlService, OpenSCManagerW, OpenServiceW, QueryServiceStatus,
        QueryServiceStatusEx, SC_HANDLE, SC_MANAGER_CONNECT, SC_STATUS_PROCESS_INFO,
        SERVICE_CONTROL_STOP, SERVICE_QUERY_STATUS, SERVICE_RUNNING, SERVICE_STATUS,
        SERVICE_STATUS_PROCESS, SERVICE_STOP, SERVICE_STOP_PENDING, SERVICE_STOPPED,
    };

    fn wide(value: &str) -> Vec<u16> {
        value.encode_utf16().chain(std::iter::once(0)).collect()
    }

    fn open_service(name: &str, access: u32) -> Result<(SC_HANDLE, SC_HANDLE), String> {
        let manager = unsafe { OpenSCManagerW(None, None, SC_MANAGER_CONNECT) }
            .map_err(|e| format!("OpenSCManagerW: {e}"))?;
        let service = unsafe { OpenServiceW(manager, PCWSTR(wide(name).as_ptr()), access) };
        match service {
            Ok(handle) => Ok((manager, handle)),
            Err(error) => {
                let _ = unsafe { CloseServiceHandle(manager) };
                Err(format!("OpenServiceW({name}): {error}"))
            }
        }
    }

    pub fn query_service(name: &str) -> Result<Option<ServiceSnapshot>, String> {
        let (manager, service) = match open_service(name, SERVICE_QUERY_STATUS) {
            Ok(handles) => handles,
            Err(error) if error.contains("1060") => return Ok(None),
            Err(error) => return Err(error),
        };
        let result = (|| {
            let mut status = SERVICE_STATUS_PROCESS::default();
            let mut bytes_needed = 0u32;
            unsafe {
                let buffer = std::slice::from_raw_parts_mut(
                    &mut status as *mut _ as *mut u8,
                    std::mem::size_of::<SERVICE_STATUS_PROCESS>(),
                );
                QueryServiceStatusEx(
                    service,
                    SC_STATUS_PROCESS_INFO,
                    Some(buffer),
                    &mut bytes_needed,
                )
            }
            .map_err(|e| format!("QueryServiceStatusEx({name}): {e}"))?;
            let state = if status.dwCurrentState == SERVICE_STOPPED {
                "stopped"
            } else if status.dwCurrentState == SERVICE_STOP_PENDING {
                "stop_pending"
            } else if status.dwCurrentState == SERVICE_RUNNING {
                "running"
            } else {
                "other"
            };
            Ok(Some(ServiceSnapshot {
                name: name.to_string(),
                state: state.into(),
                process_id: status.dwProcessId,
            }))
        })();
        let _ = unsafe { CloseServiceHandle(service) };
        let _ = unsafe { CloseServiceHandle(manager) };
        result
    }

    /// Просит SCM остановить только указанную службу и ждёт фактической
    /// остановки. Возвращает false, если она уже была остановлена.
    /// Тип автозапуска и действия восстановления не изменяются.
    pub fn stop_service(name: &str) -> Result<bool, String> {
        let (manager, service) = match open_service(name, SERVICE_QUERY_STATUS | SERVICE_STOP) {
            Ok(handles) => handles,
            Err(error) if error.contains("1060") => return Ok(false),
            Err(error) => return Err(error),
        };
        let result = (|| {
            let mut status = SERVICE_STATUS::default();
            unsafe { QueryServiceStatus(service, &mut status) }
                .map_err(|e| format!("QueryServiceStatus({name}): {e}"))?;
            if status.dwCurrentState == SERVICE_STOPPED {
                return Ok(false);
            }
            if status.dwCurrentState != SERVICE_STOP_PENDING {
                unsafe { ControlService(service, SERVICE_CONTROL_STOP, &mut status) }
                    .map_err(|e| format!("ControlService({name}): {e}"))?;
            }

            // Нельзя сразу завершать процесс службы: SCM воспримет это как
            // аварийное завершение и может запустить её повторно с новым PID.
            let started = Instant::now();
            loop {
                unsafe { QueryServiceStatus(service, &mut status) }
                    .map_err(|e| format!("QueryServiceStatus({name}): {e}"))?;
                if status.dwCurrentState == SERVICE_STOPPED {
                    return Ok(true);
                }
                if started.elapsed() >= Duration::from_secs(10) {
                    return Err(format!(
                        "Служба {name} не остановилась за 10 с (состояние {})",
                        status.dwCurrentState.0
                    ));
                }
                std::thread::sleep(Duration::from_millis(100));
            }
        })();
        let _ = unsafe { CloseServiceHandle(service) };
        let _ = unsafe { CloseServiceHandle(manager) };
        result
    }
}

#[cfg(not(windows))]
mod service_imp {
    use super::ServiceSnapshot;

    pub fn query_service(_name: &str) -> Result<Option<ServiceSnapshot>, String> {
        Ok(None)
    }

    pub fn stop_service(_name: &str) -> Result<bool, String> {
        Err("Остановка служб доступна только в Windows".into())
    }
}

pub use service_imp::{query_service, stop_service};

/// PID процессов, принадлежащих активным службам профиля. Их нельзя
/// завершать напрямую: только через SCM, иначе служба может перезапуститься.
pub fn active_service_pids(service_names: &[String]) -> HashSet<Pid> {
    service_names
        .iter()
        .filter_map(|name| query_service(name).ok().flatten())
        .filter(|service| service.state != "stopped" && service.process_id != 0)
        .map(|service| Pid::from_u32(service.process_id))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalizes_executable_names() {
        assert_eq!(normalize(" Claude.EXE "), "claude.exe");
        assert_eq!(normalize("Cowork-svc"), "cowork-svc.exe");
    }

    #[test]
    fn tree_contains_descendants_but_not_protected() {
        let root = Pid::from_u32(10);
        let child = Pid::from_u32(11);
        let grandchild = Pid::from_u32(12);
        let protected = Pid::from_u32(13);
        let children = HashMap::from([
            (root, vec![child, protected]),
            (child, vec![grandchild]),
        ]);
        let targets = collect_tree(&[root], &children, &HashSet::from([protected]));
        assert_eq!(targets.len(), 3);
        assert!(targets.contains(&root));
        assert!(targets.contains(&child));
        assert!(targets.contains(&grandchild));
        assert!(!targets.contains(&protected));
    }
}
