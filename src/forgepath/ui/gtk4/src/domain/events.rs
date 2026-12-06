use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ForgepathEvent {
    #[serde(rename = "type")]
    pub kind: String,
    #[serde(default)]
    pub message: String,
    #[serde(default)]
    pub data: Value,
}

impl ForgepathEvent {
    pub fn parse_jsonl_line(line: &str) -> Result<Self, serde_json::Error> {
        serde_json::from_str(line)
    }

    pub fn is_terminal(&self) -> bool {
        matches!(self.kind.as_str(), "success" | "error")
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ChatMessage {
    pub id: String,
    pub role: String,
    pub kind: String,
    pub text: String,
    pub created_at: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub run_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub project: Option<String>,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_jsonl_event() {
        let e = ForgepathEvent::parse_jsonl_line(r#"{"type":"status","message":"hello","data":"x"}"#).unwrap();
        assert_eq!(e.kind, "status");
        assert_eq!(e.message, "hello");
        assert!(e.data.is_string());
    }

    #[test]
    fn terminal_detection() {
        let e = ForgepathEvent { kind: "success".into(), message: "".into(), data: Value::Null };
        assert!(e.is_terminal());
    }
}
