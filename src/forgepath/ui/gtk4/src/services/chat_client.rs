//! Minimal chat completion client for the GTK4 planning chat.
//! Uses curl subprocess (consistent with existing GTK4 services). No streaming.

use crate::services::{cloud_profiles::CloudProfile, settings::UiSettings};
use serde::Deserialize;

#[derive(Clone, Debug)]
pub struct ChatTarget {
    pub provider_name: String,
    pub model: String,
    pub kind: TargetKind,
}

#[derive(Clone, Debug)]
pub enum TargetKind {
    Ollama { base_url: String },
    OpenAiCompatible { base_url: String, bearer_env: Option<String> },
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct ChatMsg {
    pub role: String,
    pub content: String,
}

#[derive(Deserialize)]
struct OllamaChatResponse {
    #[serde(default)]
    message: Option<OllamaMsg>,
    #[serde(default)]
    error: Option<String>,
}
#[derive(Deserialize)]
struct OllamaMsg { #[serde(default)] content: String }

#[derive(Deserialize)]
struct OaiChatResponse {
    #[serde(default)]
    choices: Vec<OaiChoice>,
    #[serde(default)]
    error: Option<OaiError>,
}
#[derive(Deserialize)]
struct OaiChoice { #[serde(default)] message: Option<OaiMsg> }
#[derive(Deserialize)]
struct OaiMsg { #[serde(default)] content: String }
#[derive(Deserialize)]
struct OaiError { #[serde(default)] message: String }

pub fn resolve_target(settings: &UiSettings) -> Result<ChatTarget, String> {
    if let Some(profile) = settings.active_profile() {
        let model = profile.primary_model.clone()
            .or_else(|| profile.models.first().cloned())
            .ok_or_else(|| "No model selected for this provider".to_string())?;
        if profile.local_engine && is_ollama_profile(profile) {
            let base = normalize_ollama_base(&profile.base_url);
            return Ok(ChatTarget { provider_name: profile.name.clone(), model, kind: TargetKind::Ollama { base_url: base } });
        }
        if profile.api_format == "openai_compatible" || profile.local_engine {
            let base = normalize_oai_base(&profile.base_url);
            let bearer_env = resolve_bearer_env(profile);
            return Ok(ChatTarget { provider_name: profile.name.clone(), model, kind: TargetKind::OpenAiCompatible { base_url: base, bearer_env } });
        }
        return Err(format!("Provider '{}' does not support chat yet", profile.name));
    }
    // No active profile: use local Ollama if available.
    if settings.ollama_hidden {
        return Err("No provider selected".to_string());
    }
    let model = settings.chat_model.clone().ok_or_else(|| "No model selected".to_string())?;
    let base = normalize_ollama_base(settings.ollama_host.as_deref().unwrap_or("http://127.0.0.1:11434"));
    let name = settings.ollama_display_name.clone().unwrap_or_else(|| "Ollama".to_string());
    Ok(ChatTarget { provider_name: name, model, kind: TargetKind::Ollama { base_url: base } })
}

fn is_ollama_profile(profile: &CloudProfile) -> bool {
    let b = profile.base_url.to_lowercase();
    profile.api_format == "ollama" || b.contains(":11434") || b.ends_with("/api") || b.contains("/api/")
}

fn normalize_ollama_base(value: &str) -> String {
    let v = value.trim().trim_end_matches('/');
    v.strip_suffix("/v1").or_else(|| v.strip_suffix("/api")).unwrap_or(v).to_string()
}

fn normalize_oai_base(value: &str) -> String {
    let v = value.trim().trim_end_matches('/');
    if v.ends_with("/v1") || v.ends_with("/v1beta/openai") {
        v.to_string()
    } else {
        format!("{v}/v1")
    }
}

fn resolve_bearer_env(profile: &CloudProfile) -> Option<String> {
    // Use explicit key_reference as env var name when key_source indicates env.
    let src = profile.key_source.as_deref().unwrap_or("");
    if matches!(src, "env" | "environment" | "env_var" | "shell") {
        return profile.key_reference.clone().filter(|s| !s.trim().is_empty());
    }
    // Common case: key_reference contains env var name.
    profile.key_reference.clone().filter(|s| !s.trim().is_empty() && !s.contains(' '))
}

#[cfg(feature = "gui")]
pub async fn send_chat(target: &ChatTarget, messages: &[ChatMsg], timeout_seconds: u32) -> Result<String, String> {
    use std::ffi::OsString;

    use gtk4::gio::{Subprocess, SubprocessFlags};
    let timeout = timeout_seconds.max(5);
    let (url, body, bearer) = match &target.kind {
        TargetKind::Ollama { base_url } => {
            let url = format!("{base_url}/api/chat");
            let body = serde_json::json!({
                "model": target.model,
                "messages": messages,
                "stream": false,
            }).to_string();
            (url, body, None)
        }
        TargetKind::OpenAiCompatible { base_url, bearer_env } => {
            let url = format!("{base_url}/chat/completions");
            let body = serde_json::json!({
                "model": target.model,
                "messages": messages,
                "stream": false,
            }).to_string();
            let bearer = bearer_env.as_deref()
                .and_then(super::provider_catalog::configured_model_api_key);
            if bearer_env.is_some() && bearer.is_none() {
                return Err(format!("Set {} in the environment or in Forgepath’s .env file.", bearer_env.as_deref().unwrap_or_default()));
            }
            (url, body, bearer)
        }
    };

    let mut args: Vec<OsString> = [
        "curl", "--disable", "--silent", "--show-error",
        "--max-time", &timeout.to_string(),
        "--max-filesize", "10485760",
        "--write-out", "\n%{http_code}",
        "-H", "Content-Type: application/json",
    ].into_iter().map(OsString::from).collect();
    let input = if let Some(token) = bearer.as_deref() {
        // Pass both header and request body through stdin, keeping the key out of argv.
        args.extend([OsString::from("--config"), OsString::from("-")]);
        format!(
            "header = {}\ndata-binary = {}\n",
            serde_json::Value::String(format!("Authorization: Bearer {token}")),
            serde_json::Value::String(body),
        )
    } else {
        args.extend([OsString::from("--data-binary"), OsString::from("@-")]);
        body
    };
    args.push(OsString::from("--globoff"));
    args.push(OsString::from("--"));
    args.push(OsString::from(&url));

    let argv: Vec<_> = args.iter().map(|s| s.as_os_str()).collect();
    let process = Subprocess::newv(&argv, SubprocessFlags::STDOUT_PIPE | SubprocessFlags::STDERR_PIPE | SubprocessFlags::STDIN_PIPE)
        .map_err(|e| e.to_string())?;
    let (stdout, stderr) = process.communicate_utf8_future(Some(input)).await.map_err(|e| e.to_string())?;
    if !process.is_successful() {
        let msg = stderr.unwrap_or_default();
        return Err(if msg.trim().is_empty() { "curl failed".into() } else { msg.trim().to_string() });
    }
    let stdout = stdout.unwrap_or_default();
    let (resp_body, code) = stdout.rsplit_once('\n').ok_or("invalid response")?;
    if code != "200" {
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(resp_body) {
            if let Some(m) = v.pointer("/error/message").and_then(|v| v.as_str()) {
                return Err(format!("HTTP {code}: {m}"));
            }
            if let Some(m) = v.get("error").and_then(|v| v.as_str()) {
                return Err(format!("HTTP {code}: {m}"));
            }
        }
        return Err(format!("HTTP {code}"));
    }
    parse_response(&target.kind, resp_body)
}

fn parse_response(kind: &TargetKind, body: &str) -> Result<String, String> {
    match kind {
        TargetKind::Ollama { .. } => {
            let r: OllamaChatResponse = serde_json::from_str(body).map_err(|e| e.to_string())?;
            if let Some(err) = r.error.filter(|e| !e.is_empty()) { return Err(err); }
            Ok(r.message.map(|m| m.content).unwrap_or_default())
        }
        TargetKind::OpenAiCompatible { .. } => {
            let r: OaiChatResponse = serde_json::from_str(body).map_err(|e| e.to_string())?;
            if let Some(err) = r.error { if !err.message.is_empty() { return Err(err.message); } }
            Ok(r.choices.into_iter().next().and_then(|c| c.message).map(|m| m.content).unwrap_or_default())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_gemini_openai_api_path() {
        assert_eq!(
            normalize_oai_base("https://generativelanguage.googleapis.com/v1beta/openai/"),
            "https://generativelanguage.googleapis.com/v1beta/openai",
        );
        assert_eq!(normalize_oai_base("https://example.test/openai/"), "https://example.test/openai/v1");
    }

    #[test]
    fn parses_ollama_chat_response() {
        let body = r#"{"message":{"role":"assistant","content":"Hello"},"done":true}"#;
        let got = parse_response(&TargetKind::Ollama { base_url: "http://127.0.0.1:11434".into() }, body).unwrap();
        assert_eq!(got, "Hello");
    }

    #[test]
    fn parses_openai_chat_response() {
        let body = r#"{"choices":[{"message":{"role":"assistant","content":"Hi"}}]}"#;
        let got = parse_response(&TargetKind::OpenAiCompatible { base_url: "http://127.0.0.1:8000/v1".into(), bearer_env: None }, body).unwrap();
        assert_eq!(got, "Hi");
    }
}
