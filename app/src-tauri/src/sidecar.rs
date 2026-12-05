use std::{
    ffi::OsStr,
    io,
    path::{Path, PathBuf},
    process::{ExitStatus, Stdio},
    time::Duration,
};

use serde_json::json;
use tokio::{
    io::{AsyncBufReadExt, AsyncRead, BufReader},
    process::{Child, Command},
    task::JoinHandle,
    time::timeout,
};

use crate::{
    error::RpcErrorData,
    jobobject::JobObject,
    rpc::{Notification, Rpc},
};

#[cfg(windows)]
pub const DEFAULT_PYTHON: &str = "python";
#[cfg(not(windows))]
pub const DEFAULT_PYTHON: &str = "python3";

pub struct SidecarCommand {
    program: PathBuf,
    args: Vec<std::ffi::OsString>,
}

impl SidecarCommand {
    pub fn new(
        program: impl Into<PathBuf>,
        args: impl IntoIterator<Item = impl AsRef<OsStr>>,
    ) -> Self {
        Self {
            program: program.into(),
            args: args
                .into_iter()
                .map(|arg| arg.as_ref().to_owned())
                .collect(),
        }
    }

    pub fn python(project_dir: &Path, log_dir: Option<&Path>) -> Self {
        let python = std::env::var_os("AUTO_NOTE_PYTHON").unwrap_or_else(|| DEFAULT_PYTHON.into());
        let mut command = Self::new(python, ["-m", "auto_note.api.server", "--project-dir"]);
        command.args.push(project_dir.as_os_str().to_owned());
        if let Some(dir) = log_dir {
            command.args.push("--log-dir".into());
            command.args.push(dir.as_os_str().to_owned());
        }
        command
    }
}

pub(crate) struct Sidecar {
    pub(crate) rpc: Rpc,
    child: Child,
    reader: JoinHandle<()>,
    tasks: [JoinHandle<()>; 2],
    job: Option<JobObject>,
}

impl Sidecar {
    pub(crate) fn spawn(
        command: &SidecarCommand,
        notify: impl Fn(Notification) + Send + 'static,
    ) -> io::Result<Self> {
        let mut process = Command::new(&command.program);
        process
            .args(&command.args)
            .env("PYTHONUTF8", "1")
            .env("PYTHONIOENCODING", "utf-8")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .kill_on_drop(true);
        #[cfg(windows)]
        process.creation_flags(windows_sys::Win32::System::Threading::CREATE_NO_WINDOW);

        let mut child = process.spawn()?;
        let job = JobObject::attach(&child)?;
        let stdin = child.stdin.take().expect("piped stdin");
        let stdout = child.stdout.take().expect("piped stdout");
        let stderr = child.stderr.take().expect("piped stderr");
        let (rpc, outgoing) = Rpc::new();
        let reader = rpc.clone();
        let writer = rpc.clone();

        Ok(Self {
            rpc,
            child,
            reader: tokio::spawn(async move { reader.read(BufReader::new(stdout), notify).await }),
            tasks: [
                tokio::spawn(async move { writer.write(stdin, outgoing).await }),
                tokio::spawn(log_stderr(stderr)),
            ],
            job: Some(job),
        })
    }

    pub(crate) async fn wait(&mut self) -> io::Result<ExitStatus> {
        self.child.wait().await
    }

    pub(crate) async fn restart(&mut self, drain_grace: Duration) {
        self.rpc.close(RpcErrorData::restarted());
        if let Err(error) = self.child.kill().await {
            tracing::warn!(%error, "could not kill failed sidecar");
        }
        // Closing the Job Object releases any pipes still held by Windows descendants.
        let _ = self.job.take();
        if timeout(drain_grace, &mut self.reader).await.is_err() {
            self.reader.abort();
            let _ = (&mut self.reader).await;
        }
    }

    pub(crate) async fn shutdown(&mut self, grace: Duration) {
        let request = async {
            let _ = self.rpc.request("system.shutdown", json!({}), grace).await;
            std::future::pending::<()>().await;
        };
        let exited = timeout(grace, async {
            tokio::select! {
                () = request => unreachable!(),
                result = self.child.wait() => result,
            }
        })
        .await;

        match exited {
            Ok(Ok(status)) => tracing::debug!(%status, "sidecar exited"),
            Ok(Err(error)) => tracing::warn!(%error, "could not wait for sidecar shutdown"),
            Err(_) => {
                tracing::warn!("sidecar exceeded the shutdown grace period");
                if let Err(error) = self.child.kill().await {
                    tracing::warn!(%error, "could not kill sidecar after shutdown grace period");
                }
            }
        }
        self.rpc.close(RpcErrorData::closed());
    }
}

impl Drop for Sidecar {
    fn drop(&mut self) {
        self.reader.abort();
        for task in &self.tasks {
            task.abort();
        }
    }
}

async fn log_stderr(stderr: impl AsyncRead + Unpin) {
    let mut lines = BufReader::new(stderr);
    let mut line = Vec::new();
    loop {
        line.clear();
        match lines.read_until(b'\n', &mut line).await {
            Ok(0) => return,
            Ok(_) => {
                tracing::info!(target: "sidecar", "{}", String::from_utf8_lossy(&line).trim_end())
            }
            Err(error) => {
                tracing::warn!(%error, "sidecar stderr read failed");
                return;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use tokio::time::Instant;

    use super::*;

    fn assert_plain_project_arg(project: &Path) {
        let command = SidecarCommand::python(project, None);
        let [_, _, flag, arg] = command.args.as_slice() else {
            panic!("expected the Python module and project directory arguments");
        };
        assert_eq!(flag, "--project-dir");
        assert_eq!(arg, project.as_os_str());
        assert!(!arg.to_string_lossy().starts_with(r"\\?\"));
    }

    #[cfg(not(windows))]
    #[test]
    fn review4_sidecar_preserves_the_absolute_project_arg() {
        let parent = tempfile::tempdir().unwrap();
        std::fs::create_dir(parent.path().join("existing")).unwrap();
        let project = std::path::absolute(parent.path().join("existing/..")).unwrap();
        assert_plain_project_arg(&project);
    }

    #[cfg(windows)]
    #[test]
    fn review4_sidecar_preserves_plain_windows_network_paths() {
        for project in [r"Z:\auto-note", r"\\server\share\auto-note"] {
            assert_plain_project_arg(Path::new(project));
        }
    }

    #[tokio::test]
    async fn shutdown_kills_after_grace_period() {
        let temp = tempfile::tempdir().unwrap();
        let audit = temp.path().join("audit");
        let command = SidecarCommand::new(
            DEFAULT_PYTHON,
            [
                OsStr::new(concat!(
                    env!("CARGO_MANIFEST_DIR"),
                    "/tests/fixtures/fake_sidecar.py"
                )),
                OsStr::new("hang-on-shutdown"),
                audit.as_os_str(),
            ],
        );
        let mut sidecar = Sidecar::spawn(&command, |_| {}).unwrap();
        sidecar
            .rpc
            .request("system.hello", json!({}), Duration::from_secs(2))
            .await
            .unwrap();

        let grace = Duration::from_millis(150);
        let started = Instant::now();
        timeout(Duration::from_secs(2), sidecar.shutdown(grace))
            .await
            .unwrap();

        assert!(started.elapsed() >= grace);
        assert!(!sidecar.wait().await.unwrap().success());
        assert!(
            std::fs::read_to_string(audit)
                .unwrap()
                .contains("system.shutdown")
        );
    }
}
