//! Forgepath CLI runner adapter.
//!
//! Builds and runs `forgepath ... --json` and parses JSONL events.

use crate::domain::events::ForgepathEvent;
use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use std::process::Stdio;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use tokio::io::{AsyncBufReadExt, BufReader};
use tokio::process::Command;
use tokio::sync::mpsc;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct RunRequest {
    pub prompt: String,
    pub repo: String,
    #[serde(default = "default_true")]
    pub dry_run: bool,
    #[serde(default)]
    pub no_branch: bool,
    #[serde(default)]
    pub confirm: bool,
    #[serde(default)]
    pub config: Option<String>,
    #[serde(default)]
    pub save_diff: Option<String>,
}

fn default_true() -> bool { true }

impl RunRequest {
    pub fn new(prompt: impl Into<String>, repo: impl Into<String>) -> Self {
        Self {
            prompt: prompt.into(),
            repo: repo.into(),
            dry_run: true,
            no_branch: false,
            confirm: false,
            config: None,
            save_diff: None,
        }
    }
}

#[derive(Debug, Clone)]
pub enum RunnerEvent {
    Started { prompt: String, repo: String },
    Line(String),
    Event(ForgepathEvent),
    ParseError(String),
    Stderr(String),
    Finished { status_code: Option<i32> },
    Failed(String),
    Cancelled,
}

#[derive(Clone, Default)]
pub struct CancelToken {
    flag: Arc<AtomicBool>,
}

impl CancelToken {
    pub fn new() -> Self {
        Self { flag: Arc::new(AtomicBool::new(false)) }
    }
    pub fn cancel(&self) {
        self.flag.store(true, Ordering::SeqCst);
    }
    pub fn is_cancelled(&self) -> bool {
        self.flag.load(Ordering::SeqCst)
    }
}

pub struct ForgepathRunner {
    pub program: PathBuf,
}

impl Default for ForgepathRunner {
    fn default() -> Self {
        Self { program: PathBuf::from("forgepath") }
    }
}

impl ForgepathRunner {
    pub fn new(program: impl Into<PathBuf>) -> Self {
        Self { program: program.into() }
    }

    pub fn build_command(&self, req: &RunRequest) -> Command {
        let mut cmd = Command::new(&self.program);
        cmd.arg(&req.prompt)
            .arg("--repo")
            .arg(&req.repo)
            .arg("--json");
        if req.dry_run {
            cmd.arg("--dry-run");
        }
        if req.no_branch {
            cmd.arg("--no-branch");
        }
        if req.confirm {
            cmd.arg("--confirm");
        }
        if let Some(cfg) = &req.config {
            cmd.arg("--config").arg(cfg);
        }
        if let Some(diff) = &req.save_diff {
            cmd.arg("--save-diff").arg(diff);
        }
        cmd.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
        cmd
    }

    pub async fn run_stream(&self, req: &RunRequest, tx: mpsc::UnboundedSender<RunnerEvent>) {
        self.run_stream_cancellable(req, tx, CancelToken::new()).await;
    }

    pub async fn run_stream_cancellable(
        &self,
        req: &RunRequest,
        tx: mpsc::UnboundedSender<RunnerEvent>,
        cancel: CancelToken,
    ) {
        let _ = tx.send(RunnerEvent::Started { prompt: req.prompt.clone(), repo: req.repo.clone() });
        let mut cmd = self.build_command(req);
        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                let _ = tx.send(RunnerEvent::Failed(format!("failed to start forgepath: {e}")));
                return;
            }
        };
        let stdout = child.stdout.take();
        let stderr = child.stderr.take();

        let tx_err = tx.clone();
        let stderr_task = tokio::spawn(async move {
            if let Some(stderr) = stderr {
                let mut lines = BufReader::new(stderr).lines();
                while let Ok(Some(line)) = lines.next_line().await {
                    let _ = tx_err.send(RunnerEvent::Stderr(line));
                }
            }
        });

        if let Some(stdout) = stdout {
            let mut lines = BufReader::new(stdout).lines();
            loop {
                if cancel.is_cancelled() {
                    let _ = child.kill().await;
                    let _ = child.wait().await;
                    let _ = tx.send(RunnerEvent::Cancelled);
                    let _ = stderr_task.await;
                    return;
                }
                let line = match tokio::time::timeout(std::time::Duration::from_millis(200), lines.next_line()).await {
                    Ok(Ok(Some(line))) => line,
                    Ok(Ok(None)) => break,
                    Ok(Err(_)) => break,
                    Err(_) => continue, // timeout, check cancel again
                };
                let trimmed = line.trim().to_string();
                if trimmed.is_empty() { continue; }
                match ForgepathEvent::parse_jsonl_line(&trimmed) {
                    Ok(ev) => { let _ = tx.send(RunnerEvent::Event(ev)); }
                    Err(err) => { let _ = tx.send(RunnerEvent::ParseError(format!("{err}: {trimmed}"))); }
                }
            }
        }

        if cancel.is_cancelled() {
            let _ = child.kill().await;
            let _ = child.wait().await;
            let _ = tx.send(RunnerEvent::Cancelled);
            let _ = stderr_task.await;
            return;
        }

        let _ = stderr_task.await;
        match child.wait().await {
            Ok(status) => { let _ = tx.send(RunnerEvent::Finished { status_code: status.code() }); }
            Err(e) => { let _ = tx.send(RunnerEvent::Failed(format!("failed waiting for forgepath: {e}"))); }
        }
    }

    /// Convenience for tests/non-streaming callers.
    pub async fn run_collect(&self, req: &RunRequest) -> std::io::Result<RunOutcome> {
        let (tx, mut rx) = mpsc::unbounded_channel();
        self.run_stream(req, tx).await;
        let mut events = Vec::new();
        let mut parse_errors = Vec::new();
        let mut status_code = None;
        while let Some(ev) = rx.recv().await {
            match ev {
                RunnerEvent::Event(e) => events.push(e),
                RunnerEvent::ParseError(e) => parse_errors.push(e),
                RunnerEvent::Finished { status_code: code } => status_code = code,
                RunnerEvent::Failed(msg) => return Err(std::io::Error::other(msg)),
                RunnerEvent::Started { .. } | RunnerEvent::Line(_) | RunnerEvent::Stderr(_) | RunnerEvent::Cancelled => {}
            }
        }
        Ok(RunOutcome { status_code, events, parse_errors })
    }
}

#[derive(Debug, Clone)]
pub struct RunOutcome {
    pub status_code: Option<i32>,
    pub events: Vec<ForgepathEvent>,
    pub parse_errors: Vec<String>,
}

impl RunOutcome {
    pub fn success(&self) -> bool {
        self.status_code == Some(0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builds_dry_run_json_command() {
        let runner = ForgepathRunner::default();
        let req = RunRequest::new("fix bug", "/tmp/repo");
        let cmd = runner.build_command(&req);
        let program = cmd.as_std().get_program().to_string_lossy().to_string();
        let args: Vec<String> = cmd.as_std().get_args().map(|a| a.to_string_lossy().to_string()).collect();
        assert_eq!(program, "forgepath");
        assert_eq!(args, vec!["fix bug", "--repo", "/tmp/repo", "--json", "--dry-run"]);
    }

    #[test]
    fn can_disable_dry_run_explicitly() {
        let mut req = RunRequest::new("fix bug", "/tmp/repo");
        req.dry_run = false;
        req.no_branch = true;
        let runner = ForgepathRunner::default();
        let args: Vec<String> = runner.build_command(&req).as_std().get_args().map(|a| a.to_string_lossy().to_string()).collect();
        assert!(args.contains(&"--json".to_string()));
        assert!(!args.contains(&"--dry-run".to_string()));
        assert!(args.contains(&"--no-branch".to_string()));
    }

    #[tokio::test]
    async fn cancel_token_works() {
        let t = CancelToken::new();
        assert!(!t.is_cancelled());
        t.cancel();
        assert!(t.is_cancelled());
    }
}

#[cfg(feature = "gui")]
pub async fn forgepath_json<T: serde::de::DeserializeOwned>(
    command: &str,
    action: &str,
    request: &impl serde::Serialize,
) -> Result<T, String> {
    use gtk4::gio::{Subprocess, SubprocessFlags};
    use std::ffi::OsStr;

    let request = serde_json::to_string(request).map_err(|error| error.to_string())?;
    let runner = ForgepathRunner::default();
    let process = Subprocess::newv(
        &[
            runner.program.as_os_str(),
            OsStr::new(command),
            OsStr::new(action),
        ],
        SubprocessFlags::STDIN_PIPE | SubprocessFlags::STDOUT_PIPE | SubprocessFlags::STDERR_PIPE,
    )
    .map_err(|error| format!("Could not start Forgepath: {error}"))?;
    let (stdout, stderr) = process
        .communicate_utf8_future(Some(request))
        .await
        .map_err(|error| error.to_string())?;
    if !process.is_successful() {
        let detail = stderr.as_deref().unwrap_or("").trim();
        return Err(format!("Forgepath {command} {action} failed: {detail}"));
    }
    serde_json::from_str(stdout.as_deref().unwrap_or(""))
        .map_err(|error| format!("Invalid Forgepath response: {error}"))
}
