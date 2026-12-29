//! Ручное измерение HTTP-задержки и пропускной способности.
//!
//! Используются только предназначенные для speedtest endpoint'ы Cloudflare и
//! публичные серверы из каталога LibreSpeed. Скачанные чанки сразу отбрасываются,
//! а отправляемый буфер содержит лишь сгенерированные байты. Результаты никуда
//! не отправляются и не сохраняются: провайдер видит сами HTTP-запросы, но
//! отдельной телеметрии с итогами измерения NetGuardian не создаёт.

use std::fmt;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};

use reqwest::Client;
use serde::Serialize;
use tokio::sync::Notify;
use tokio::task::JoinSet;
use tokio::time::{sleep_until, timeout};

pub const AUTO_ENDPOINT_ID: &str = "auto";
pub const USER_AGENT: &str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36";

const LATENCY_SAMPLES: usize = 5;
const AUTO_LATENCY_SAMPLES: usize = 2;
const PARALLEL_STREAMS: usize = 3;
const TRANSFER_DURATION: Duration = Duration::from_secs(6);
const DOWNLOAD_LIMIT_BYTES: u64 = 48_000_000;
const UPLOAD_LIMIT_BYTES: u64 = 24_000_000;
const UPLOAD_REQUEST_BYTES: usize = 2_000_000;

#[derive(Debug, Clone, Copy, Serialize)]
pub struct SpeedTestEndpoint {
    pub id: &'static str,
    pub location: &'static str,
    pub provider: &'static str,
    #[serde(skip)]
    pub download_url: &'static str,
    #[serde(skip)]
    pub upload_url: &'static str,
    #[serde(skip)]
    pub ping_url: &'static str,
}

// Источник LibreSpeed: https://librespeed.org/backend-servers/servers.php
// Список намеренно встроен: приложение не скачивает каталог и не обращается
// к произвольным URL из конфигурации.
const ENDPOINTS: &[SpeedTestEndpoint] = &[
    SpeedTestEndpoint {
        id: "cloudflare",
        location: "Ближайший узел · Anycast",
        provider: "Cloudflare",
        download_url: "https://speed.cloudflare.com/__down?bytes=8000000",
        upload_url: "https://speed.cloudflare.com/__up",
        ping_url: "https://speed.cloudflare.com/__down?bytes=0",
    },
    SpeedTestEndpoint {
        id: "frankfurt-clouvider",
        location: "Франкфурт · Германия",
        provider: "Clouvider · LibreSpeed",
        download_url: "https://fra.speedtest.clouvider.net/backend/garbage.php?ckSize=4",
        upload_url: "https://fra.speedtest.clouvider.net/backend/empty.php",
        ping_url: "https://fra.speedtest.clouvider.net/backend/empty.php",
    },
    SpeedTestEndpoint {
        id: "amsterdam-clouvider",
        location: "Амстердам · Нидерланды",
        provider: "Clouvider · LibreSpeed",
        download_url: "https://ams.speedtest.clouvider.net/backend/garbage.php?ckSize=4",
        upload_url: "https://ams.speedtest.clouvider.net/backend/empty.php",
        ping_url: "https://ams.speedtest.clouvider.net/backend/empty.php",
    },
    SpeedTestEndpoint {
        id: "london-clouvider",
        location: "Лондон · Великобритания",
        provider: "Clouvider · LibreSpeed",
        download_url: "https://lon.speedtest.clouvider.net/backend/garbage.php?ckSize=4",
        upload_url: "https://lon.speedtest.clouvider.net/backend/empty.php",
        ping_url: "https://lon.speedtest.clouvider.net/backend/empty.php",
    },
    SpeedTestEndpoint {
        id: "prague-cesnet",
        location: "Прага · Чехия",
        provider: "CESNET · LibreSpeed",
        download_url: "https://speedtest.cesnet.cz/backend/garbage.php?ckSize=4",
        upload_url: "https://speedtest.cesnet.cz/backend/empty.php",
        ping_url: "https://speedtest.cesnet.cz/backend/empty.php",
    },
    SpeedTestEndpoint {
        id: "new-york-clouvider",
        location: "Нью-Йорк · США",
        provider: "Clouvider · LibreSpeed",
        download_url: "https://nyc.speedtest.clouvider.net/backend/garbage.php?ckSize=4",
        upload_url: "https://nyc.speedtest.clouvider.net/backend/empty.php",
        ping_url: "https://nyc.speedtest.clouvider.net/backend/empty.php",
    },
];

pub fn endpoints() -> Vec<SpeedTestEndpoint> {
    ENDPOINTS.to_vec()
}

pub fn is_valid_endpoint(id: &str) -> bool {
    id == AUTO_ENDPOINT_ID || endpoint(id).is_some()
}

fn endpoint(id: &str) -> Option<SpeedTestEndpoint> {
    ENDPOINTS.iter().copied().find(|endpoint| endpoint.id == id)
}

#[derive(Debug, Clone, Default)]
pub struct SpeedTestCancellation {
    inner: Arc<CancellationInner>,
}

#[derive(Debug, Default)]
struct CancellationInner {
    cancelled: AtomicBool,
    notify: Notify,
}

impl SpeedTestCancellation {
    pub fn cancel(&self) {
        self.inner.cancelled.store(true, Ordering::Release);
        self.inner.notify.notify_waiters();
    }

    pub fn is_cancelled(&self) -> bool {
        self.inner.cancelled.load(Ordering::Acquire)
    }

    async fn cancelled(&self) {
        let notified = self.inner.notify.notified();
        if self.is_cancelled() {
            return;
        }
        notified.await;
    }
}

#[derive(Debug)]
pub enum SpeedTestError {
    Cancelled,
    Failed(String),
}

impl SpeedTestError {
    fn failed(message: impl Into<String>) -> Self {
        Self::Failed(message.into())
    }
}

impl fmt::Display for SpeedTestError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Cancelled => write!(f, "Измерение отменено"),
            Self::Failed(message) => f.write_str(message),
        }
    }
}

impl std::error::Error for SpeedTestError {}

type SpeedTestResult<T> = Result<T, SpeedTestError>;

#[derive(Debug, Clone, Default, Serialize)]
pub struct SpeedTestProgress {
    pub stage: String,
    pub message: String,
    pub percent: u8,
    pub endpoint_id: Option<String>,
    pub ping_ms: Option<f64>,
    pub jitter_ms: Option<f64>,
    pub download_mbps: Option<f64>,
    pub upload_mbps: Option<f64>,
}

impl SpeedTestProgress {
    fn new(stage: &str, percent: u8, message: impl Into<String>) -> Self {
        Self {
            stage: stage.into(),
            percent,
            message: message.into(),
            ..Self::default()
        }
    }

    fn for_endpoint(mut self, endpoint: SpeedTestEndpoint) -> Self {
        self.endpoint_id = Some(endpoint.id.into());
        self
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct SpeedTestReport {
    pub endpoint: SpeedTestEndpoint,
    pub auto_selected: bool,
    pub ping_ms: f64,
    pub jitter_ms: f64,
    pub download_mbps: f64,
    pub upload_mbps: f64,
    pub downloaded_bytes: u64,
    pub uploaded_bytes: u64,
    pub duration_ms: u64,
}

#[derive(Debug, Clone, Copy)]
struct LatencyMeasurement {
    ping_ms: f64,
    jitter_ms: f64,
}

#[derive(Debug, Clone, Copy)]
struct TransferMeasurement {
    bytes: u64,
    mbps: f64,
}

fn ensure_active(cancel: &SpeedTestCancellation) -> SpeedTestResult<()> {
    if cancel.is_cancelled() {
        Err(SpeedTestError::Cancelled)
    } else {
        Ok(())
    }
}

fn mbps(bytes: u64, elapsed: Duration) -> f64 {
    let seconds = elapsed.as_secs_f64();
    if seconds <= 0.0 {
        0.0
    } else {
        bytes as f64 * 8.0 / seconds / 1_000_000.0
    }
}

fn median(values: &[f64]) -> f64 {
    let mut sorted = values.to_vec();
    sorted.sort_by(f64::total_cmp);
    let middle = sorted.len() / 2;
    if sorted.len() % 2 == 0 {
        (sorted[middle - 1] + sorted[middle]) / 2.0
    } else {
        sorted[middle]
    }
}

fn jitter(values: &[f64]) -> f64 {
    if values.len() < 2 {
        return 0.0;
    }
    let variation: f64 = values
        .windows(2)
        .map(|pair| (pair[1] - pair[0]).abs())
        .sum();
    variation / (values.len() - 1) as f64
}

async fn measure_latency(
    client: &Client,
    endpoint: SpeedTestEndpoint,
    samples: usize,
    cancel: &SpeedTestCancellation,
) -> SpeedTestResult<LatencyMeasurement> {
    let mut measurements = Vec::with_capacity(samples);
    for _ in 0..samples {
        ensure_active(cancel)?;
        let started = Instant::now();
        let response = tokio::select! {
            _ = cancel.cancelled() => return Err(SpeedTestError::Cancelled),
            result = timeout(Duration::from_secs(5), client.get(endpoint.ping_url).send()) => {
                match result {
                    Ok(response) => response.map_err(|error| {
                        SpeedTestError::failed(format!("Не удалось измерить ping: {error}"))
                    })?,
                    Err(_) => return Err(SpeedTestError::failed("Сервер не ответил на ping за 5 секунд")),
                }
            }
        };
        if !response.status().is_success() {
            return Err(SpeedTestError::failed(format!(
                "Сервер вернул HTTP {} при измерении ping",
                response.status().as_u16()
            )));
        }
        measurements.push(started.elapsed().as_secs_f64() * 1000.0);
    }

    Ok(LatencyMeasurement {
        ping_ms: median(&measurements),
        jitter_ms: jitter(&measurements),
    })
}

async fn select_endpoint<F>(
    client: &Client,
    cancel: &SpeedTestCancellation,
    progress: &mut F,
) -> SpeedTestResult<SpeedTestEndpoint>
where
    F: FnMut(SpeedTestProgress) + Send,
{
    let mut tasks = JoinSet::new();
    for &endpoint in ENDPOINTS {
        let client = client.clone();
        let cancel = cancel.clone();
        tasks.spawn(async move {
            let result = measure_latency(&client, endpoint, AUTO_LATENCY_SAMPLES, &cancel).await;
            (endpoint, result)
        });
    }

    let total = ENDPOINTS.len();
    let mut completed = 0usize;
    let mut best: Option<(SpeedTestEndpoint, LatencyMeasurement)> = None;
    while let Some(joined) = tasks.join_next().await {
        ensure_active(cancel)?;
        let (endpoint, result) = joined
            .map_err(|error| SpeedTestError::failed(format!("Ошибка поиска сервера: {error}")))?;
        completed += 1;
        if let Ok(latency) = result {
            if best
                .as_ref()
                .map(|(_, best_latency)| latency.ping_ms < best_latency.ping_ms)
                .unwrap_or(true)
            {
                best = Some((endpoint, latency));
            }
        }
        let percent = 2 + (completed * 10 / total) as u8;
        progress(SpeedTestProgress::new(
            "selecting",
            percent,
            format!("Проверено серверов: {completed} из {total}"),
        ));
    }

    best.map(|(endpoint, _)| endpoint).ok_or_else(|| {
        SpeedTestError::failed(
            "Ни один сервер не ответил. Проверьте соединение или выберите сервер вручную.",
        )
    })
}

async fn download_worker(
    client: Client,
    endpoint: SpeedTestEndpoint,
    cancel: SpeedTestCancellation,
    total_bytes: Arc<AtomicU64>,
    deadline: tokio::time::Instant,
) -> SpeedTestResult<()> {
    loop {
        ensure_active(&cancel)?;
        if tokio::time::Instant::now() >= deadline
            || total_bytes.load(Ordering::Relaxed) >= DOWNLOAD_LIMIT_BYTES
        {
            return Ok(());
        }

        let mut response = tokio::select! {
            _ = cancel.cancelled() => return Err(SpeedTestError::Cancelled),
            _ = sleep_until(deadline) => return Ok(()),
            result = client.get(endpoint.download_url).send() => {
                result.map_err(|error| SpeedTestError::failed(format!("Ошибка загрузки: {error}")))?
            }
        };
        if !response.status().is_success() {
            return Err(SpeedTestError::failed(format!(
                "Сервер вернул HTTP {} при загрузке",
                response.status().as_u16()
            )));
        }

        loop {
            let chunk = tokio::select! {
                _ = cancel.cancelled() => return Err(SpeedTestError::Cancelled),
                _ = sleep_until(deadline) => break,
                result = response.chunk() => {
                    result.map_err(|error| SpeedTestError::failed(format!("Ошибка чтения загрузки: {error}")))?
                }
            };
            match chunk {
                Some(bytes) => {
                    total_bytes.fetch_add(bytes.len() as u64, Ordering::Relaxed);
                    if total_bytes.load(Ordering::Relaxed) >= DOWNLOAD_LIMIT_BYTES {
                        return Ok(());
                    }
                }
                None => break,
            }
        }
    }
}

async fn upload_worker(
    client: Client,
    endpoint: SpeedTestEndpoint,
    cancel: SpeedTestCancellation,
    total_bytes: Arc<AtomicU64>,
    deadline: tokio::time::Instant,
) -> SpeedTestResult<()> {
    let payload = vec![0xA5; UPLOAD_REQUEST_BYTES];
    loop {
        ensure_active(&cancel)?;
        if tokio::time::Instant::now() >= deadline
            || total_bytes.load(Ordering::Relaxed) >= UPLOAD_LIMIT_BYTES
        {
            return Ok(());
        }

        let response = tokio::select! {
            _ = cancel.cancelled() => return Err(SpeedTestError::Cancelled),
            _ = sleep_until(deadline) => return Ok(()),
            result = client
                .post(endpoint.upload_url)
                .header(reqwest::header::CONTENT_TYPE, "application/octet-stream")
                .body(payload.clone())
                .send() => {
                    result.map_err(|error| SpeedTestError::failed(format!("Ошибка отдачи: {error}")))?
                }
        };
        if !response.status().is_success() {
            return Err(SpeedTestError::failed(format!(
                "Сервер вернул HTTP {} при отдаче",
                response.status().as_u16()
            )));
        }
        total_bytes.fetch_add(payload.len() as u64, Ordering::Relaxed);
    }
}

fn transfer_percent(started: Instant, low: u8, high: u8) -> u8 {
    let fraction =
        (started.elapsed().as_secs_f64() / TRANSFER_DURATION.as_secs_f64()).clamp(0.0, 1.0);
    low + ((high - low) as f64 * fraction) as u8
}

async fn measure_download<F>(
    client: &Client,
    endpoint: SpeedTestEndpoint,
    cancel: &SpeedTestCancellation,
    progress: &mut F,
) -> SpeedTestResult<TransferMeasurement>
where
    F: FnMut(SpeedTestProgress) + Send,
{
    let started = Instant::now();
    let deadline = tokio::time::Instant::from_std(started + TRANSFER_DURATION);
    let total_bytes = Arc::new(AtomicU64::new(0));
    let mut workers = JoinSet::new();
    for _ in 0..PARALLEL_STREAMS {
        workers.spawn(download_worker(
            client.clone(),
            endpoint,
            cancel.clone(),
            total_bytes.clone(),
            deadline,
        ));
    }

    let mut ticker = tokio::time::interval(Duration::from_millis(120));
    ticker.tick().await;
    while !workers.is_empty() {
        tokio::select! {
            joined = workers.join_next() => {
                match joined {
                    Some(Ok(Ok(()))) => {}
                    Some(Ok(Err(error))) => {
                        workers.abort_all();
                        return Err(error);
                    }
                    Some(Err(error)) => {
                        workers.abort_all();
                        return Err(SpeedTestError::failed(format!("Задача загрузки завершилась с ошибкой: {error}")));
                    }
                    None => break,
                }
            }
            _ = ticker.tick() => {
                let bytes = total_bytes.load(Ordering::Relaxed);
                let mut event = SpeedTestProgress::new(
                    "download",
                    transfer_percent(started, 26, 63),
                    format!("Загрузка · {:.1} МБ", bytes as f64 / 1_000_000.0),
                ).for_endpoint(endpoint);
                event.download_mbps = Some(mbps(bytes, started.elapsed()));
                progress(event);
            }
        }
    }

    let bytes = total_bytes.load(Ordering::Relaxed);
    if bytes == 0 {
        return Err(SpeedTestError::failed(
            "Сервер не передал данные для измерения загрузки",
        ));
    }
    Ok(TransferMeasurement {
        bytes,
        mbps: mbps(bytes, started.elapsed()),
    })
}

async fn measure_upload<F>(
    client: &Client,
    endpoint: SpeedTestEndpoint,
    cancel: &SpeedTestCancellation,
    progress: &mut F,
) -> SpeedTestResult<TransferMeasurement>
where
    F: FnMut(SpeedTestProgress) + Send,
{
    let started = Instant::now();
    let deadline = tokio::time::Instant::from_std(started + TRANSFER_DURATION);
    let total_bytes = Arc::new(AtomicU64::new(0));
    let mut workers = JoinSet::new();
    for _ in 0..PARALLEL_STREAMS {
        workers.spawn(upload_worker(
            client.clone(),
            endpoint,
            cancel.clone(),
            total_bytes.clone(),
            deadline,
        ));
    }

    let mut ticker = tokio::time::interval(Duration::from_millis(120));
    ticker.tick().await;
    while !workers.is_empty() {
        tokio::select! {
            joined = workers.join_next() => {
                match joined {
                    Some(Ok(Ok(()))) => {}
                    Some(Ok(Err(error))) => {
                        workers.abort_all();
                        return Err(error);
                    }
                    Some(Err(error)) => {
                        workers.abort_all();
                        return Err(SpeedTestError::failed(format!("Задача отдачи завершилась с ошибкой: {error}")));
                    }
                    None => break,
                }
            }
            _ = ticker.tick() => {
                let bytes = total_bytes.load(Ordering::Relaxed);
                let mut event = SpeedTestProgress::new(
                    "upload",
                    transfer_percent(started, 66, 97),
                    format!("Отдача · {:.1} МБ", bytes as f64 / 1_000_000.0),
                ).for_endpoint(endpoint);
                event.upload_mbps = Some(mbps(bytes, started.elapsed()));
                progress(event);
            }
        }
    }

    let bytes = total_bytes.load(Ordering::Relaxed);
    if bytes == 0 {
        return Err(SpeedTestError::failed(
            "Сервер не подтвердил приём данных для измерения отдачи",
        ));
    }
    Ok(TransferMeasurement {
        bytes,
        mbps: mbps(bytes, started.elapsed()),
    })
}

pub async fn run_speed_test<F>(
    client: &Client,
    selection: &str,
    cancel: SpeedTestCancellation,
    mut progress: F,
) -> SpeedTestResult<SpeedTestReport>
where
    F: FnMut(SpeedTestProgress) + Send,
{
    if !is_valid_endpoint(selection) {
        return Err(SpeedTestError::failed(
            "Выбранный сервер не найден. Выберите другой из списка.",
        ));
    }
    let started = Instant::now();
    let auto_selected = selection == AUTO_ENDPOINT_ID;
    let endpoint = if auto_selected {
        progress(SpeedTestProgress::new(
            "selecting",
            2,
            "Ищу сервер с минимальным ping…",
        ));
        let selected = select_endpoint(client, &cancel, &mut progress).await?;
        progress(
            SpeedTestProgress::new(
                "latency",
                14,
                format!(
                    "Выбран сервер: {} · {}",
                    selected.location, selected.provider
                ),
            )
            .for_endpoint(selected),
        );
        selected
    } else {
        endpoint(selection).expect("validated endpoint")
    };

    progress(
        SpeedTestProgress::new("latency", 15, "Измеряю ping и вариацию задержки…")
            .for_endpoint(endpoint),
    );
    let latency = measure_latency(client, endpoint, LATENCY_SAMPLES, &cancel).await?;
    let mut latency_event = SpeedTestProgress::new(
        "latency",
        25,
        format!(
            "Ping: {:.1} мс · вариация: {:.1} мс",
            latency.ping_ms, latency.jitter_ms
        ),
    )
    .for_endpoint(endpoint);
    latency_event.ping_ms = Some(latency.ping_ms);
    latency_event.jitter_ms = Some(latency.jitter_ms);
    progress(latency_event);

    let download = measure_download(client, endpoint, &cancel, &mut progress).await?;
    let mut download_event = SpeedTestProgress::new(
        "download",
        65,
        format!("Загрузка: {:.1} Мбит/с", download.mbps),
    )
    .for_endpoint(endpoint);
    download_event.ping_ms = Some(latency.ping_ms);
    download_event.jitter_ms = Some(latency.jitter_ms);
    download_event.download_mbps = Some(download.mbps);
    progress(download_event);

    let upload = measure_upload(client, endpoint, &cancel, &mut progress).await?;
    let report = SpeedTestReport {
        endpoint,
        auto_selected,
        ping_ms: latency.ping_ms,
        jitter_ms: latency.jitter_ms,
        download_mbps: download.mbps,
        upload_mbps: upload.mbps,
        downloaded_bytes: download.bytes,
        uploaded_bytes: upload.bytes,
        duration_ms: started.elapsed().as_millis() as u64,
    };
    let mut complete =
        SpeedTestProgress::new("complete", 100, "Измерение завершено").for_endpoint(endpoint);
    complete.ping_ms = Some(report.ping_ms);
    complete.jitter_ms = Some(report.jitter_ms);
    complete.download_mbps = Some(report.download_mbps);
    complete.upload_mbps = Some(report.upload_mbps);
    progress(complete);
    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mbps_uses_decimal_megabits() {
        assert_eq!(mbps(1_000_000, Duration::from_secs(1)), 8.0);
        assert_eq!(mbps(2_500_000, Duration::from_millis(500)), 40.0);
        assert_eq!(mbps(100, Duration::ZERO), 0.0);
    }

    #[test]
    fn median_handles_odd_and_even_samples() {
        assert_eq!(median(&[30.0, 10.0, 20.0]), 20.0);
        assert_eq!(median(&[40.0, 10.0, 30.0, 20.0]), 25.0);
    }

    #[test]
    fn jitter_is_mean_absolute_delay_variation() {
        assert_eq!(jitter(&[10.0, 14.0, 11.0, 13.0]), 3.0);
        assert_eq!(jitter(&[10.0]), 0.0);
    }

    #[test]
    fn endpoint_catalog_is_safe_and_unique() {
        let mut ids = std::collections::HashSet::new();
        for endpoint in ENDPOINTS {
            assert!(ids.insert(endpoint.id));
            assert!(endpoint.download_url.starts_with("https://"));
            assert!(endpoint.upload_url.starts_with("https://"));
            assert!(endpoint.ping_url.starts_with("https://"));
            assert!(is_valid_endpoint(endpoint.id));
        }
        assert!(is_valid_endpoint(AUTO_ENDPOINT_ID));
        assert!(!is_valid_endpoint("https://example.com"));
        assert!(!is_valid_endpoint("unknown"));
    }

    #[tokio::test]
    async fn cancellation_is_shared_between_clones() {
        let cancel = SpeedTestCancellation::default();
        let clone = cancel.clone();
        clone.cancel();
        assert!(cancel.is_cancelled());
        timeout(Duration::from_millis(50), cancel.cancelled())
            .await
            .expect("cancelled future completes");
    }

    /// Отмена должна разорвать активные HTTP-запросы и завершить команду.
    #[tokio::test]
    #[ignore = "real network traffic"]
    async fn live_cancellation_stops_measurement() {
        let client = Client::builder()
            .user_agent(USER_AGENT)
            .connect_timeout(Duration::from_secs(4))
            .timeout(Duration::from_secs(12))
            .build()
            .expect("HTTP client");
        let cancellation = SpeedTestCancellation::default();
        let cancel_clone = cancellation.clone();
        let cancel_task = tokio::spawn(async move {
            tokio::time::sleep(Duration::from_millis(400)).await;
            cancel_clone.cancel();
        });
        let result = run_speed_test(&client, "cloudflare", cancellation, |_| {}).await;
        cancel_task.await.expect("cancellation task");
        assert!(matches!(result, Err(SpeedTestError::Cancelled)));
    }

    /// Ручная проверка автоматического выбора без загрузки и отдачи.
    #[tokio::test]
    #[ignore = "real network traffic"]
    async fn live_auto_endpoint_selection() {
        let client = Client::builder()
            .user_agent(USER_AGENT)
            .connect_timeout(Duration::from_secs(4))
            .timeout(Duration::from_secs(12))
            .build()
            .expect("HTTP client");
        let selected = select_endpoint(&client, &SpeedTestCancellation::default(), &mut |_| {})
            .await
            .expect("at least one endpoint responds");
        println!("Auto-selected: {selected:#?}");
    }

    /// Ручная проверка всего HTTP-движка; расходует реальный сетевой трафик.
    /// По умолчанию используется Cloudflare; NETGUARDIAN_SPEEDTEST_LIVE_ENDPOINT
    /// позволяет указать другой id из встроенного каталога.
    #[tokio::test]
    #[ignore = "real network traffic"]
    async fn live_endpoint_measurement() {
        let selection = std::env::var("NETGUARDIAN_SPEEDTEST_LIVE_ENDPOINT")
            .unwrap_or_else(|_| "cloudflare".into());
        let client = Client::builder()
            .user_agent(USER_AGENT)
            .connect_timeout(Duration::from_secs(4))
            .timeout(Duration::from_secs(12))
            .build()
            .expect("HTTP client");
        let report = run_speed_test(
            &client,
            &selection,
            SpeedTestCancellation::default(),
            |_| {},
        )
        .await
        .expect("live endpoint speedtest");
        assert!(report.ping_ms > 0.0);
        assert!(report.download_mbps > 0.0);
        assert!(report.upload_mbps > 0.0);
        assert!(report.downloaded_bytes > 0);
        assert!(report.uploaded_bytes > 0);
        println!("{report:#?}");
    }
}
