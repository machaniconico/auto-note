use std::path::PathBuf;
use std::sync::atomic::{AtomicU8, Ordering};

use serde_json::Value;
use tauri::{Emitter, Manager, RunEvent, State};

use crate::{
    error::{ErrorKind, RpcErrorData},
    log,
    open_path::resolve_project_path,
    sidecar::SidecarCommand,
    supervisor::{Config, Supervisor, SupervisorEvent, project_dir},
};

const RUNNING: u8 = 0;
const SHUTTING_DOWN: u8 = 1;
const EXIT_READY: u8 = 2;
const SIDECAR_ONLY_METHODS: &[&str] = &["system.hello", "system.shutdown"];

#[tauri::command]
async fn rpc(
    method: String,
    params: Value,
    supervisor: State<'_, Supervisor>,
) -> Result<Value, RpcErrorData> {
    frontend_request(&method, params, &supervisor).await
}

/// サイドカーに渡したのと同じプロジェクトフォルダ。
struct ProjectDir(PathBuf);

/// プロジェクトフォルダ基準の相対パスを検査してから OS の既定アプリで開く(opener の path 権限の代わり)。
#[tauri::command]
fn open_project_path(rel: String, project: State<'_, ProjectDir>) -> Result<(), RpcErrorData> {
    let target = resolve_project_path(&project.0, &rel)?;
    tauri_plugin_opener::open_path(&target, None::<&str>)
        .map_err(|_| RpcErrorData::new(ErrorKind::Io, "ファイルを開けませんでした", true))
}

async fn frontend_request(
    method: &str,
    params: Value,
    supervisor: &Supervisor,
) -> Result<Value, RpcErrorData> {
    if SIDECAR_ONLY_METHODS.contains(&method) {
        return Err(RpcErrorData::new(
            ErrorKind::Validation,
            "サイドカーの起動・終了用メソッドはフロントエンドから呼び出せません",
            false,
        ));
    }
    supervisor.request(method, params).await
}

pub fn run() {
    let exit = AtomicU8::new(RUNNING);
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.show();
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .setup(|app| {
            let logs = app.path().app_data_dir()?.join("logs");
            app.manage(log::init(&logs)?);
            let project = project_dir()?;
            let command = SidecarCommand::python(&project, Some(&logs.join("sidecar")));
            app.manage(ProjectDir(project));
            let handle = app.handle().clone();
            let supervisor = tauri::async_runtime::block_on(async {
                Supervisor::start(command, Config::default(), move |event| {
                    let result = match event {
                        SupervisorEvent::Notification(payload) => {
                            handle.emit("rpc://notify", payload)
                        }
                        SupervisorEvent::Fatal(error) => handle.emit("sidecar://fatal", error),
                    };
                    if let Err(error) = result {
                        tracing::error!(%error, "could not emit sidecar event");
                    }
                })
            });
            app.manage(supervisor);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![rpc, open_project_path])
        .build(tauri::generate_context!())
        .expect("could not initialize auto-note");

    let exit = std::sync::Arc::new(exit);
    app.run(move |app, event| {
        if let RunEvent::ExitRequested { api, code, .. } = event
            && exit.load(Ordering::Acquire) != EXIT_READY
        {
            api.prevent_exit();
            if exit
                .compare_exchange(RUNNING, SHUTTING_DOWN, Ordering::AcqRel, Ordering::Acquire)
                .is_ok()
            {
                let app = app.clone();
                let exit = exit.clone();
                tauri::async_runtime::spawn(async move {
                    app.state::<Supervisor>().shutdown().await;
                    exit.store(EXIT_READY, Ordering::Release);
                    app.exit(code.unwrap_or(0));
                });
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[tokio::test]
    async fn frontend_rejects_sidecar_lifecycle_methods() {
        let supervisor = Supervisor::start(
            SidecarCommand::new("", std::iter::empty::<&str>()),
            Config::default(),
            |_| {},
        );
        for method in ["system.shutdown", "system.hello"] {
            let error = frontend_request(method, json!({}), &supervisor)
                .await
                .unwrap_err();
            assert_eq!(error.kind, ErrorKind::Validation, "{method}");
        }
    }
}
