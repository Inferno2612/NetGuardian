//! Хранение настроек приложения в %APPDATA%\NetGuardian\config.json
//! Rust-порт старого config.py. Формат файла умышленно почти совместим,
//! чтобы при желании можно было вручную перенести список сайтов.

use std::fs;
use std::path::PathBuf;

use serde::{Deserialize, Serialize};

const APP_NAME: &str = "NetGuardian";

fn default_true() -> bool {
    true
}

pub const CLAUDE_SNAPSHOT_INTERVALS_MINUTES: [u64; 5] = [0, 5, 15, 30, 60];

fn default_claude_snapshot_interval_minutes() -> u64 {
    15
}

pub fn is_valid_claude_snapshot_interval(minutes: u64) -> bool {
    CLAUDE_SNAPSHOT_INTERVALS_MINUTES.contains(&minutes)
}

/// Индивидуальные правила полного завершения приложения. PID сюда не
/// сохраняются: они меняются при каждом запуске. Профиль содержит только
/// устойчивые имена процессов/служб и признак семейства MSIX-пакета.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ShutdownProfile {
    /// Корневые процессы, которые разрешено завершать по точному имени.
    #[serde(default)]
    pub process_names: Vec<String>,
    /// Службы Windows, останавливаемые перед завершением процессов.
    #[serde(default)]
    pub service_names: Vec<String>,
    /// Семейство пакета без номера версии, например Claude_pzs8sxrjxfjjc.
    #[serde(default)]
    pub package_family: Option<String>,
    /// Завершать потомков корневых процессов, кроме защищённых системных.
    #[serde(default = "default_true")]
    pub kill_descendants: bool,
    /// Имена помощников, показанные пользователю при диагностике. Сами по
    /// себе они не становятся корнями: это метаданные для интерфейса.
    #[serde(default)]
    pub approved_helpers: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BlockedApp {
    /// Имя исполняемого файла для простого режима (process-watcher), напр. "telegram.exe"
    pub exe_name: String,
    /// Отображаемое имя в интерфейсе
    pub display_name: String,
    /// Включена ли блокировка этого приложения
    pub enabled: bool,
    /// Установлен ли надёжный режим через IFEO (требует прав администратора)
    pub ifeo_enabled: bool,
    /// Необязательный профиль полного завершения (службы + все процессы).
    #[serde(default)]
    pub shutdown_profile: Option<ShutdownProfile>,
    /// Сетевой карантин Windows Filtering Platform при потере VPN.
    #[serde(default)]
    pub wfp_enabled: bool,
    /// Полные пути только к собственным исполняемым файлам приложения.
    /// WFP работает по пути, а не по имени процесса. Универсальные помощники
    /// (node.exe, python.exe, cmd.exe) сюда не добавляются.
    #[serde(default)]
    pub executable_paths: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BlockedDomain {
    pub domain: String,
    pub enabled: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SiteEntry {
    pub url: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AppConfig {
    #[serde(default)]
    pub run_on_startup: bool,

    /// Автоматический read-only-снимок при запуске NetGuardian. Фактический
    /// запуск дополнительно требует включённой WFP-защиты Claude.
    #[serde(default = "default_true")]
    pub claude_snapshot_on_startup: bool,

    /// Период глубоких снимков в минутах; 0 отключает расписание.
    #[serde(default = "default_claude_snapshot_interval_minutes")]
    pub claude_snapshot_interval_minutes: u64,

    #[serde(default)]
    pub sites: Vec<SiteEntry>,

    /// Выбранный сервер ручного измерения скорости: "auto" или id из
    /// встроенного списка speedtest. Неизвестные id безопасно заменяются на auto.
    #[serde(default = "default_speedtest_endpoint")]
    pub speedtest_endpoint: String,

    #[serde(default)]
    pub blocked_apps: Vec<BlockedApp>,

    #[serde(default)]
    pub blocked_domains: Vec<BlockedDomain>,

    #[serde(default)]
    pub window_geometry: Option<serde_json::Value>,

    /// Какой способ определения VPN использовать первым.
    /// "adapter" | "proxy" | "public_ip" — пробуются по очереди как фолбэк,
    /// это поле задаёт только порядок, а не единственный источник истины.
    #[serde(default = "default_vpn_detection_order")]
    pub vpn_detection_order: Vec<String>,

    /// Имена подстрок виртуальных адаптеров, которые считаются VPN
    /// (Hiddify/sing-box TUN, AmneziaWG, WireGuard и т.д.)
    #[serde(default = "default_vpn_adapter_hints")]
    pub vpn_adapter_hints: Vec<String>,

    /// Подстроки адаптеров, которые НИКОГДА не считаются VPN, даже если
    /// совпали с vpn_adapter_hints. Проверяются раньше hints — нужно,
    /// например, потому что встроенный в Windows псевдоадаптер
    /// "Teredo Tunneling Pseudo-Interface" содержит подстроку "tun" (от
    /// "Tunneling") и без этого списка ошибочно распознавался бы как VPN.
    #[serde(default = "default_vpn_adapter_exclude_hints")]
    pub vpn_adapter_exclude_hints: Vec<String>,
}

fn default_speedtest_endpoint() -> String {
    "auto".into()
}

fn default_vpn_detection_order() -> Vec<String> {
    vec!["adapter".into(), "public_ip".into()]
}

fn default_vpn_adapter_hints() -> Vec<String> {
    vec![
        "wintun".into(),
        "wireguard".into(),
        "amneziawg".into(),
        "hiddify".into(),
        "sing-box".into(),
        "tun".into(),
        "tap".into(),
    ]
}

fn default_vpn_adapter_exclude_hints() -> Vec<String> {
    vec![
        // Встроенные в Windows псевдоадаптеры IPv6-перехода — всегда
        // присутствуют в системе и часто в статусе "up", но не VPN.
        "teredo".into(),
        "isatap".into(),
        "6to4".into(),
        // На всякий случай — не-VPN виртуальные интерфейсы, которые
        // теоретически могли бы зацепиться за широкие подстроки вроде "tap".
        "loopback".into(),
        "bluetooth".into(),
    ]
}

impl Default for AppConfig {
    fn default() -> Self {
        Self {
            run_on_startup: false,
            claude_snapshot_on_startup: true,
            claude_snapshot_interval_minutes: default_claude_snapshot_interval_minutes(),
            sites: Vec::new(),
            speedtest_endpoint: default_speedtest_endpoint(),
            blocked_apps: Vec::new(),
            blocked_domains: Vec::new(),
            window_geometry: None,
            vpn_detection_order: default_vpn_detection_order(),
            vpn_adapter_hints: default_vpn_adapter_hints(),
            vpn_adapter_exclude_hints: default_vpn_adapter_exclude_hints(),
        }
    }
}

pub fn config_dir() -> PathBuf {
    #[cfg(debug_assertions)]
    if let Some(path) = std::env::var_os("NETGUARDIAN_CONFIG_DIR") {
        let path = PathBuf::from(path);
        let _ = fs::create_dir_all(&path);
        return path;
    }

    let base = directories::BaseDirs::new()
        .map(|b| b.data_dir().to_path_buf()) // %APPDATA% on Windows
        .unwrap_or_else(|| PathBuf::from("."));
    let path = base.join(APP_NAME);
    let _ = fs::create_dir_all(&path);
    path
}

pub fn config_path() -> PathBuf {
    config_dir().join("config.json")
}

pub fn load_config() -> AppConfig {
    let path = config_path();
    if !path.exists() {
        let cfg = AppConfig::default();
        let _ = save_config(&cfg);
        return cfg;
    }
    match fs::read_to_string(&path) {
        Ok(data) => serde_json::from_str::<AppConfig>(&data).unwrap_or_else(|_| {
            let cfg = AppConfig::default();
            let _ = save_config(&cfg);
            cfg
        }),
        Err(_) => AppConfig::default(),
    }
}

pub fn save_config(cfg: &AppConfig) -> anyhow::Result<()> {
    let path = config_path();
    let tmp_path = path.with_extension("tmp");
    let data = serde_json::to_string_pretty(cfg)?;
    fs::write(&tmp_path, data)?;
    fs::rename(&tmp_path, &path)?; // атомарная замена, как в старой версии
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn legacy_blocked_app_has_no_shutdown_profile() {
        let app: BlockedApp = serde_json::from_str(
            r#"{
                "exe_name":"claude.exe",
                "display_name":"Claude",
                "enabled":true,
                "ifeo_enabled":false
            }"#,
        )
        .expect("legacy config");
        assert!(app.shutdown_profile.is_none());
        assert!(!app.wfp_enabled);
        assert!(app.executable_paths.is_empty());
    }

    #[test]
    fn shutdown_profile_defaults_to_safe_descendant_handling() {
        let profile: ShutdownProfile = serde_json::from_str("{}").expect("defaults");
        assert!(profile.kill_descendants);
        assert!(profile.process_names.is_empty());
        assert!(profile.service_names.is_empty());
        assert!(profile.approved_helpers.is_empty());
    }

    #[test]
    fn legacy_config_gets_safe_automation_defaults() {
        let cfg: AppConfig = serde_json::from_str("{}").expect("legacy config");
        assert!(cfg.claude_snapshot_on_startup);
        assert_eq!(cfg.claude_snapshot_interval_minutes, 15);
        assert_eq!(cfg.speedtest_endpoint, "auto");
    }

    #[test]
    fn snapshot_interval_accepts_only_ui_choices() {
        for minutes in CLAUDE_SNAPSHOT_INTERVALS_MINUTES {
            assert!(is_valid_claude_snapshot_interval(minutes));
        }
        assert!(!is_valid_claude_snapshot_interval(1));
        assert!(!is_valid_claude_snapshot_interval(10));
    }
}
