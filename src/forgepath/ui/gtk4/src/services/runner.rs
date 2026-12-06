//! Forgepath CLI runner adapter.
//!
//! Phase 1: build `forgepath --json --dry-run` command and parse JSONL events.

use crate::domain::events::ForgepathEvent;
use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use std::process::Stdio;
use tokio::io::{AsyncBufReadExt, BufReader};
use tokio::process::Command;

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

    /// Run and collect events. For UI streaming use, call this from a task and
    /// forward each event over a channel.
    pub async fn run_collect(&self, req: &RunRequest) -> std::io::Result<RunOutcome> {
        let mut cmd = self.build_command(req);
        let mut child = cmd.spawn()?;
        let stdout = child.stdout.take().ok_or_else(|| std::io::Error::other("missing stdout"))?;
        let mut lines = BufReader::new(stdout).lines();
        let mut events = Vec::new();
        let mut parse_errors = Vec::new();
        while let Some(line) = lines.next_line().await? {
            let trimmed = line.trim();
            if trimmed.is_empty() {
                continue;
            }
            match ForgepathEvent::parse_jsonl_line(trimmed) {
                Ok(ev) => events.push(ev),
                Err(err) => parse_errors.push(format!("{err}: {trimmed}")),
            }
        }
        let status = child.wait().await?;
        Ok(RunOutcome { status_code: status.code(), events, parse_errors })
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
}
