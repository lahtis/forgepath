//! Forgepath CLI runner adapter.
//!
//! Builds and runs `forgepath ... --json` and parses JSONL events.

use crate::domain::events::ForgepathEvent;
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::{Arc, atomic::{AtomicBool, Ordering}};
use tokio::io::{AsyncBufReadExt, BufReader};
use tokio::process::Command;
use tokio::sync::{mpsc, watch};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct RunRequest {
    pub prompt: String,
    pub repo: String,
    #[serde(default = "default_true")]
    pub dry_run: bool,
    #[serde(default)]
    pub tester_model: bool,
    #[serde(default)]
    pub orchestrate: bool,
    #[serde(default)]
    pub verify_pytest: bool,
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
            tester_model: false,
            orchestrate: false,
            verify_pytest: false,
            no_branch: false,
            confirm: false,
            config: None,
            save_diff: None,
        }
    }
}

#[derive(Debug, Clone)]
pub enum RunnerEvent {
    TaskCompleted,
    Paused,
    Started { prompt: String, repo: String },
    Line(String),
    Event(ForgepathEvent),
    ParseError(String),
    Stderr(String),
    Finished { status_code: Option<i32> },
    Failed(String),
    Cancelled,
}

#[derive(Clone)]
pub struct CancelToken {
    signal: watch::Sender<bool>,
}

impl CancelToken {
    pub fn new() -> Self {
        Self { signal: watch::channel(false).0 }
    }

    pub fn cancel(&self) {
        self.signal.send_replace(true);
    }

    pub fn is_cancelled(&self) -> bool {
        *self.signal.borrow()
    }

    async fn cancelled(&self) {
        let mut signal = self.signal.subscribe();
        let _ = signal.wait_for(|requested| *requested).await;
    }
}

#[derive(Clone, Default)]
pub struct PauseToken(Arc<AtomicBool>);

impl PauseToken {
    pub fn request(&self) {
        self.0.store(true, Ordering::SeqCst);
    }

    fn is_requested(&self) -> bool {
        self.0.load(Ordering::SeqCst)
    }
}

pub struct PlanHistory {
    file: std::fs::File,
}

impl PlanHistory {
    pub fn latest_plan(repo: &str) -> std::io::Result<Option<String>> {
        Self::latest_plan_in(&Self::directory()?, Path::new(repo))
    }

    fn directory() -> std::io::Result<PathBuf> {
        dirs::cache_dir()
            .map(|path| path.join("forgepath/ui/gtk4/plan-runs"))
            .ok_or_else(|| std::io::Error::other("No cache directory"))
    }

    fn latest_plan_in(directory: &Path, repo: &Path) -> std::io::Result<Option<String>> {
        use std::io::{BufRead, BufReader, Read};

        let entries = match std::fs::read_dir(directory) {
            Ok(entries) => entries,
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(None),
            Err(error) => return Err(error),
        };
        let mut files = Vec::new();
        for entry in entries {
            let entry = entry?;
            let path = entry.path();
            if path.extension().is_some_and(|ext| ext == "jsonl") && entry.file_type()?.is_file() {
                let metadata = entry.metadata()?;
                files.push((metadata.created().or_else(|_| metadata.modified()).ok(), path));
            }
        }
        files.sort_unstable_by(|a, b| b.cmp(a));

        for (_, path) in files {
            let Ok(file) = std::fs::File::open(path) else { continue };
            let mut line = String::new();
            if BufReader::new(file).take(64 * 1024).read_line(&mut line).is_err() {
                continue;
            }
            let Ok(header) = serde_json::from_str::<serde_json::Value>(&line) else { continue };
            let data = &header["data"];
            if header["event"] == "run_started" && data["project"].as_str().map(Path::new) == Some(repo) {
                if let Some(plan) = data["plan"].as_str().filter(|plan| plan.ends_with(".md")) {
                    return Ok(Some(plan.to_owned()));
                }
            }
        }
        Ok(None)
    }

    pub fn create(repo: &str, plan: &str) -> std::io::Result<Self> {
        let directory = Self::directory()?;
        std::fs::create_dir_all(&directory)?;
        let temporary = tempfile::Builder::new().prefix("run-").suffix(".jsonl").tempfile_in(directory)?;
        let run_id = temporary.path().file_stem().unwrap().to_string_lossy().into_owned();
        let (file, _) = temporary.keep().map_err(|error| error.error)?;
        let mut history = Self { file };
        history.record(None, "run_started", serde_json::json!({
            "version": 1, "run_id": run_id, "project": repo, "plan": plan,
        }))?;
        Ok(history)
    }

    fn record(&mut self, task: Option<usize>, event: &str, data: serde_json::Value) -> std::io::Result<()> {
        use std::io::Write;
        let mut line = serde_json::to_vec(&serde_json::json!({
            "task": task, "event": event, "data": data,
        }))?;
        line.push(b'\n');
        self.file.write_all(&line)?;
        self.file.sync_data()
    }
}

pub struct ForgepathRunner {
    pub program: PathBuf,
}

impl Default for ForgepathRunner {
    fn default() -> Self {
        use super::settings;

        let configured = settings::default_settings_file()
            .and_then(|path| settings::load_settings(&path).forgepath_bin)
            .filter(|value| !value.trim().is_empty())
            .map(PathBuf::from);
        let installed = std::env::var_os("PATH").and_then(|path| {
            std::env::split_paths(&path).map(|dir| dir.join("forgepath"))
                .find(|candidate| candidate.is_file())
        });
        let checkout = std::env::current_exe().ok().and_then(|exe| {
            exe.ancestors().skip(1)
                .filter(|dir| dir.join("src/forgepath/ui/gtk4/Cargo.toml").is_file())
                .map(|dir| dir.join(".venv/bin/forgepath"))
                .find(|candidate| candidate.is_file())
        });
        Self { program: configured.or(installed).or(checkout)
            .unwrap_or_else(|| PathBuf::from("forgepath")) }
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
        if req.tester_model {
            cmd.arg("--tester-model");
        } else if req.orchestrate {
            cmd.arg("--orchestrate");
        }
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
        if cancel.is_cancelled() {
            let _ = tx.send(RunnerEvent::Cancelled);
            return;
        }
        let mut cmd = self.build_command(req);
        cmd.env("FORGEPATH_TRACE_MODEL_START", "1");
        cmd.kill_on_drop(true);
        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                let _ = tx.send(RunnerEvent::Failed(format!(
                    "Could not start {}: {e}. Install the Forgepath CLI or set forgepath_bin in GTK4 settings.toml.",
                    self.program.display()
                )));
                return;
            }
        };
        let stdout = child.stdout.take();
        let stderr = child.stderr.take();

        let read_stdout = async {
            if let Some(stdout) = stdout {
                let mut lines = BufReader::new(stdout).lines();
                while let Some(line) = lines.next_line().await? {
                    let trimmed = line.trim();
                    if trimmed.is_empty() {
                        continue;
                    }
                    let event = match ForgepathEvent::parse_jsonl_line(trimmed) {
                        Ok(event) => RunnerEvent::Event(event),
                        Err(err) => RunnerEvent::ParseError(format!("{err}: {trimmed}")),
                    };
                    let _ = tx.send(event);
                }
            }
            Ok(())
        };

        let read_stderr = async {
            if let Some(stderr) = stderr {
                let mut lines = BufReader::new(stderr).lines();
                while let Some(line) = lines.next_line().await? {
                    let _ = tx.send(RunnerEvent::Stderr(line));
                }
            }
            Ok(())
        };

        let outcome = tokio::select! {
            result = async { tokio::try_join!(child.wait(), read_stdout, read_stderr) } => {
                match result {
                    Ok((status, (), ())) => RunnerEvent::Finished { status_code: status.code() },
                    Err(err) => {
                        let _ = child.kill().await;
                        RunnerEvent::Failed(format!("forgepath process or output error: {err}"))
                    }
                }
            }
            _ = cancel.cancelled() => {
                match child.kill().await {
                    Ok(()) => RunnerEvent::Cancelled,
                    Err(err) => RunnerEvent::Failed(format!("failed to stop forgepath: {err}")),
                }
            }
        };
        let _ = tx.send(outcome);
    }

    pub fn is_test_task(task: &str) -> bool {
        task.split(|c: char| !c.is_alphanumeric()).any(|word| {
            let word = word.to_lowercase();
            matches!(word.as_str(), "pytest" | "test" | "tests" | "testing" | "tested")
                || word.starts_with("testa")
                || word.starts_with("testi")
        })
    }

    async fn verify_pytest(
        request: &RunRequest,
        tx: &mpsc::UnboundedSender<RunnerEvent>,
        cancel: &CancelToken,
        mut record: impl FnMut(&str, serde_json::Value) -> std::io::Result<()>,
    ) -> Result<(), RunnerEvent> {
        if cancel.is_cancelled() {
            return Err(RunnerEvent::Cancelled);
        }
        let repo = std::path::Path::new(&request.repo);
        let venv_python = repo.join(".venv/bin/python");
        let python = if venv_python.is_file() {
            venv_python
        } else {
            PathBuf::from("python3")
        };
        let _ = tx.send(RunnerEvent::Line("Running python -m pytest -q".into()));
        let record_error = |error| RunnerEvent::Failed(format!("Could not save plan run history: {error}"));
        record("test_started", serde_json::json!({"argv": [python.to_string_lossy(), "-m", "pytest", "-q"]}))
            .map_err(record_error)?;
        let mut command = Command::new(python);
        command.args(["-m", "pytest", "-q"])
            .current_dir(repo)
            .stdin(Stdio::null())
            .kill_on_drop(true);
        let output = tokio::select! {
            _ = cancel.cancelled() => return Err(RunnerEvent::Cancelled),
            result = command.output() => match result {
                Ok(output) => output,
                Err(error) => {
                    record("test_result", serde_json::json!({"status": "launch_failed", "error": error.to_string()}))
                        .map_err(record_error)?;
                    return Err(RunnerEvent::Failed(format!("Could not run pytest: {error}")));
                }
            },
        };
        for stream in [&output.stdout, &output.stderr] {
            for line in String::from_utf8_lossy(stream).lines() {
                let _ = tx.send(RunnerEvent::Line(line.to_owned()));
            }
        }
        let status = match output.status.code() {
            Some(0) => "passed",
            Some(5) => "no_tests",
            _ => "failed",
        };
        record("test_result", serde_json::json!({
            "status": status, "exit_code": output.status.code(),
            "stdout": super::state_store::redact_basic(&String::from_utf8_lossy(&output.stdout)),
            "stderr": super::state_store::redact_basic(&String::from_utf8_lossy(&output.stderr)),
        })).map_err(record_error)?;
        if output.status.success() {
            return Ok(());
        }
        let error = if output.status.code() == Some(5) {
            "Pytest collected no tests. The task is still open.".to_owned()
        } else {
            format!("Pytest failed ({}). The task is still open.", output.status)
        };
        Err(RunnerEvent::Failed(error))
    }

    pub async fn run_sequence(
        &self,
        requests: Vec<RunRequest>,
        mut history: Option<PlanHistory>,
        mut mark_done: impl FnMut(usize) -> std::io::Result<()>,
        tx: mpsc::UnboundedSender<RunnerEvent>,
        cancel: CancelToken,
        pause: Option<PauseToken>,
    ) {
        let total = requests.len();
        for (index, request) in requests.into_iter().enumerate() {
            if cancel.is_cancelled() {
                let _ = tx.send(RunnerEvent::Cancelled);
                break;
            }
            if pause.as_ref().is_some_and(PauseToken::is_requested) {
                let event = match history.as_mut().map_or(Ok(()), |history| {
                    history.record(None, "run_paused", serde_json::json!({"remaining": total - index}))
                }) {
                    Ok(()) => RunnerEvent::Paused,
                    Err(error) => RunnerEvent::Failed(format!("Could not save plan run history: {error}")),
                };
                let _ = tx.send(event);
                break;
            }
            let mut record = |kind: &str, data| {
                history.as_mut().map_or(Ok(()), |history| history.record(Some(index + 1), kind, data))
            };
            if let Err(error) = record("task_started", serde_json::json!({
                "text": super::state_store::redact_basic(request.prompt.strip_prefix("Implement this project task: ").unwrap_or(&request.prompt)),
            })) {
                let _ = tx.send(RunnerEvent::Failed(format!("Could not save plan run history: {error}")));
                break;
            }
            let (step_tx, mut step_rx) = mpsc::unbounded_channel();
            let forward = async {
                while let Some(event) = step_rx.recv().await {
                    let entry = match &event {
                        RunnerEvent::Event(event) if event.kind == "patch" => Some(("diff", serde_json::json!({
                            "status": if request.dry_run { "proposed" } else { "applied" },
                            "text": event.data.as_str().map(super::state_store::redact_basic),
                        }))),
                        RunnerEvent::Event(event) if event.kind == "error" => Some(("cli_error", serde_json::json!(super::state_store::redact_basic(&event.message)))),
                        RunnerEvent::Stderr(line) => serde_json::from_str::<serde_json::Value>(line).ok()
                            .and_then(|value| {
                                if value["event"] == "routing_stopped" {
                                    return Some(("routing_stopped", serde_json::Value::Null));
                                }
                                if value["event"] == "trace_summary" {
                                    return value["request_id"].as_str().map(|id| ("trace", serde_json::json!({"request_id": id})));
                                }
                                let status = match value["event"].as_str() {
                                    Some("provider_cooldown_skip") => "cooldown",
                                    Some("provider_rate_limit_skip") => "rate_limit",
                                    Some("provider_missing_api_key_skip") => "missing_key",
                                    Some("provider_excluded_skip") => "excluded",
                                    Some("provider_context_skip") => "context_skip",
                                    Some("provider_api_budget_skip") => "api_budget_skip",
                                    Some("model_call_started") => "started",
                                    _ => value["outcome"].as_str()?,
                                };
                                if value["model"].is_string() && value["provider"].is_string() {
                                    return Some(("model", serde_json::json!({
                                        "role": value["role"], "provider": value["provider"], "model": value["model"],
                                        "status": status, "error": value["error_code"],
                                        "provider_code": value["meta"]["provider_code"], "http_status": value["http_status"],
                                        "budget_service": value["service"], "budget_route": value["route"],
                                        "quota_reason": value["reason"], "wait_seconds": value["wait_seconds"],
                                        "cooldown_until": value["cooldown_until"],
                                        "cooldown_db": value["cooldown_db"], "cooldown_scope": value["cooldown_scope"],
                                        "quota_accounting": value["meta"]["quota_accounting"],
                                        "context_window": value["meta"]["context_window"],
                                        "response_reserve": value["meta"]["response_reserve"],
                                        "input_limit": value["meta"]["input_limit"],
                                        "context_window_source": value["meta"]["context_window_source"]["source"],
                                        "response_reserve_source": value["meta"]["response_reserve_source"],
                                        "estimated_input_tokens": value["meta"]["estimated_input_tokens"],
                                        "trimmed_context": value["meta"]["trimmed_context"],
                                        "node_tags": value["meta"]["node_tags"],
                                        "node_rpm_limit": value["meta"]["node_rpm_limit"],
                                        "node_rpm_remaining": value["meta"]["node_rpm_remaining"],
                                        "node_rpm_next_at": value["meta"]["node_rpm_next_at"],
                                        "node_next_attempt_at": value["meta"]["node_next_attempt_at"],
                                        "node_rpm_scope": value["meta"]["node_rpm_scope"],
                                        "node_rpm_db": value["meta"]["node_rpm_db"],
                                    })));
                                }
                                None
                            }),
                        RunnerEvent::Finished { status_code } => Some(("cli_finished", serde_json::json!(status_code))),
                        RunnerEvent::Failed(message) => Some(("task_failed", serde_json::json!(super::state_store::redact_basic(message)))),
                        RunnerEvent::Cancelled => Some(("task_cancelled", serde_json::Value::Null)),
                        _ => None,
                    };
                    if let Some((kind, data)) = entry {
                        if let Err(error) = record(kind, data) {
                            let _ = tx.send(RunnerEvent::Failed(format!("Could not save plan run history: {error}")));
                            cancel.cancel();
                            return false;
                        }
                    }
                    match event {
                        RunnerEvent::Finished { status_code: Some(0) } => {
                            if request.verify_pytest {
                                if let Err(event) = Self::verify_pytest(&request, &tx, &cancel, &mut record).await {
                                    if matches!(event, RunnerEvent::Cancelled) {
                                        let _ = record("task_cancelled", serde_json::Value::Null);
                                    }
                                    let _ = tx.send(event);
                                    return false;
                                }
                            } else if let Err(error) = record("test_result", serde_json::json!({"status": "not_required"})) {
                                let _ = tx.send(RunnerEvent::Failed(format!("Could not save plan run history: {error}")));
                                return false;
                            }
                            if let Err(error) = mark_done(index) {
                                let _ = record("completion_save_failed", serde_json::json!(error.to_string()));
                                let _ = tx.send(RunnerEvent::Failed(format!(
                                    "Task {} succeeded, but its completion could not be saved: {error}",
                                    index + 1
                                )));
                                return false;
                            }
                            if let Err(error) = record("task_completed", serde_json::Value::Null) {
                                let _ = tx.send(RunnerEvent::Failed(format!("Could not save plan run history: {error}")));
                                return false;
                            }
                            let _ = tx.send(RunnerEvent::TaskCompleted);
                            if index + 1 < total {
                                return true;
                            }
                            let _ = tx.send(event);
                            return false;
                        }
                        RunnerEvent::Finished { .. } | RunnerEvent::Failed(_) | RunnerEvent::Cancelled => {
                            let _ = tx.send(event);
                            return false;
                        }
                        _ => {
                            let _ = tx.send(event);
                        }
                    }
                }
                false
            };
            let (_, advance) = tokio::join!(
                self.run_stream_cancellable(&request, step_tx, cancel.clone()),
                forward,
            );
            if !advance {
                break;
            }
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
                RunnerEvent::TaskCompleted | RunnerEvent::Paused | RunnerEvent::Started { .. } | RunnerEvent::Line(_) | RunnerEvent::Stderr(_) | RunnerEvent::Cancelled => {}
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
    fn continue_resolves_project_history_and_loads_only_open_tasks() {
        let temp = tempfile::tempdir().unwrap();
        let repo = temp.path().join("project");
        let plans = repo.join("docs/plans");
        std::fs::create_dir_all(&plans).unwrap();
        std::fs::write(
            plans.join("plan-1.md"),
            "## Tasks\n\n- [x] Finished\n- [ ] Resume here\n",
        ).unwrap();

        let history_dir = temp.path().join("history");
        assert_eq!(PlanHistory::latest_plan_in(&history_dir, &repo).unwrap(), None);
        std::fs::create_dir(&history_dir).unwrap();
        for (file, project, plan) in [
            ("run-a.jsonl", repo.clone(), "plan-1.md"),
            ("run-z.jsonl", temp.path().join("other"), "other.md"),
        ] {
            let mut history = PlanHistory {
                file: std::fs::File::create(history_dir.join(file)).unwrap(),
            };
            history.record(None, "run_started", serde_json::json!({
                "project": project, "plan": plan,
            })).unwrap();
        }

        let name = PlanHistory::latest_plan_in(&history_dir, &repo).unwrap().unwrap();
        let plan = super::super::state_store::PlanRun::load(&repo, &name).unwrap();
        assert_eq!(plan.completed, 1);
        assert_eq!(plan.tasks, ["Resume here"]);
    }


    #[cfg(unix)]
    async fn pytest_must_succeed_before_a_task_is_marked_done() {
        use std::{fs, os::unix::fs::PermissionsExt};

        let dir = tempfile::tempdir().unwrap();
        let executable = dir.path().join("fake-forgepath");
        let python = dir.path().join(".venv/bin/python");
        fs::create_dir_all(python.parent().unwrap()).unwrap();
        fs::write(&executable, "#!/bin/sh\nprintf '%s\\n' '{\"type\":\"patch\",\"data\":\"sample diff\"}'\n").unwrap();
        fs::set_permissions(&executable, fs::Permissions::from_mode(0o700)).unwrap();
        let runner = ForgepathRunner::new(executable);

        for code in [0, 1, 5] {
            fs::write(&python, format!("#!/bin/sh\nexit {code}\n")).unwrap();
            fs::set_permissions(&python, fs::Permissions::from_mode(0o700)).unwrap();
            let mut request = RunRequest::new("Add and run tests", dir.path().to_str().unwrap());
            request.verify_pytest = true;
            let (tx, mut rx) = mpsc::unbounded_channel();
            let mut marked = false;
            let history_path = dir.path().join(format!("history-{code}.jsonl"));
            let history = PlanHistory { file: std::fs::File::create(&history_path).unwrap() };
            runner.run_sequence(vec![request], Some(history), |_| {
                marked = true;
                Ok(())
            }, tx, CancelToken::new(), None).await;
            assert_eq!(marked, code == 0);
            let records: Vec<serde_json::Value> = fs::read_to_string(history_path).unwrap()
                .lines().map(|line| serde_json::from_str(line).unwrap()).collect();
            let diff = records.iter().find(|row| row["event"] == "diff").unwrap();
            let test = records.iter().find(|row| row["event"] == "test_result").unwrap();
            assert_eq!(diff["task"], test["task"]);
            assert_eq!(diff["data"]["text"], "sample diff");
            assert_eq!(test["data"]["exit_code"], code);

            let mut failure = None;
            while let Some(event) = rx.recv().await {
                if let RunnerEvent::Failed(message) = event {
                    failure = Some(message);
                }
            }
            assert_eq!(failure.is_some(), code != 0);
            if code == 5 {
                assert!(failure.unwrap().contains("collected no tests"));
            }
        }
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn runs_tasks_in_order_and_stops_after_failure() {
        use std::{fs, os::unix::fs::PermissionsExt};

        let dir = tempfile::tempdir().unwrap();
        let executable = dir.path().join("fake-forgepath");
        fs::write(&executable, "#!/bin/sh\ntest \"$1\" != fail\n").unwrap();
        fs::set_permissions(&executable, fs::Permissions::from_mode(0o700)).unwrap();
        let runner = ForgepathRunner::new(executable);
        let requests = ["first", "fail", "skip"]
            .map(|task| RunRequest::new(task, dir.path().to_str().unwrap()));
        let (tx, mut rx) = mpsc::unbounded_channel();
        let mut completed = Vec::new();
        runner.run_sequence(requests.into(), None, |index| {
            completed.push(index);
            Ok(())
        }, tx, CancelToken::new(), None).await;
        assert_eq!(completed, [0]);

        let mut started = Vec::new();
        let mut exits = Vec::new();
        let mut completion_events = 0;
        while let Some(event) = rx.recv().await {
            match event {
                RunnerEvent::Started { prompt, .. } => started.push(prompt),
                RunnerEvent::TaskCompleted => completion_events += 1,
                RunnerEvent::Finished { status_code } => exits.push(status_code),
                other => panic!("Unexpected runner event: {other:?}"),
            }
        }
        assert_eq!(started, ["first", "fail"]);
        assert_eq!(exits, [Some(1)]);
        assert_eq!(completion_events, 1);
        pytest_must_succeed_before_a_task_is_marked_done().await;
    }


    #[cfg(unix)]
    #[tokio::test]
    async fn pause_saves_current_task_and_resume_runs_only_open_tasks() {
        use super::super::state_store::PlanRun;
        use std::{fs, os::unix::fs::PermissionsExt};

        let dir = tempfile::tempdir().unwrap();
        let executable = dir.path().join("fake-forgepath");
        let project = dir.path().to_str().unwrap();
        let plan_file = dir.path().join("docs/plans/plan-1.md");
        let gate = dir.path().join("finish-first-task");
        fs::create_dir_all(plan_file.parent().unwrap()).unwrap();
        fs::write(&plan_file, "## Tasks\n- [ ] first\n- [ ] second\n").unwrap();
        fs::write(&executable, r#"#!/bin/sh
if [ "$1" = first ]; then
    until [ -f "$(dirname "$0")/finish-first-task" ]; do sleep 0.01; done
fi
"#).unwrap();
        fs::set_permissions(&executable, fs::Permissions::from_mode(0o700)).unwrap();
        let runner = ForgepathRunner::new(executable);
        let mut plan = PlanRun::load(dir.path(), "plan-1.md").unwrap();
        let requests = plan.tasks.iter().map(|task| RunRequest::new(task, project)).collect();
        let pause = PauseToken::default();
        let (tx, mut rx) = mpsc::unbounded_channel();
        let history_path = dir.path().join("history.jsonl");
        let history = PlanHistory { file: fs::File::create(&history_path).unwrap() };

        tokio::time::timeout(std::time::Duration::from_secs(5), async {
            tokio::join!(
                runner.run_sequence(
                    requests, Some(history), |index| plan.mark_done(index),
                    tx, CancelToken::new(), Some(pause.clone()),
                ),
                async {
                    assert!(matches!(rx.recv().await, Some(RunnerEvent::Started { prompt, .. }) if prompt == "first"));
                    pause.request();
                    assert!(fs::read_to_string(&plan_file).unwrap().contains("- [ ] first"));
                    fs::write(&gate, "").unwrap();
                    assert!(matches!(rx.recv().await, Some(RunnerEvent::TaskCompleted)));
                    assert!(matches!(rx.recv().await, Some(RunnerEvent::Paused)));
                    assert!(rx.recv().await.is_none());
                },
            );
        }).await.unwrap();

        let records = fs::read_to_string(history_path).unwrap();
        assert!(records.contains("run_paused"));
        assert_eq!(fs::read_to_string(&plan_file).unwrap(), "## Tasks\n- [x] first\n- [ ] second\n");
        let mut resumed = PlanRun::load(dir.path(), "plan-1.md").unwrap();
        assert_eq!(resumed.tasks, ["second"]);
        let requests = resumed.tasks.iter().map(|task| RunRequest::new(task, project)).collect();
        let (tx, mut rx) = mpsc::unbounded_channel();
        runner.run_sequence(
            requests, None, |index| resumed.mark_done(index),
            tx, CancelToken::new(), Some(PauseToken::default()),
        ).await;
        assert!(matches!(rx.recv().await, Some(RunnerEvent::Started { prompt, .. }) if prompt == "second"));
        assert!(matches!(rx.recv().await, Some(RunnerEvent::TaskCompleted)));
        assert!(matches!(rx.recv().await, Some(RunnerEvent::Finished { status_code: Some(0) })));
        assert_eq!(fs::read_to_string(plan_file).unwrap(), "## Tasks\n- [x] first\n- [x] second\n");
    }

    #[test]
    fn builds_dry_run_json_command() {
        let runner = ForgepathRunner::new("forgepath");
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

    #[cfg(unix)]
    #[tokio::test]
    async fn cancels_process_after_stdout_closes() {
        use std::os::unix::fs::PermissionsExt;
        use std::time::Duration;

        let dir = tempfile::tempdir().unwrap();
        let executable = dir.path().join("forgepath");
        std::fs::write(&executable, "#!/bin/sh\nexec 1>&-\necho ready >&2\nexec sleep 30\n").unwrap();
        std::fs::set_permissions(&executable, std::fs::Permissions::from_mode(0o700)).unwrap();
        let runner = ForgepathRunner::new(executable);
        let request = RunRequest::new("test", dir.path().to_str().unwrap());
        let cancel = CancelToken::new();
        let (tx, mut rx) = mpsc::unbounded_channel();

        tokio::time::timeout(Duration::from_secs(5), async {
            tokio::join!(
                runner.run_stream_cancellable(&request, tx, cancel.clone()),
                async {
                    assert!(matches!(rx.recv().await, Some(RunnerEvent::Started { .. })));
                    assert!(matches!(rx.recv().await, Some(RunnerEvent::Stderr(line)) if line == "ready"));
                    // Let the runner reach EOF before requesting cancellation.
                    tokio::time::sleep(Duration::from_millis(100)).await;
                    cancel.cancel();
                    assert!(matches!(rx.recv().await, Some(RunnerEvent::Cancelled)));
                    assert!(rx.recv().await.is_none());
                },
            );
        })
        .await
        .expect("runner did not stop after cancellation");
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
    use std::ffi::OsStr;

    let request = serde_json::to_string(request).map_err(|error| error.to_string())?;
    forgepath_json_args(
        &[OsStr::new(command), OsStr::new(action)],
        Some(request),
    )
    .await
}

#[cfg(feature = "gui")]
pub async fn forgepath_json_args<T: serde::de::DeserializeOwned>(
    args: &[&std::ffi::OsStr],
    request: Option<String>,
) -> Result<T, String> {
    use gtk4::gio::{Subprocess, SubprocessFlags};

    let runner = ForgepathRunner::default();
    let argv: Vec<_> = std::iter::once(runner.program.as_os_str())
        .chain(args.iter().copied())
        .collect();
    let process = Subprocess::newv(
        &argv,
        SubprocessFlags::STDIN_PIPE | SubprocessFlags::STDOUT_PIPE | SubprocessFlags::STDERR_PIPE,
    )
    .map_err(|error| format!("Could not start Forgepath: {error}"))?;
    let (stdout, stderr) = process
        .communicate_utf8_future(request)
        .await
        .map_err(|error| error.to_string())?;
    if !process.is_successful() {
        let detail = stderr.as_deref().unwrap_or("").trim();
        return Err(format!("Forgepath failed: {detail}"));
    }
    serde_json::from_str(stdout.as_deref().unwrap_or(""))
        .map_err(|error| format!("Invalid Forgepath response: {error}"))
}
