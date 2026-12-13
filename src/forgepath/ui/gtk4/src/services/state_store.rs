//! Append-only local chat/task log (JSONL). Source of truth for UI state.
//! Vector index is derived later and must be rebuildable from this log.

use crate::domain::events::ChatMessage;
use serde::{Deserialize, Serialize};
use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct LogEntry {
    pub kind: String,
    pub created_at: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub project: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub task_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub conversation_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub run_id: Option<String>,
    #[serde(default)]
    pub payload: serde_json::Value,
}

impl LogEntry {
    pub fn chat(message: ChatMessage) -> Self {
        Self {
            kind: "chat".to_string(),
            created_at: message.created_at.clone(),
            project: message.project.clone(),
            task_id: None,
            conversation_id: None,
            run_id: message.run_id.clone(),
            payload: serde_json::to_value(message).unwrap_or(serde_json::Value::Null),
        }
    }
}

pub fn default_log_file() -> Option<PathBuf> {
    dirs::config_dir().map(|p| p.join("forgepath").join("gtk4-chat.jsonl"))
}

pub fn append_jsonl(path: &Path, entry: &LogEntry) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let mut f = OpenOptions::new().create(true).append(true).open(path)?;
    let line = serde_json::to_string(entry).unwrap_or_else(|_| "{}".into());
    f.write_all(format!("{line}\n").as_bytes())?;
    Ok(())
}

pub fn read_jsonl(path: &Path) -> std::io::Result<Vec<LogEntry>> {
    let file = match OpenOptions::new().read(true).open(path) {
        Ok(f) => f,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(e) => return Err(e),
    };
    let reader = BufReader::new(file);
    let mut out = Vec::new();
    for line in reader.lines() {
        let line = line?;
        let trimmed = line.trim();
        if trimmed.is_empty() { continue; }
        if let Ok(entry) = serde_json::from_str::<LogEntry>(trimmed) {
            out.push(entry);
        }
    }
    Ok(out)
}

pub fn project_entries<'a>(
    entries: &'a [LogEntry],
    project: Option<&'a str>,
) -> impl Iterator<Item = &'a LogEntry> {
    entries.iter().filter(move |entry| entry.project.as_deref() == project)
}

pub fn conversation_messages<'a>(
    entries: &'a [LogEntry],
    project: Option<&'a str>,
    conversation: Option<&'a str>,
) -> impl Iterator<Item = ChatMessage> + 'a {
    project_entries(entries, project)
        .filter(move |entry| entry.kind == "chat" && entry.conversation_id.as_deref() == conversation)
        .filter_map(|entry| ChatMessage::deserialize(&entry.payload).ok())
}

pub fn read_text_attachment(path: &Path) -> std::io::Result<String> {
    const MAX_TEXT_BYTES: u64 = 256 * 1024;
    if !path.metadata()?.is_file() {
        return Err(std::io::Error::other("Choose a regular text file"));
    }
    let file = fs::File::open(path)?;
    let mut text = String::new();
    file.take(MAX_TEXT_BYTES + 1).read_to_string(&mut text)?;
    if text.len() as u64 > MAX_TEXT_BYTES || text.contains('\0') {
        return Err(std::io::Error::other("Choose a UTF-8 text file up to 256 KiB"));
    }
    Ok(text)
}

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq)]
pub struct ConversationMeta {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub title: Option<String>,
    #[serde(default)]
    pub archived: bool,
    #[serde(default)]
    pub pinned: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq)]
struct ConversationMetaFile {
    #[serde(default)]
    entries: std::collections::BTreeMap<String, ConversationMeta>,
}

fn conversation_meta_key(project: Option<&str>, conversation_id: &str) -> String {
    format!("{}\0{}", project.unwrap_or_default(), conversation_id)
}

pub fn conversation_meta_path() -> Option<PathBuf> {
    dirs::config_dir().map(|p| p.join("forgepath").join("ui").join("gtk4").join("conversations.json"))
}

fn load_conversation_meta_file(path: &Path) -> ConversationMetaFile {
    let Ok(text) = fs::read_to_string(path) else { return ConversationMetaFile::default(); };
    serde_json::from_str(&text).unwrap_or_default()
}

fn save_conversation_meta_file(path: &Path, file: &ConversationMetaFile) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let text = serde_json::to_string_pretty(file).unwrap_or_else(|_| "{}".into());
    fs::write(path, text)
}

pub fn get_conversation_meta(project: Option<&str>, conversation_id: &str) -> ConversationMeta {
    let Some(path) = conversation_meta_path() else { return ConversationMeta::default(); };
    let file = load_conversation_meta_file(&path);
    file.entries.get(&conversation_meta_key(project, conversation_id)).cloned().unwrap_or_default()
}

pub fn set_conversation_meta(project: Option<&str>, conversation_id: &str, meta: ConversationMeta) -> std::io::Result<()> {
    let Some(path) = conversation_meta_path() else { return Err(std::io::Error::other("no config dir")); };
    let mut file = load_conversation_meta_file(&path);
    let key = conversation_meta_key(project, conversation_id);
    if meta.title.as_deref().unwrap_or("").trim().is_empty() && !meta.archived && !meta.pinned {
        file.entries.remove(&key);
    } else {
        file.entries.insert(key, meta);
    }
    save_conversation_meta_file(&path, &file)
}

pub fn delete_conversation(project: Option<&str>, conversation_id: &str) -> std::io::Result<()> {
    clear_conversation(project, Some(conversation_id))?;
    let _ = set_conversation_meta(project, conversation_id, ConversationMeta::default());
    Ok(())
}

pub fn clear_conversation(project: Option<&str>, conversation_id: Option<&str>) -> std::io::Result<()> {
    let Some(path) = default_log_file() else { return Err(std::io::Error::other("no log file")); };
    let entries = read_jsonl(&path)?;
    let mut kept = Vec::new();
    for entry in entries {
        let same = entry.project.as_deref() == project && entry.conversation_id.as_deref() == conversation_id;
        // Keep conversation marker entries? No, clear means clear.
        if !same {
            kept.push(entry);
        }
    }
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let mut f = OpenOptions::new().create(true).write(true).truncate(true).open(&path)?;
    for entry in kept {
        let line = serde_json::to_string(&entry).unwrap_or_else(|_| "{}".into());
        f.write_all(format!("{line}\n").as_bytes())?;
    }
    Ok(())
}

pub fn redact_basic(text: &str) -> String {
    // Phase 1 redaction: mask obvious key/token assignments.
    // This is intentionally conservative; deeper redaction belongs in shared core.
    let mut out = text.to_string();
    for prefix in ["OPENAI_API_KEY=", "GEMINI_API_KEY=", "ANTHROPIC_API_KEY=", "MISTRAL_API_KEY=", "COHERE_API_KEY=", "HF_TOKEN="] {
        if let Some(pos) = out.find(prefix) {
            let start = pos + prefix.len();
            let end = out[start..].find(char::is_whitespace).map(|i| start + i).unwrap_or(out.len());
            if end > start {
                out.replace_range(start..end, "[REDACTED]");
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn append_and_read_roundtrip() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("log.jsonl");
        let msg = ChatMessage {
            id: "m1".into(),
            role: "user".into(),
            kind: "chat".into(),
            text: "hei".into(),
            created_at: "2026-12-06T00:00:00Z".into(),
            run_id: None,
            project: Some("/tmp/repo".into()),
        };
        append_jsonl(&file, &LogEntry::chat(msg.clone())).unwrap();
        let entries = read_jsonl(&file).unwrap();
        assert_eq!(entries.len(), 1);
        assert_eq!(entries[0].kind, "chat");
    }

    #[test]
    fn filters_legacy_and_named_chats_by_project() {
        let legacy = serde_json::from_str::<LogEntry>(
            r#"{"kind":"chat","created_at":"1","project":"/a","payload":{"id":"m1","role":"user","kind":"chat","text":"old","created_at":"1","project":"/a"}}"#,
        ).unwrap();
        let mut named = legacy.clone();
        named.conversation_id = Some("chat-1".into());
        named.payload["text"] = serde_json::json!("proposal");
        let mut other_project = named.clone();
        other_project.project = Some("/b".into());
        other_project.payload["text"] = serde_json::json!("other");
        let entries = [legacy, named, other_project];
        let messages = |conversation| {
            conversation_messages(&entries, Some("/a"), conversation)
                .map(|message| message.text)
                .collect::<Vec<_>>()
        };
        assert_eq!(messages(None), ["old"]);
        assert_eq!(messages(Some("chat-1")), ["proposal"]);
    }

    #[test]
    fn reads_only_bounded_utf8_text_attachments() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("notes.txt");
        fs::write(&file, "Määrittele tavoitteet").unwrap();
        assert_eq!(read_text_attachment(&file).unwrap(), "Määrittele tavoitteet");
        fs::write(&file, [0xff]).unwrap();
        assert!(read_text_attachment(&file).is_err());
        fs::write(&file, vec![b'a'; 256 * 1024 + 1]).unwrap();
        assert!(read_text_attachment(&file).is_err());
    }

    #[test]
    fn redacts_common_keys() {
        let s = "export OPENAI_API_KEY=sk-123456 SECRET=ok";
        let r = redact_basic(s);
        assert!(r.contains("OPENAI_API_KEY=[REDACTED]"));
        assert!(!r.contains("sk-123456"));
    }
}

pub fn read_project_plan(root: &Path, name: &str) -> std::io::Result<String> {
    let relative = Path::new(name);
    if relative.file_name().and_then(|part| part.to_str()) != Some(name)
        || relative.extension().and_then(|ext| ext.to_str()) != Some("md")
    {
        return Err(std::io::Error::other("Expected a Markdown filename, such as plan-2.md"));
    }
    let root = root.canonicalize()?;
    let directory = root.join("docs/plans");
    let path = directory.join(name);
    if path.canonicalize()? != path {
        return Err(std::io::Error::other("Expected a file directly inside docs/plans"));
    }
    read_text_attachment(&path)
}

pub fn list_project_plans(root: &Path) -> std::io::Result<Vec<String>> {
    let dir = root.join("docs/plans");
    let mut names: Vec<String> = Vec::new();
    let entries = match fs::read_dir(&dir) {
        Ok(entries) => entries,
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => return Ok(names),
        Err(err) => return Err(err),
    };
    for entry in entries {
        let entry = entry?;
        let path = entry.path();
        if !path.is_file() { continue; }
        let Some(name) = path.file_name().and_then(|n| n.to_str()) else { continue; };
        if name.starts_with("plan-") && name.ends_with(".md") {
            names.push(name.to_string());
        }
    }
    names.sort();
    Ok(names)
}

pub struct PlanRun {
    root: std::path::PathBuf,
    name: String,
    document: String,
    markers: Vec<usize>,
    pub tasks: Vec<String>,
    pub completed: usize,
}

impl PlanRun {
    pub fn name(&self) -> &str { &self.name }

    pub fn load(root: &Path, name: &str) -> std::io::Result<Self> {
        let root = root.canonicalize()?;
        let document = read_project_plan(&root, name)?;
        let mut offset = 0;
        let mut completed = 0;
        let (markers, tasks): (Vec<_>, Vec<_>) = document.split_inclusive('\n')
            .map(|line| {
                let start = offset;
                offset += line.len();
                (start + line.len() - line.trim_start().len(), line.trim())
            })
            .skip_while(|(_, line)| *line != "## Tasks")
            .skip(1)
            .take_while(|(_, line)| !line.starts_with("# ") && !line.starts_with("## "))
            .inspect(|(_, line)| {
                if line.strip_prefix("- [x] ").or_else(|| line.strip_prefix("- [X] "))
                    .is_some_and(|task| !task.trim().is_empty())
                {
                    completed += 1;
                }
            })
            .filter_map(|(start, line)| {
                let task = line.strip_prefix("- [ ] ")?.trim();
                (!task.is_empty()).then(|| (start + "- [".len(), task.to_owned()))
            })
            .unzip();
        if tasks.is_empty() {
            return Err(std::io::Error::other("No open tasks in the plan's Tasks section"));
        }
        Ok(Self { root, name: name.to_owned(), document, markers, tasks, completed })
    }

    pub fn mark_done(&mut self, index: usize) -> std::io::Result<()> {
        use std::io::Write;

        let path = self.root.join("docs/plans").join(&self.name);
        let mut updated = self.document.clone();
        let marker = self.markers[index];
        updated.replace_range(marker..marker + 1, "x");
        let mut temporary = tempfile::NamedTempFile::new_in(path.parent().unwrap())?;
        temporary.write_all(updated.as_bytes())?;
        temporary.as_file().set_permissions(fs::metadata(&path)?.permissions())?;
        temporary.as_file().sync_all()?;
        if read_project_plan(&self.root, &self.name)? != self.document {
            return Err(std::io::Error::other("The plan changed during the run"));
        }
        temporary.persist(&path).map_err(|error| error.error)?;
        self.document = updated;
        Ok(())
    }
}

pub fn save_project_plan(root: &Path, reply: &str) -> std::io::Result<std::path::PathBuf> {
    use std::io::Write;

    super::scaffold::create_project_folder(root, "docs/plans")?;
    let directory = root.join("docs/plans");
    let mut tasks = Vec::new();
    for line in reply.lines().map(str::trim) {
        if let Some(task) = line.strip_prefix("- [ ] ") {
            tasks.push(task);
        }
    }
    if tasks.is_empty() {
        // Accept numbered steps only under an explicit checklist heading.
        let mut in_checklist = false;
        for line in reply.lines().map(str::trim) {
            let heading = line.trim_matches(|c: char| matches!(c, '#' | '*' | ':' | ' '));
            if heading.eq_ignore_ascii_case("Markdown Task Checklist (Minimum Requirements)")
                || heading.eq_ignore_ascii_case("Markdown Task Checklist")
            {
                in_checklist = true;
                continue;
            }
            if !in_checklist || line.is_empty() || line == "```markdown" {
                continue;
            }
            let Some((number, task)) = line.split_once(". ") else { break };
            if number.parse::<usize>().is_err() || task.trim().is_empty() {
                break;
            }
            tasks.push(task.trim());
        }
    }
    let checklist = if tasks.is_empty() {
        "_No explicit tasks found. Add implementation steps before running this plan._".to_string()
    } else {
        tasks.into_iter().map(|task| format!("- [ ] {task}")).collect::<Vec<_>>().join("\n")
    };
    let mut temporary = tempfile::NamedTempFile::new_in(&directory)?;
    write!(temporary, "# Implementation plan\n\n## Tasks\n\n{checklist}\n\n## Planning response\n\n{}\n", reply.trim())?;
    for number in 1.. {
        let path = directory.join(format!("plan-{number}.md"));
        match temporary.persist_noclobber(&path) {
            Ok(_) => return Ok(path),
            Err(error) if error.error.kind() == std::io::ErrorKind::AlreadyExists => temporary = error.file,
            Err(error) => return Err(error.error),
        }
    }
    unreachable!()
}

#[cfg(test)]
#[test]
fn plan_exports_tasks_without_replacing_earlier_plans() {
    let project = tempfile::tempdir().unwrap();
    let numbered = tempfile::tempdir().unwrap();
    let plan = save_project_plan(numbered.path(),
        "1. Background\n\n**Markdown Task Checklist (Minimum Requirements):**\n\n```markdown\n1.  Create calculator\n2. Test operations\n```\n\n3. Unrelated"
    ).unwrap();
    assert!(plan.is_file());
    assert_eq!(PlanRun::load(numbered.path(), "plan-1.md").unwrap().tasks,
        ["Create calculator", "Test operations"]);

    let first = save_project_plan(project.path(), "Software brief\n\n- [ ] Add tests").unwrap();
    let second = save_project_plan(project.path(), "1. Add input validation").unwrap();
    assert_eq!(first, project.path().join("docs/plans/plan-1.md"));
    assert_eq!(second, project.path().join("docs/plans/plan-2.md"));
    assert!(fs::read_to_string(first).unwrap().contains("## Tasks\n\n- [ ] Add tests"));
    assert!(fs::read_to_string(&second).unwrap().contains("No explicit tasks found"));
    assert!(read_project_plan(project.path(), "plan-2.md").unwrap().contains("1. Add input validation"));
    assert!(read_project_plan(project.path(), "../plan-2.md").is_err());
    fs::write(&second, "## Tasks\n- [ ] First\n- [x] Done\n- [ ] Second\n## Planning response\n- [ ] Ignore this").unwrap();
    let mut run = PlanRun::load(project.path(), "plan-2.md").unwrap();
    assert_eq!(run.tasks, ["First", "Second"]);
    run.mark_done(0).unwrap();
    let mut resumed = PlanRun::load(project.path(), "plan-2.md").unwrap();
    assert_eq!(resumed.tasks, ["Second"]);
    assert_eq!(resumed.completed, 2);
    let edited = fs::read_to_string(&second).unwrap() + "\nManual edit";
    fs::write(&second, &edited).unwrap();
    assert!(resumed.mark_done(0).is_err());
    assert_eq!(fs::read_to_string(&second).unwrap(), edited);
}
