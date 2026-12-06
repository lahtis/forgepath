//! Forgepath CLI runner adapter.
//!
//! Runs `forgepath ... --json` and streams JSONL events to the UI.

use std::process::Stdio;
use tokio::process::Command;

pub struct ForgepathRunner {
    pub repo: String,
}

impl ForgepathRunner {
    pub fn new(repo: String) -> Self {
        Self { repo }
    }

    pub fn command(&self, prompt: &str) -> Command {
        let mut cmd = Command::new("forgepath");
        cmd.arg(prompt)
            .arg("--repo")
            .arg(&self.repo)
            .arg("--json")
            .arg("--dry-run")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        cmd
    }
}
