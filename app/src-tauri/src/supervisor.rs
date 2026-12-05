use std::{path::PathBuf, sync::Arc, time::Duration};

use serde_json::{Value, json};
use tokio::{
    sync::watch,
    time::{Instant, MissedTickBehavior, interval_at, timeout},
};

use crate::{
    error::{ErrorKind, RpcErrorData},
    rpc::{Notification, Rpc},
    sidecar::{Sidecar, SidecarCommand},
};

const PROTOCOL_VERSION: u64 = 1;
const PING_FAILURES: usize = 3;
const RESTART_LIMIT: usize = 3;

pub fn project_dir() -> std::io::Result<PathBuf> {
    match std::env::var_os("AUTO_NOTE_PROJECT_DIR") {
        Some(dir) => std::path::absolute(dir),
        None => std::env::current_dir(),
    }
}

#[derive(Clone, Copy)]
pub struct Config {
    pub ping_interval: Duration,
    pub ping_timeout: Duration,
    pub restart_window: Duration,
    pub request_timeout: Duration,
    pub shutdown_grace: Duration,
}

impl Default for Config {
    fn default() -> Self {
        Self {
            ping_interval: Duration::from_secs(5),
            ping_timeout: Duration::from_secs(3),
            restart_window: Duration::from_secs(60),
            request_timeout: Duration::from_secs(30),
            shutdown_grace: Duration::from_secs(3),
        }
    }
}

#[derive(Debug)]
pub enum SupervisorEvent {
    Notification(Notification),
    Fatal(RpcErrorData),
}

#[derive(Clone)]
enum State {
    Starting,
    Ready(Rpc),
    Restarting,
    Fatal(RpcErrorData),
    Stopping,
    Stopped,
}

pub struct Supervisor {
    state: watch::Receiver<State>,
    stop: watch::Sender<bool>,
    request_timeout: Duration,
}

impl Supervisor {
    pub fn start(
        command: SidecarCommand,
        config: Config,
        emit: impl Fn(SupervisorEvent) + Send + Sync + 'static,
    ) -> Self {
        let (state_tx, state) = watch::channel(State::Starting);
        let (stop, stop_rx) = watch::channel(false);
        tokio::spawn(supervise(command, config, state_tx, stop_rx, emit));

        Self {
            state,
            stop,
            request_timeout: config.request_timeout,
        }
    }

    pub async fn request(&self, method: &str, params: Value) -> Result<Value, RpcErrorData> {
        let mut updates = self.state.clone();
        let state = timeout(
            self.request_timeout,
            updates.wait_for(|state| !matches!(state, State::Starting | State::Restarting)),
        )
        .await
        .map_err(|_| RpcErrorData::no_response())?
        .map_err(|_| RpcErrorData::closed())?
        .clone();

        match state {
            State::Ready(rpc) => rpc.request(method, params, self.request_timeout).await,
            State::Fatal(error) => Err(error),
            State::Stopping | State::Stopped => Err(RpcErrorData::closed()),
            State::Starting | State::Restarting => unreachable!(),
        }
    }

    pub async fn shutdown(&self) {
        self.stop.send_replace(true);
        let mut state = self.state.clone();
        let _ = state
            .wait_for(|state| matches!(state, State::Stopped | State::Fatal(_)))
            .await;
    }
}

async fn supervise(
    command: SidecarCommand,
    config: Config,
    state: watch::Sender<State>,
    mut stop: watch::Receiver<bool>,
    emit: impl Fn(SupervisorEvent) + Send + Sync + 'static,
) {
    let emit = Arc::new(emit);
    let mut restarts = Vec::with_capacity(RESTART_LIMIT);
    while !*stop.borrow() {
        let notify = Arc::clone(&emit);
        let mut sidecar = match Sidecar::spawn(&command, move |message| {
            notify(SupervisorEvent::Notification(message));
        }) {
            Ok(sidecar) => sidecar,
            Err(error) => {
                tracing::error!(%error, "sidecar spawn failed");
                if !allow_restart(&state, &mut restarts, config) {
                    fatal(&state, &*emit, "サイドカーを起動できませんでした");
                    return;
                }
                continue;
            }
        };

        let rpc = sidecar.rpc.clone();
        let hello = tokio::select! {
            biased;
            _ = stop.changed() => {
                state.send_replace(State::Stopping);
                sidecar.shutdown(config.shutdown_grace).await;
                break;
            }
            result = rpc.request(
                "system.hello",
                json!({ "clientProtocol": PROTOCOL_VERSION, "clientVersion": env!("CARGO_PKG_VERSION") }),
                config.request_timeout,
            ) => result,
        };

        match hello {
            Ok(hello) if hello["protocolVersion"].as_u64() == Some(PROTOCOL_VERSION) => {
                state.send_replace(State::Ready(rpc.clone()));
                tokio::select! {
                    biased;
                    _ = stop.changed() => {
                        state.send_replace(State::Stopping);
                        sidecar.shutdown(config.shutdown_grace).await;
                        break;
                    }
                    status = sidecar.wait() => tracing::warn!(?status, "sidecar exited unexpectedly"),
                    () = monitor(&rpc, config) => tracing::warn!("three consecutive sidecar pings failed"),
                }
            }
            Ok(hello) => {
                tracing::error!(version = %hello["protocolVersion"], "incompatible sidecar protocol");
                state.send_replace(State::Stopping);
                sidecar.shutdown(config.shutdown_grace).await;
                fatal(
                    &state,
                    &*emit,
                    "サイドカーのプロトコルバージョンが一致しません",
                );
                return;
            }
            Err(error) => {
                tracing::warn!(kind = ?error.kind, trace_id = %error.trace_id, "sidecar hello failed");
            }
        }

        state.send_replace(State::Restarting);
        sidecar.restart(config.shutdown_grace).await;
        for job_id in rpc.take_running_jobs() {
            emit(SupervisorEvent::Notification(Notification {
                method: "job.done".into(),
                params: json!({
                    "jobId": job_id,
                    "state": "failed",
                    "result": null,
                    "error": RpcErrorData::restarted(),
                }),
            }));
        }
        drop(sidecar);
        if !allow_restart(&state, &mut restarts, config) {
            fatal(&state, &*emit, "サイドカーの再起動回数が上限に達しました");
            return;
        }
    }
    state.send_replace(State::Stopped);
}

fn allow_restart(
    state: &watch::Sender<State>,
    restarts: &mut Vec<Instant>,
    config: Config,
) -> bool {
    let now = Instant::now();
    restarts.retain(|started| now.duration_since(*started) < config.restart_window);
    if restarts.len() >= RESTART_LIMIT {
        return false;
    }
    state.send_replace(State::Restarting);
    restarts.push(now);
    tracing::info!(restarts_in_window = restarts.len(), "restarting sidecar");
    true
}

fn fatal(state: &watch::Sender<State>, emit: &impl Fn(SupervisorEvent), message: &str) {
    let mut error = RpcErrorData::new(ErrorKind::Internal, message, false);
    error.details = Some(json!({ "fatal": true }));
    state.send_replace(State::Fatal(error.clone()));
    emit(SupervisorEvent::Fatal(error));
}

async fn monitor(rpc: &Rpc, config: Config) {
    let mut timer = interval_at(Instant::now() + config.ping_interval, config.ping_interval);
    timer.set_missed_tick_behavior(MissedTickBehavior::Skip);
    let mut failures = 0;
    loop {
        timer.tick().await;
        match rpc
            .request("system.ping", json!({}), config.ping_timeout)
            .await
        {
            Ok(pong) if pong["ok"] == true => failures = 0,
            _ => failures += 1,
        }
        if failures == PING_FAILURES {
            return;
        }
    }
}

#[cfg(test)]
mod tests {
    use std::{
        future::Future,
        task::{Context, Waker},
    };

    use super::*;

    #[tokio::test]
    async fn request_during_restart_waits_for_ready_sidecar() {
        let (state, updates) = watch::channel(State::Restarting);
        let supervisor = Supervisor {
            state: updates,
            stop: watch::channel(false).0,
            request_timeout: Duration::from_secs(2),
        };
        let request = supervisor.request("system.ping", json!({}));
        tokio::pin!(request);
        assert!(
            request
                .as_mut()
                .poll(&mut Context::from_waker(Waker::noop()))
                .is_pending()
        );

        let (rpc, mut outgoing) = Rpc::new();
        state.send_replace(State::Ready(rpc.clone()));
        let (result, ()) = tokio::join!(request, async {
            let frame = timeout(Duration::from_secs(2), outgoing.recv())
                .await
                .unwrap()
                .unwrap();
            let message: Value = serde_json::from_slice(&frame).unwrap();
            assert_eq!(message["method"], "system.ping");
            let response = format!(
                "{}\n",
                json!({
                    "jsonrpc": "2.0", "id": message["id"], "result": {"ok": true}
                })
            );
            rpc.read(response.as_bytes(), |_| {}).await;
        });
        assert_eq!(result.unwrap(), json!({"ok": true}));
    }

    #[tokio::test]
    async fn request_readiness_wait_has_a_deadline() {
        let (_state, updates) = watch::channel(State::Starting);
        let supervisor = Supervisor {
            state: updates,
            stop: watch::channel(false).0,
            request_timeout: Duration::ZERO,
        };
        let error = timeout(
            Duration::from_secs(2),
            supervisor.request("system.ping", json!({})),
        )
        .await
        .expect("readiness wait should reach its own deadline")
        .unwrap_err();
        assert_eq!(error.kind, ErrorKind::Internal);
        assert!(error.retryable);
    }
}
