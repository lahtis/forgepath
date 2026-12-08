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
