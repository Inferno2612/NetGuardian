//! Блокировка запуска приложений, пока VPN выключен.
//!
//! Два режима (см. README):
//! - Простой («process-watcher», по умолчанию): фоновый цикл в этом файле
//!   каждую секунду сверяет список запущенных процессов со списком
//!   заблокированных в config.rs и завершает совпавшие вместе со всем
//!   деревом их дочерних процессов, если VPN не подключён. Не требует прав
//!   администратора (кроме случая, когда сам блокируемый процесс запущен
//!   от администратора — тогда Windows не даст его закрыть). Приложение
//!   может успеть мигнуть на экране на долю секунды.
//! - Надёжный (IFEO, core/ifeo.rs): приложение в принципе не запускается,
//!   но требует прав администратора на включение.
//!
//! Окно-уведомление (`show_block_notice`) общее для обоих режимов.
//!
//! Каждое срабатывание вотчера пишется в %APPDATA%\NetGuardian\blocker.log
//! (PID, родитель, результат завершения) — для диагностики.

use std::collections::{HashMap, HashSet};
use std::io::Write;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde::Serialize;
use sysinfo::{Pid, System};
use tauri::{AppHandle, Emitter, Manager, WebviewUrl, WebviewWindowBuilder};

use crate::termination::{
    collect_tree, normalize, normalized_name, protected_pids, refresh_processes,
};

use netguardian_core::config::BlockedApp;
use netguardian_core::vpn::VpnState;

const SCAN_INTERVAL: Duration = Duration::from_millis(1000);
const VPN_RECHECK_INTERVAL: Duration = Duration::from_secs(2);

/// Окно-уведомление для одного и того же приложения показываем не чаще,
/// чем раз в это время. Это единственный механизм против спама — сама
/// блокировка (завершение процессов) при этом НИКОГДА не приостанавливается.
const NOTICE_COOLDOWN: Duration = Duration::from_secs(15);

#[derive(Clone, Serialize)]
struct NoticePayload {
    app_name: String,
}

/// Дописывает строку в %APPDATA%\NetGuardian\blocker.log (с простой
/// ротацией по размеру, чтобы файл не рос бесконечно при цикле перезапусков).
fn log_line(msg: &str) {
    let path = netguardian_core::config::config_dir().join("blocker.log");
    if let Ok(meta) = std::fs::metadata(&path) {
        if meta.len() > 512 * 1024 {
            let _ = std::fs::rename(&path, path.with_extension("log.old"));
        }
    }
    let ts = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    if let Ok(mut f) = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&path)
    {
        let _ = writeln!(f, "[{ts}] {msg}");
    }
}

/// Показывает (или обновляет, если уже открыто) окно-уведомление
/// «включите VPN» для указанного приложения.
pub fn show_block_notice(app: &AppHandle, display_name: &str) {
    let payload = NoticePayload {
        app_name: display_name.to_string(),
    };

    if let Some(win) = app.get_webview_window("block-notice") {
        // Окно уже открыто — только обновляем текст, фокус не перехватываем
        // (иначе при повторных срабатываниях оно будет постоянно "прыгать"
        // поверх всего, что пользователь делает).
        let _ = win.emit("notice-update", payload);
        let _ = win.show();
        return;
    }

    let encoded = urlencoding::encode(display_name).into_owned();
    let url = WebviewUrl::App(format!("notice.html?app={encoded}").into());

    let builder = WebviewWindowBuilder::new(app, "block-notice", url)
        .title("NetGuardian")
        .inner_size(420.0, 270.0)
        .resizable(false)
        .decorations(true)
        .center()
        .always_on_top(true)
        .transparent(true);

    match builder.build() {
        Ok(win) => {
            #[cfg(target_os = "windows")]
            {
                use window_vibrancy::{apply_acrylic, apply_mica};
                if apply_mica(&win, None).is_err() {
                    let _ = apply_acrylic(&win, Some((18, 18, 24, 160)));
                }
            }
            let _ = win.emit("notice-update", payload);
        }
        Err(e) => {
            eprintln!("Не удалось создать окно-уведомление: {e}");
        }
    }
}

/// Фоновый цикл процесс-вотчера. Запускается один раз в setup() через
/// tauri::async_runtime::spawn и работает всё время жизни приложения.
pub async fn run_watcher(app: AppHandle) {
    let mut sys = System::new();
    let mut last_vpn_check = Instant::now() - VPN_RECHECK_INTERVAL - Duration::from_secs(1);
    let mut vpn_connected = false;
    let mut notice_cooldown: HashMap<String, Instant> = HashMap::new();
    // PID-ы совпавших процессов на прошлом скане — чтобы отличать «приложение
    // снова запустили» от «старый процесс, который не удаётся завершить».
    let mut prev_seeds: HashSet<Pid> = HashSet::new();
    // PID-ы, которые не удалось завершить и о которых уже написано в лог.
    let mut stuck_logged: HashSet<Pid> = HashSet::new();
    let mut ifeo_admin_warned = false;
    let mut service_errors_logged: HashSet<String> = HashSet::new();
    let mut wfp = crate::wfp::WfpController::default();
    let mut last_wfp_error: Option<String> = None;
    let mut wfp_path_warnings: HashSet<String> = HashSet::new();

    log_line("вотчер запущен");

    loop {
        tokio::time::sleep(SCAN_INTERVAL).await;

        let state = app.state::<crate::AppState>();
        let (blocked_apps, order, hints, exclude_hints): (
            Vec<BlockedApp>,
            Vec<String>,
            Vec<String>,
            Vec<String>,
        ) = {
            let cfg = state.config.lock().unwrap();
            (
                cfg.blocked_apps.clone(),
                cfg.vpn_detection_order.clone(),
                cfg.vpn_adapter_hints.clone(),
                cfg.vpn_adapter_exclude_hints.clone(),
            )
        };

        let enabled: Vec<&BlockedApp> = blocked_apps.iter().filter(|a| a.enabled).collect();
        let any_ifeo = blocked_apps.iter().any(|a| a.ifeo_enabled);
        let any_wfp = enabled.iter().any(|a| a.wfp_enabled);
        if enabled.is_empty() && !any_ifeo {
            wfp.clear();
            continue;
        }

        if last_vpn_check.elapsed() >= VPN_RECHECK_INTERVAL {
            let status =
                netguardian_core::vpn::detect_vpn_status(&order, &hints, &exclude_hints).await;
            let now_connected = status.state == VpnState::Connected;
            if now_connected != vpn_connected {
                log_line(&format!(
                    "статус VPN: {:?} (метод: {}, адаптер: {})",
                    status.state,
                    status.method,
                    status
                        .matched_adapter
                        .as_ref()
                        .map(|a| a.name.as_str())
                        .unwrap_or("—")
                ));
            }
            vpn_connected = now_connected;
            last_vpn_check = Instant::now();

            // WFP привязывается к полному пути. Пока приложение запущено,
            // запоминаем актуальные пути (у MSIX Claude они меняются после
            // обновления), не включая общих потомков node/python/cmd.
            if any_wfp {
                refresh_processes(&mut sys);
                let mut config_changed = false;
                {
                    let mut cfg = state.config.lock().unwrap();
                    for app_cfg in cfg
                        .blocked_apps
                        .iter_mut()
                        .filter(|a| a.enabled && a.wfp_enabled)
                    {
                        let discovered = crate::wfp::discover_paths(&sys, app_cfg);
                        let paths = crate::wfp::dedup_paths(
                            crate::wfp::existing_paths(app_cfg)
                                .into_iter()
                                .chain(discovered),
                        );
                        if paths != app_cfg.executable_paths {
                            app_cfg.executable_paths = paths;
                            config_changed = true;
                        }
                    }
                    if config_changed {
                        if let Err(error) = netguardian_core::config::save_config(&cfg) {
                            log_line(&format!(
                                "WFP: не удалось сохранить пути приложений: {error}"
                            ));
                        }
                    }
                }
            }

            // IFEO-перехват активен только пока VPN выключен (см. ifeo::suspend_guard).
            if any_ifeo {
                if netguardian_core::elevation::is_admin() {
                    for a in blocked_apps.iter().filter(|a| a.ifeo_enabled) {
                        let want_active = !vpn_connected && a.enabled;
                        let res = if want_active {
                            netguardian_core::ifeo::resume_guard(&a.exe_name)
                        } else {
                            netguardian_core::ifeo::suspend_guard(&a.exe_name)
                        };
                        match res {
                            Ok(true) => log_line(&format!(
                                "IFEO для {}: {}",
                                a.exe_name,
                                if want_active {
                                    "включён (VPN выключен)"
                                } else {
                                    "приостановлен (VPN включён)"
                                }
                            )),
                            Ok(false) => {}
                            Err(e) => log_line(&format!("IFEO для {}: ошибка {e}", a.exe_name)),
                        }
                    }
                } else if !ifeo_admin_warned {
                    ifeo_admin_warned = true;
                    log_line("IFEO: нет прав администратора — не могу приостанавливать перехват при включённом VPN");
                }
            }
        }

        // Сетевой карантин включаем до завершения процессов. При сбое
        // транзакции прежний набор фильтров сохраняется, а процесс-вотчер
        // продолжает работать как независимый второй барьер.
        let should_arm_wfp = !vpn_connected && any_wfp;
        let mut wfp_paths = Vec::new();
        if should_arm_wfp {
            for app_cfg in enabled.iter().filter(|a| a.wfp_enabled) {
                let paths = crate::wfp::existing_paths(app_cfg);
                if paths.is_empty() {
                    if wfp_path_warnings.insert(app_cfg.exe_name.clone()) {
                        log_line(&format!(
                            "WFP для {}: нет доступного пути к .exe; запустите приложение при включённом VPN",
                            app_cfg.display_name
                        ));
                    }
                } else {
                    wfp_path_warnings.remove(&app_cfg.exe_name);
                    wfp_paths.extend(paths);
                }
            }
        }
        if !should_arm_wfp || !wfp_paths.is_empty() {
            match wfp.sync(&wfp_paths) {
                Ok(true) => {
                    last_wfp_error = None;
                    log_line(&format!(
                        "WFP-карантин: {}, фильтров: {}",
                        if should_arm_wfp {
                            "включён"
                        } else {
                            "выключен"
                        },
                        wfp.active_filter_count()
                    ));
                }
                Ok(false) => {}
                Err(error) => {
                    if last_wfp_error.as_deref() != Some(error.as_str()) {
                        log_line(&format!("WFP-карантин: {error}"));
                        last_wfp_error = Some(error);
                    }
                }
            }
        }

        if vpn_connected || enabled.is_empty() {
            prev_seeds.clear();
            stuck_logged.clear();
            continue; // VPN включён (или нечего блокировать)
        }

        // Профиль полного завершения сначала останавливает независимые службы.
        // Их тип автозапуска не изменяется: после восстановления VPN пользователь
        // может запустить Claude и службу штатно.
        for app_cfg in enabled.iter() {
            let Some(profile) = &app_cfg.shutdown_profile else {
                continue;
            };
            for service_name in &profile.service_names {
                if !netguardian_core::elevation::is_admin() {
                    if service_errors_logged.insert(format!("admin:{service_name}")) {
                        log_line(&format!(
                            "служба {service_name}: нужны права администратора для остановки"
                        ));
                    }
                    continue;
                }
                match crate::termination::stop_service(service_name) {
                    Ok(true) => log_line(&format!(
                        "служба {service_name}: отправлен запрос остановки"
                    )),
                    Ok(false) => {}
                    Err(error) => {
                        if service_errors_logged.insert(format!("{service_name}:{error}")) {
                            log_line(&format!("служба {service_name}: ошибка остановки: {error}"));
                        }
                    }
                }
            }
        }

        refresh_processes(&mut sys);

        let profile_service_names: Vec<String> = enabled
            .iter()
            .filter_map(|app_cfg| app_cfg.shutdown_profile.as_ref())
            .flat_map(|profile| profile.service_names.iter().cloned())
            .collect();
        let active_service_pids = crate::termination::active_service_pids(&profile_service_names);

        // Карта "родитель → дети" на этот момент времени.
        let mut children: HashMap<Pid, Vec<Pid>> = HashMap::new();
        for (pid, p) in sys.processes() {
            if let Some(parent) = p.parent() {
                children.entry(parent).or_default().push(*pid);
            }
        }

        let protected = protected_pids(&sys);

        // Группируем процессы-"семена" (совпавшие по имени) по приложению.
        let mut seeds_by_app: HashMap<&str, Vec<Pid>> = HashMap::new();
        for (pid, p) in sys.processes() {
            let Some(pname) = normalized_name(p) else {
                continue;
            };
            if let Some(matched) = enabled.iter().find(|a| {
                normalize(&a.exe_name) == pname
                    || a.shutdown_profile
                        .as_ref()
                        .map(|profile| {
                            profile
                                .process_names
                                .iter()
                                .any(|name| normalize(name) == pname)
                        })
                        .unwrap_or(false)
            }) {
                seeds_by_app
                    .entry(matched.exe_name.as_str())
                    .or_default()
                    .push(*pid);
            }
        }

        let current_seeds: HashSet<Pid> = seeds_by_app.values().flatten().copied().collect();

        for (exe_name, seeds) in seeds_by_app {
            let Some(app_cfg) = enabled.iter().find(|a| a.exe_name == exe_name) else {
                continue;
            };

            let kill_descendants = app_cfg
                .shutdown_profile
                .as_ref()
                .map(|profile| profile.kill_descendants)
                .unwrap_or(true);
            let targets = if kill_descendants {
                collect_tree(&seeds, &children, &protected)
            } else {
                seeds
                    .iter()
                    .copied()
                    .filter(|pid| !protected.contains(pid))
                    .collect()
            };
            if targets.is_empty() {
                continue; // все совпавшие процессы оказались защищёнными
            }

            let new_seed = seeds.iter().any(|p| !prev_seeds.contains(p));

            let describe = |pid: &Pid| -> String {
                match sys.process(*pid) {
                    Some(p) => {
                        let path = p
                            .exe()
                            .map(|x| x.display().to_string())
                            .unwrap_or_else(|| "?".into());
                        let parent = p
                            .parent()
                            .map(|pp| {
                                let n = sys
                                    .process(pp)
                                    .map(|x| x.name().to_string_lossy().to_string())
                                    .unwrap_or_else(|| "?".into());
                                format!("{n}({pp})")
                            })
                            .unwrap_or_else(|| "—".into());
                        format!(
                            "{}({}) путь={} родитель={} старт={}",
                            p.name().to_string_lossy(),
                            pid,
                            path,
                            parent,
                            p.start_time()
                        )
                    }
                    None => format!("?({pid})"),
                }
            };

            let mut killed = 0usize;
            let mut failed: Vec<Pid> = Vec::new();
            for pid in &targets {
                if active_service_pids.contains(pid) {
                    continue; // Активную службу останавливаем только через SCM.
                }
                if let Some(p) = sys.process(*pid) {
                    if p.kill() {
                        killed += 1;
                    } else {
                        failed.push(*pid);
                    }
                }
            }

            log_line(&format!(
                "приложение «{}»: совпавших {}, в дереве {}, завершено {}, не удалось {}, новых запусков: {}",
                app_cfg.display_name,
                seeds.len(),
                targets.len(),
                killed,
                failed.len(),
                if new_seed { "да" } else { "нет" }
            ));
            if killed > 0 && new_seed {
                for pid in targets.iter().take(12) {
                    log_line(&format!("    цель: {}", describe(pid)));
                }
            }
            for pid in &failed {
                if stuck_logged.insert(*pid) {
                    log_line(&format!(
                        "    НЕ УДАЛОСЬ завершить: {} — вероятно, запущен от администратора/как служба; запустите NetGuardian от администратора",
                        describe(pid)
                    ));
                }
            }

            // Окно показываем только если приложение действительно (пере)запустили
            // или мы что-то завершили; процесс, который просто не удаётся убить,
            // не должен вызывать уведомление каждые 15 секунд.
            let due = notice_cooldown
                .get(&app_cfg.exe_name)
                .map(|t| t.elapsed() >= NOTICE_COOLDOWN)
                .unwrap_or(true);
            if due && (killed > 0 || new_seed) {
                show_block_notice(&app, &app_cfg.display_name);
                notice_cooldown.insert(app_cfg.exe_name.clone(), Instant::now());
            }
        }

        prev_seeds = current_seeds;
        stuck_logged.retain(|p| sys.process(*p).is_some());
    }
}
