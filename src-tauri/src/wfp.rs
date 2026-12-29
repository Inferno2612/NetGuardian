//! Сетевой карантин на Windows Filtering Platform (WFP).
//!
//! Правила действуют по полному пути к .exe и существуют только внутри
//! динамической WFP-сессии. Закрытие дескриптора (в том числе при выходе или
//! аварийном завершении NetGuardian) автоматически убирает правила из системы.

use std::collections::BTreeMap;
use std::ffi::c_void;
use std::ptr::{null, null_mut};

use windows::core::{GUID, PCWSTR, PWSTR};
use windows::Win32::Foundation::HANDLE;
use windows::Win32::NetworkManagement::WindowsFilteringPlatform::{
    FwpmEngineClose0, FwpmEngineOpen0, FwpmFilterAdd0, FwpmFilterDeleteById0, FwpmFreeMemory0,
    FwpmGetAppIdFromFileName0, FwpmTransactionAbort0, FwpmTransactionBegin0,
    FwpmTransactionCommit0, FWPM_ACTION0, FWPM_CONDITION_ALE_APP_ID, FWPM_FILTER0,
    FWPM_FILTER_CONDITION0, FWPM_FILTER_FLAG_NONE, FWPM_LAYER_ALE_AUTH_CONNECT_V4,
    FWPM_LAYER_ALE_AUTH_CONNECT_V6, FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V4,
    FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V6, FWPM_SESSION0, FWPM_SESSION_FLAG_DYNAMIC,
    FWPM_SUBLAYER_UNIVERSAL, FWP_ACTION_BLOCK, FWP_BYTE_BLOB, FWP_BYTE_BLOB_TYPE,
    FWP_CONDITION_VALUE0, FWP_CONDITION_VALUE0_0, FWP_MATCH_EQUAL, FWP_UINT64, FWP_VALUE0,
    FWP_VALUE0_0,
};
use windows::Win32::System::Rpc::RPC_C_AUTHN_WINNT;

const FWP_E_FILTER_NOT_FOUND: u32 = 0x8032_0002;
const FILTER_WEIGHT: u64 = 0x7FFF_FFFF_FFFF_FFFF;
const LAYERS: [GUID; 4] = [
    FWPM_LAYER_ALE_AUTH_CONNECT_V4,
    FWPM_LAYER_ALE_AUTH_CONNECT_V6,
    FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V4,
    FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V6,
];

fn wide(value: &str) -> Vec<u16> {
    value.encode_utf16().chain(std::iter::once(0)).collect()
}

fn path_key(path: &str) -> String {
    path.trim().replace('/', "\\").to_lowercase()
}

/// Убирает пустые значения и дубликаты путей без учёта регистра Windows.
pub fn dedup_paths(paths: impl IntoIterator<Item = String>) -> Vec<String> {
    let mut unique = BTreeMap::<String, String>::new();
    for path in paths {
        let trimmed = path.trim();
        if trimmed.is_empty() {
            continue;
        }
        let key = path_key(trimmed);
        unique
            .entry(key)
            .or_insert_with(|| trimmed.replace('/', "\\"));
    }
    unique.into_values().collect()
}

fn allowed_names(app: &netguardian_core::config::BlockedApp) -> std::collections::HashSet<String> {
    let mut names = std::iter::once(crate::termination::normalize(&app.exe_name))
        .collect::<std::collections::HashSet<_>>();
    if let Some(profile) = &app.shutdown_profile {
        names.extend(
            profile
                .process_names
                .iter()
                .map(|name| crate::termination::normalize(name)),
        );
    }
    names
}

/// Обнаруживает только собственные исполняемые файлы приложения. Потомки и
/// approved_helpers намеренно не используются: WFP по пути к общему node.exe
/// заблокировал бы также все посторонние Node-приложения пользователя.
pub fn discover_paths(
    sys: &sysinfo::System,
    app: &netguardian_core::config::BlockedApp,
) -> Vec<String> {
    let names = allowed_names(app);
    let paths = sys.processes().values().filter_map(|process| {
        let name = crate::termination::normalized_name(process)?;
        if !names.contains(&name) {
            return None;
        }
        let path = process.exe()?;
        if !path.is_absolute() || !path.is_file() {
            return None;
        }
        Some(path.display().to_string())
    });
    dedup_paths(paths)
}

/// Оставляет сохранённые пути, которые всё ещё существуют и относятся к
/// разрешённым корням приложения. Устаревшие папки версий MSIX отбрасываются.
pub fn existing_paths(app: &netguardian_core::config::BlockedApp) -> Vec<String> {
    let names = allowed_names(app);
    dedup_paths(app.executable_paths.iter().cloned())
        .into_iter()
        .filter(|path| {
            let path_ref = std::path::Path::new(path);
            let Some(name) = path_ref.file_name().and_then(|name| name.to_str()) else {
                return false;
            };
            names.contains(&crate::termination::normalize(name)) && path_ref.is_file()
        })
        .collect()
}

fn check(code: u32, operation: &str) -> Result<(), String> {
    if code == 0 {
        Ok(())
    } else {
        Err(format!("{operation}: ошибка WFP 0x{code:08X}"))
    }
}

/// Владеет динамической WFP-сессией и идентификаторами активных фильтров.
/// Дескриптор хранится как isize, поэтому контроллер можно безопасно
/// перемещать между потоками; каждый вызов используется только вотчером.
pub struct WfpController {
    engine: isize,
    active_paths: Vec<String>,
    active_filter_ids: Vec<u64>,
}

impl Default for WfpController {
    fn default() -> Self {
        Self {
            engine: 0,
            active_paths: Vec::new(),
            active_filter_ids: Vec::new(),
        }
    }
}

impl WfpController {
    fn handle(&self) -> HANDLE {
        HANDLE(self.engine as *mut c_void)
    }

    pub fn active_filter_count(&self) -> usize {
        self.active_filter_ids.len()
    }

    fn open(&mut self) -> Result<(), String> {
        if self.engine != 0 {
            return Ok(());
        }
        let session_name = wide("NetGuardian — динамический WFP-карантин");
        let mut session = FWPM_SESSION0::default();
        session.displayData.name = PWSTR(session_name.as_ptr() as *mut u16);
        session.flags = FWPM_SESSION_FLAG_DYNAMIC;
        session.txnWaitTimeoutInMSec = 5000;

        let mut handle = HANDLE::default();
        unsafe {
            check(
                FwpmEngineOpen0(
                    PCWSTR(null()),
                    RPC_C_AUTHN_WINNT,
                    None,
                    Some(&session),
                    &mut handle,
                ),
                "Не удалось открыть WFP-сессию",
            )?;
        }
        self.engine = handle.0 as isize;
        Ok(())
    }

    /// Полностью снимает карантин. Динамическая сессия сама удаляет фильтры.
    pub fn clear(&mut self) {
        if self.engine != 0 {
            unsafe {
                let _ = FwpmEngineClose0(self.handle());
            }
        }
        self.engine = 0;
        self.active_paths.clear();
        self.active_filter_ids.clear();
    }

    fn add_filter(&self, path: &str, layer: GUID) -> Result<u64, String> {
        let path_wide = wide(path);
        let mut app_id: *mut FWP_BYTE_BLOB = null_mut();
        unsafe {
            check(
                FwpmGetAppIdFromFileName0(PCWSTR(path_wide.as_ptr()), &mut app_id),
                &format!("Не удалось получить WFP AppId для {path}"),
            )?;
        }
        if app_id.is_null() {
            return Err(format!("WFP вернул пустой AppId для {path}"));
        }

        let display_name = wide(&format!("NetGuardian: карантин {path}"));
        let description = wide("Блокировка сети без VPN; динамическое правило NetGuardian");
        let mut weight = FILTER_WEIGHT;
        let mut condition = FWPM_FILTER_CONDITION0 {
            fieldKey: FWPM_CONDITION_ALE_APP_ID,
            matchType: FWP_MATCH_EQUAL,
            conditionValue: FWP_CONDITION_VALUE0 {
                r#type: FWP_BYTE_BLOB_TYPE,
                Anonymous: FWP_CONDITION_VALUE0_0 { byteBlob: app_id },
            },
        };
        let mut filter = FWPM_FILTER0 {
            layerKey: layer,
            subLayerKey: FWPM_SUBLAYER_UNIVERSAL,
            flags: FWPM_FILTER_FLAG_NONE,
            numFilterConditions: 1,
            filterCondition: &mut condition,
            weight: FWP_VALUE0 {
                r#type: FWP_UINT64,
                Anonymous: FWP_VALUE0_0 {
                    uint64: &mut weight,
                },
            },
            action: FWPM_ACTION0 {
                r#type: FWP_ACTION_BLOCK,
                ..Default::default()
            },
            ..Default::default()
        };
        filter.displayData.name = PWSTR(display_name.as_ptr() as *mut u16);
        filter.displayData.description = PWSTR(description.as_ptr() as *mut u16);

        let mut filter_id = 0u64;
        let result = unsafe { FwpmFilterAdd0(self.handle(), &filter, None, Some(&mut filter_id)) };
        unsafe {
            let mut memory = app_id as *mut c_void;
            FwpmFreeMemory0(&mut memory);
        }
        check(
            result,
            &format!("Не удалось добавить WFP-фильтр для {path}"),
        )?;
        Ok(filter_id)
    }

    /// Атомарно заменяет набор фильтров. Возвращает true только при изменении.
    /// Если добавление любого фильтра не удалось, транзакция откатывается и
    /// предыдущий рабочий набор правил сохраняется.
    pub fn sync(&mut self, paths: &[String]) -> Result<bool, String> {
        let desired = dedup_paths(paths.iter().cloned());
        if desired.is_empty() {
            let changed = self.engine != 0 || !self.active_filter_ids.is_empty();
            self.clear();
            return Ok(changed);
        }
        let old_keys: Vec<String> = self.active_paths.iter().map(|p| path_key(p)).collect();
        let new_keys: Vec<String> = desired.iter().map(|p| path_key(p)).collect();
        if self.engine != 0 && old_keys == new_keys {
            return Ok(false);
        }

        self.open()?;
        unsafe {
            check(
                FwpmTransactionBegin0(self.handle(), 0),
                "Не удалось начать WFP-транзакцию",
            )?;
        }

        let operation = (|| -> Result<Vec<u64>, String> {
            for id in &self.active_filter_ids {
                let result = unsafe { FwpmFilterDeleteById0(self.handle(), *id) };
                if result != 0 && result != FWP_E_FILTER_NOT_FOUND {
                    return Err(format!(
                        "Не удалось удалить старый WFP-фильтр: 0x{result:08X}"
                    ));
                }
            }

            let mut new_ids = Vec::with_capacity(desired.len() * LAYERS.len());
            for path in &desired {
                for layer in LAYERS {
                    new_ids.push(self.add_filter(path, layer)?);
                }
            }
            Ok(new_ids)
        })();

        let new_ids = match operation {
            Ok(ids) => ids,
            Err(error) => {
                unsafe {
                    let _ = FwpmTransactionAbort0(self.handle());
                }
                return Err(error);
            }
        };

        let commit = unsafe { FwpmTransactionCommit0(self.handle()) };
        if commit != 0 {
            unsafe {
                let _ = FwpmTransactionAbort0(self.handle());
            }
            return Err(format!(
                "Не удалось применить WFP-транзакцию: 0x{commit:08X}"
            ));
        }

        self.active_paths = desired;
        self.active_filter_ids = new_ids;
        Ok(true)
    }
}

impl Drop for WfpController {
    fn drop(&mut self) {
        self.clear();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn deduplicates_windows_paths_case_insensitively() {
        let paths = dedup_paths(vec![
            r"C:\Apps\Claude.exe".to_string(),
            r"c:\apps\claude.exe".to_string(),
            "  ".to_string(),
            r"C:/Apps/cowork-svc.exe".to_string(),
        ]);
        assert_eq!(paths.len(), 2);
        assert_eq!(paths[0], r"C:\Apps\Claude.exe");
        assert_eq!(paths[1], r"C:\Apps\cowork-svc.exe");
    }

    #[test]
    fn profile_helpers_do_not_become_wfp_roots() {
        let app = netguardian_core::config::BlockedApp {
            exe_name: "claude.exe".into(),
            display_name: "Claude".into(),
            enabled: true,
            ifeo_enabled: false,
            shutdown_profile: Some(netguardian_core::config::ShutdownProfile {
                process_names: vec!["claude.exe".into(), "cowork-svc.exe".into()],
                service_names: vec![],
                package_family: None,
                kill_descendants: true,
                approved_helpers: vec!["node.exe".into(), "python.exe".into()],
            }),
            wfp_enabled: true,
            executable_paths: vec![],
        };
        let names = allowed_names(&app);
        assert!(names.contains("claude.exe"));
        assert!(names.contains("cowork-svc.exe"));
        assert!(!names.contains("node.exe"));
        assert!(!names.contains("python.exe"));

        // Даже существующий файл не попадёт в карантин, если его имя не
        // входит в корневые процессы приложения.
        let unrelated = std::env::current_exe().expect("current test executable");
        let mut app = app;
        app.executable_paths = vec![unrelated.display().to_string()];
        assert!(existing_paths(&app).is_empty());
    }

    #[test]
    fn uses_four_ale_layers_per_executable() {
        assert_eq!(LAYERS.len(), 4);
        assert!(LAYERS.contains(&FWPM_LAYER_ALE_AUTH_CONNECT_V4));
        assert!(LAYERS.contains(&FWPM_LAYER_ALE_AUTH_CONNECT_V6));
        assert!(LAYERS.contains(&FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V4));
        assert!(LAYERS.contains(&FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V6));
    }
}
