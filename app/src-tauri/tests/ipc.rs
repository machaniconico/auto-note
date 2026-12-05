use std::{ffi::OsString, path::Path, time::Duration};

use auto_note::{
    error::ErrorKind,
    sidecar::{DEFAULT_PYTHON, SidecarCommand},
    supervisor::{Config, Supervisor, SupervisorEvent},
};
use serde_json::{Value, json};
use tokio::{
    sync::mpsc,
    time::{sleep, timeout},
};

const TEST_LIMIT: Duration = Duration::from_secs(4);

fn fixture(
    mode: &str,
    audit: &Path,
    config: Config,
) -> (Supervisor, mpsc::UnboundedReceiver<SupervisorEvent>) {
    let args: [OsString; 3] = [
        concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/tests/fixtures/fake_sidecar.py"
        )
        .into(),
        mode.into(),
        audit.as_os_str().to_owned(),
    ];
    let (send, events) = mpsc::unbounded_channel();
    let supervisor = Supervisor::start(
        SidecarCommand::new(DEFAULT_PYTHON, args),
        config,
        move |event| {
            let _ = send.send(event);
        },
    );
    (supervisor, events)
}

fn normal_config() -> Config {
    Config {
        request_timeout: Duration::from_secs(2),
        shutdown_grace: Duration::from_millis(500),
        ..Config::default()
    }
}

fn fast_pings() -> Config {
    Config {
        ping_interval: Duration::from_millis(120),
        ping_timeout: Duration::from_millis(80),
        ..normal_config()
    }
}

async fn hello(supervisor: &Supervisor) -> Value {
    supervisor
        .request(
            "system.hello",
            json!({ "clientProtocol": 1, "clientVersion": "test" }),
        )
        .await
        .unwrap()
}

async fn fatal_event(events: &mut mpsc::UnboundedReceiver<SupervisorEvent>) {
    assert!(matches!(
        timeout(TEST_LIMIT, events.recv()).await.unwrap(),
        Some(SupervisorEvent::Fatal(error)) if error.kind == ErrorKind::Internal
    ));
}

fn entries(audit: &Path) -> Vec<String> {
    std::fs::read_to_string(audit)
        .unwrap_or_default()
        .lines()
        .map(str::to_owned)
        .collect()
}

async fn wait_for(audit: &Path, entry: &str, count: usize) {
    timeout(TEST_LIMIT, async {
        while entries(audit).iter().filter(|line| *line == entry).count() < count {
            sleep(Duration::from_millis(5)).await;
        }
    })
    .await
    .unwrap();
}

#[tokio::test]
async fn response_correlates_by_id_out_of_order() {
    let temp = tempfile::tempdir().unwrap();
    let audit = temp.path().join("audit");
    let (supervisor, _) = fixture("reorder", &audit, normal_config());
    let first_value = json!({"value": "最初"});
    let second_value = json!({"value": "次"});
    let (first, second) = tokio::join!(
        supervisor.request("test.echo", first_value.clone()),
        async {
            wait_for(&audit, "test.echo", 1).await;
            supervisor.request("test.echo", second_value.clone()).await
        },
    );
    assert_eq!(first.unwrap(), first_value);
    assert_eq!(second.unwrap(), second_value);
    supervisor.shutdown().await;
}

#[tokio::test]
async fn request_times_out() {
    let temp = tempfile::tempdir().unwrap();
    let config = Config {
        request_timeout: Duration::from_millis(500),
        ..normal_config()
    };
    let audit = temp.path().join("audit");
    let (supervisor, _) = fixture("normal", &audit, config);
    let error = supervisor
        .request("test.silent", json!({}))
        .await
        .unwrap_err();
    assert_eq!(error.kind, ErrorKind::Internal);
    assert_eq!(error.message, "応答がありませんでした");
    assert!(entries(&audit).iter().any(|entry| entry == "test.silent"));
    assert_eq!(hello(&supervisor).await["protocolVersion"], 1);
    supervisor.shutdown().await;
}

#[tokio::test]
async fn notification_is_forwarded() {
    let temp = tempfile::tempdir().unwrap();
    let (supervisor, mut events) = fixture("normal", &temp.path().join("audit"), normal_config());
    assert_eq!(
        supervisor.request("test.notify", json!({})).await.unwrap(),
        Value::Null
    );
    let event = timeout(TEST_LIMIT, events.recv()).await.unwrap().unwrap();
    let SupervisorEvent::Notification(notification) = event else {
        panic!("expected a sidecar notification");
    };
    assert_eq!(notification.method, "job.progress");
    assert_eq!(
        notification.params,
        json!({"jobId": "demo", "step": 1, "message": "開始"})
    );
    supervisor.shutdown().await;
}

#[tokio::test]
async fn malformed_line_returns_parse_error_and_keeps_reading() {
    let temp = tempfile::tempdir().unwrap();
    let audit = temp.path().join("audit");
    let (supervisor, _) = fixture("normal", &audit, normal_config());
    assert_eq!(
        supervisor.request("test.parse", json!({})).await.unwrap(),
        Value::Null
    );
    wait_for(&audit, "error:-32700", 1).await;
    supervisor.shutdown().await;
}

#[tokio::test]
async fn supervisor_restarts_after_three_ping_failures() {
    let temp = tempfile::tempdir().unwrap();
    let audit = temp.path().join("audit");
    let (supervisor, _) = fixture("ping-silent", &audit, fast_pings());
    wait_for(&audit, "start", 2).await;

    let lines = entries(&audit);
    let first_child = lines.split(|line| line == "start").nth(1).unwrap();
    assert_eq!(
        first_child,
        &["system.hello", "system.ping", "system.ping", "system.ping"]
    );
    supervisor.shutdown().await;
}

#[tokio::test]
async fn supervisor_gives_up_after_three_restarts_in_60s() {
    let temp = tempfile::tempdir().unwrap();
    let audit = temp.path().join("audit");
    let (supervisor, mut events) = fixture("die", &audit, fast_pings());
    fatal_event(&mut events).await;
    assert_eq!(entries(&audit), ["start", "start", "start", "start"]);
    assert_eq!(
        supervisor
            .request("system.ping", json!({}))
            .await
            .unwrap_err()
            .details,
        Some(json!({"fatal": true})),
    );
    supervisor.shutdown().await;
}

#[tokio::test]
async fn inflight_fails_with_sidecar_restarted() {
    let temp = tempfile::tempdir().unwrap();
    let audit = temp.path().join("audit");
    let (supervisor, _) = fixture("ping-silent", &audit, fast_pings());
    let error = timeout(TEST_LIMIT, supervisor.request("test.silent", json!({})))
        .await
        .unwrap()
        .unwrap_err();
    assert_eq!(error.kind, ErrorKind::SidecarRestarted);
    assert!(entries(&audit).iter().any(|entry| entry == "test.silent"));
    supervisor.shutdown().await;
}

#[tokio::test]
async fn protocol_version_mismatch_stops_sidecar() {
    let temp = tempfile::tempdir().unwrap();
    let audit = temp.path().join("audit");
    let (supervisor, mut events) = fixture("incompatible", &audit, normal_config());
    fatal_event(&mut events).await;
    assert_eq!(
        entries(&audit),
        ["start", "system.hello", "system.shutdown"]
    );
    supervisor.shutdown().await;
}

#[tokio::test]
#[ignore = "requires the Python sidecar and AUTO_NOTE_PYTHON"]
async fn hello_roundtrip_real_sidecar() {
    assert!(
        std::env::var_os("AUTO_NOTE_PYTHON").is_some(),
        "set AUTO_NOTE_PYTHON to the Python interpreter with auto-note installed"
    );
    let temp = tempfile::tempdir().unwrap();
    let supervisor = Supervisor::start(
        SidecarCommand::python(temp.path(), None),
        normal_config(),
        |_| {},
    );
    let result = hello(&supervisor).await;
    assert_eq!(result["protocolVersion"], 1);
    assert_eq!(
        supervisor
            .request("system.status", json!({}))
            .await
            .unwrap(),
        result
    );
    let reported = Path::new(result["projectDir"].as_str().unwrap());
    assert_eq!(
        reported.canonicalize().unwrap(),
        temp.path().canonicalize().unwrap()
    );
    supervisor.shutdown().await;
}

#[tokio::test]
async fn malformed_response_with_id_fails_without_request_timeout() {
    let temp = tempfile::tempdir().unwrap();
    let (supervisor, _) = fixture(
        "normal",
        &temp.path().join("audit"),
        Config {
            request_timeout: Duration::from_secs(30),
            ..normal_config()
        },
    );
    for id_last in [false, true] {
        let error = timeout(
            TEST_LIMIT,
            supervisor.request("test.invalidResponse", json!({"idLast": id_last})),
        )
        .await
        .expect("malformed response should resolve the pending request immediately")
        .unwrap_err();
        assert_eq!(error.kind, ErrorKind::Internal);
        assert!(!error.retryable);
    }
    assert_eq!(hello(&supervisor).await["protocolVersion"], 1);
    supervisor.shutdown().await;
}

#[tokio::test]
async fn restart_synthesizes_done_only_for_running_jobs() {
    let temp = tempfile::tempdir().unwrap();
    let (supervisor, mut events) = fixture("normal", &temp.path().join("audit"), normal_config());
    for (job_id, finish) in [
        ("running-a", false),
        ("finished", true),
        ("running-b", false),
    ] {
        let reply = supervisor
            .request("test.job", json!({"jobId": job_id, "finish": finish}))
            .await
            .unwrap();
        assert_eq!(reply["jobId"], job_id);
    }
    let Some(SupervisorEvent::Notification(completed)) =
        timeout(TEST_LIMIT, events.recv()).await.unwrap()
    else {
        panic!("expected completed job");
    };
    assert_eq!(completed.method, "job.done");
    assert_eq!(completed.params["jobId"], "finished");
    assert_eq!(completed.params["state"], "done");
    assert_eq!(
        supervisor
            .request("test.exit", json!({}))
            .await
            .unwrap_err()
            .kind,
        ErrorKind::SidecarRestarted
    );

    let mut failed = std::collections::BTreeSet::new();
    for _ in 0..2 {
        let Some(SupervisorEvent::Notification(notification)) =
            timeout(TEST_LIMIT, events.recv()).await.unwrap()
        else {
            panic!("expected job.done after sidecar exit");
        };
        assert_eq!(notification.method, "job.done");
        let params = notification.params;
        assert_eq!(params["state"], "failed");
        assert_eq!(params["result"], Value::Null);
        assert_eq!(params["error"]["kind"], "sidecar_restarted");
        failed.insert(params["jobId"].as_str().unwrap().to_owned());
    }
    assert_eq!(
        failed,
        ["running-a".to_owned(), "running-b".to_owned()].into()
    );
    supervisor.shutdown().await;
    assert!(events.try_recv().is_err());
}

#[tokio::test]
async fn sidecar_starts_with_platform_python_and_utf8_environment() {
    let temp = tempfile::tempdir().unwrap();
    let (supervisor, _) = fixture("normal", &temp.path().join("audit"), normal_config());
    let result = supervisor
        .request("test.pythonEnvironment", json!({}))
        .await
        .unwrap();
    assert_eq!(
        result,
        json!({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    );
    supervisor.shutdown().await;
}
