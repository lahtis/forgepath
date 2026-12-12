//! Minimal MCP Streamable HTTP client (first slice).
//! Supports initialize + tools/call over HTTPS with Bearer auth.

use serde_json::Value;
#[cfg(feature = "gui")]
use serde_json::json;
#[cfg(feature = "gui")]
use std::ffi::OsString;

#[derive(Clone, Debug)]
pub struct McpServer {
    pub name: String,
    pub url: String,
    pub bearer_env: Option<String>,
    pub env_file: Option<String>,
}

fn bearer(server: &McpServer) -> Result<Option<String>, String> {
    let Some(env) = server.bearer_env.as_ref().filter(|s| !s.trim().is_empty()) else {
        return Ok(None);
    };
    if let Some(val) = std::env::var(env).ok().filter(|v| !v.trim().is_empty()) {
        return Ok(Some(val));
    }
    if let Some(path) = server.env_file.as_ref().filter(|s| !s.trim().is_empty()) {
        let path = expand_tilde(path);
        if let Some(val) = read_env_file_value(&path, env) {
            return Ok(Some(val));
        }
    }
    Err(format!("Missing MCP API key environment variable: {env} (set env or configure mcp.env_file)"))
}

fn expand_tilde(path: &str) -> std::path::PathBuf {
    if path == "~" {
        if let Some(home) = std::env::var_os("HOME") {
            return std::path::PathBuf::from(home);
        }
    }
    if let Some(rest) = path.strip_prefix("~/") {
        if let Some(home) = std::env::var_os("HOME") {
            return std::path::PathBuf::from(home).join(rest);
        }
    }
    std::path::PathBuf::from(path)
}

pub(super) fn read_env_file_value(path: &std::path::Path, key: &str) -> Option<String> {
    let text = std::fs::read_to_string(path).ok()?;
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') { continue; }
        let line = line.strip_prefix("export ").unwrap_or(line);
        let Some((k, v)) = line.split_once('=') else { continue; };
        if k.trim() != key { continue; }
        let mut v = v.trim().to_string();
        if (v.starts_with('"') && v.ends_with('"') && v.len() >= 2) || (v.starts_with('\'') && v.ends_with('\'') && v.len() >= 2) {
            v = v[1..v.len()-1].to_string();
        }
        if !v.is_empty() { return Some(v); }
    }
    None
}

#[cfg(feature = "gui")]
async fn post_jsonrpc(server: &McpServer, body: &Value, session_id: Option<&str>) -> Result<(Value, Option<String>), String> {
    use gtk4::gio::{Subprocess, SubprocessFlags};
    let token = bearer(server)?;
    let mut args: Vec<OsString> = [
        "curl", "--disable", "--silent", "--show-error",
        "--max-time", "60",
        "--max-filesize", "10485760",
        "--write-out", "\n__HTTP_STATUS__:%{http_code}\n",
        "-H", "Content-Type: application/json",
        "-H", "Accept: application/json, text/event-stream",
        "--data-binary", "@-",
    ].into_iter().map(OsString::from).collect();
    if let Some(token) = token.as_deref() {
        args.push(OsString::from("-H"));
        args.push(OsString::from(format!("Authorization: Bearer {token}")));
    }
    if let Some(sid) = session_id {
        args.push(OsString::from("-H"));
        args.push(OsString::from(format!("Mcp-Session-Id: {sid}")));
    }
    // include headers to capture session id
    args.push(OsString::from("-i"));
    args.push(OsString::from("--globoff"));
    args.push(OsString::from("--"));
    args.push(OsString::from(&server.url));

    let argv: Vec<_> = args.iter().map(|s| s.as_os_str()).collect();
    let process = Subprocess::newv(&argv, SubprocessFlags::STDOUT_PIPE | SubprocessFlags::STDERR_PIPE | SubprocessFlags::STDIN_PIPE)
        .map_err(|e| e.to_string())?;
    let (stdout, stderr) = process.communicate_utf8_future(Some(body.to_string())).await.map_err(|e| e.to_string())?;
    if !process.is_successful() {
        let msg = stderr.unwrap_or_default();
        return Err(if msg.trim().is_empty() { "curl failed".into() } else { msg.trim().to_string() });
    }
    let stdout = stdout.unwrap_or_default();
    let (raw, status) = stdout.rsplit_once("\n__HTTP_STATUS__:").ok_or("invalid MCP response")?;
    let status = status.trim();
    // Split headers/body
    let (headers, body_text) = split_headers_body(raw);
    let new_session = header_value(&headers, "mcp-session-id").map(|s| s.to_string());
    let body_text = body_text.trim();
    if status != "200" && status != "202" {
        return Err(format_http_error(status, body_text));
    }
    if body_text.is_empty() {
        return Ok((json!({}), new_session.or(session_id.map(str::to_string))));
    }
    // Handle SSE: pick last data: JSON line with "result" or "error".
    if body_text.starts_with("event:") || body_text.starts_with("data:") {
        let mut last = None;
        for line in body_text.lines() {
            let line = line.trim();
            if let Some(data) = line.strip_prefix("data:") {
                let data = data.trim();
                if data.is_empty() || data == "[DONE]" { continue; }
                if let Ok(v) = serde_json::from_str::<Value>(data) {
                    last = Some(v);
                }
            }
        }
        return Ok((last.unwrap_or(json!({})), new_session.or(session_id.map(str::to_string))));
    }
    let v: Value = serde_json::from_str(body_text).map_err(|e| format!("invalid JSON response: {e}"))?;
    Ok((v, new_session.or(session_id.map(str::to_string))))
}

fn split_headers_body(raw: &str) -> (String, String) {
    // curl -i may include multiple header blocks (HTTP/1.1 100 etc); take last.
    let normalized = raw.replace("\r\n", "\n");
    if let Some(idx) = normalized.rfind("\n\n") {
        let before = &normalized[..idx];
        // If there are multiple header blocks, find the last HTTP status line block.
        if let Some(pos) = before.rfind("\nHTTP/") {
            let headers = &before[pos+1..];
            return (headers.to_string(), normalized[idx+2..].to_string());
        }
        if before.starts_with("HTTP/") {
            return (before.to_string(), normalized[idx+2..].to_string());
        }
    }
    (String::new(), normalized)
}

fn header_value<'a>(headers: &'a str, name: &str) -> Option<&'a str> {
    for line in headers.lines() {
        if let Some((k, v)) = line.split_once(':') {
            if k.trim().eq_ignore_ascii_case(name) {
                return Some(v.trim());
            }
        }
    }
    None
}

#[cfg(feature = "gui")]
pub async fn call_tool(server: &McpServer, tool: &str, arguments: Value) -> Result<Value, String> {
    let init = json!({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "forgepath", "version": "0.1.0"}
        }
    });
    let (_init_resp, session_id) = post_jsonrpc(server, &init, None).await?;
    // Best-effort initialized notification (some servers require it)
    let initialized = json!({"jsonrpc":"2.0","method":"notifications/initialized","params":{}});
    let _ = post_jsonrpc(server, &initialized, session_id.as_deref()).await;

    let call = json!({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments}
    });
    let (resp, _) = post_jsonrpc(server, &call, session_id.as_deref()).await?;
    if let Some(err) = resp.get("error") {
        return Err(format_jsonrpc_error(err));
    }
    let result = resp.get("result").cloned().unwrap_or(resp);
    if result.get("isError").and_then(|v| v.as_bool()) == Some(true) {
        let msg = extract_text_content(&result);
        return Err(classify_message(if msg.trim().is_empty() { "MCP tool error".into() } else { msg }));
    }
    Ok(result)
}

fn format_http_error(status: &str, body: &str) -> String {
    if let Ok(v) = serde_json::from_str::<Value>(body) {
        let msg = v.get("message").and_then(|v| v.as_str())
            .or_else(|| v.get("error").and_then(|v| v.as_str()))
            .or_else(|| v.pointer("/error/message").and_then(|v| v.as_str()))
            .unwrap_or("");
        if !msg.is_empty() {
            return classify_http_status(status, msg);
        }
    }
    classify_http_status(status, body.trim())
}

fn classify_http_status(status: &str, detail: &str) -> String {
    let prefix = match status {
        "400" => "Invalid request",
        "401" => "Authentication failed (check API key)",
        "403" => "Access denied",
        "404" => "Not found",
        "409" => "Already exists",
        "429" => "Rate limit or quota exceeded",
        "500" | "502" | "503" | "504" => "Server error",
        _ => "Request failed",
    };
    let detail = detail.trim();
    if detail.is_empty() || detail.starts_with('{') {
        format!("{prefix} (HTTP {status})")
    } else {
        format!("{prefix} (HTTP {status}): {detail}")
    }
}

fn format_jsonrpc_error(err: &Value) -> String {
    let msg = err.get("message").and_then(|v| v.as_str()).unwrap_or("MCP error");
    let code = err.get("code").and_then(|v| v.as_i64());
    let detail = err.get("data").map(|d| {
        if let Some(s) = d.as_str() { s.to_string() } else { d.to_string() }
    }).unwrap_or_default();
    let base = if detail.is_empty() || detail == "null" { msg.to_string() } else { format!("{msg}: {detail}") };
    let classified = classify_message(base);
    match code {
        Some(code) => format!("{classified} (MCP code {code})"),
        None => classified,
    }
}

fn classify_message(msg: String) -> String {
    let lower = msg.to_lowercase();
    if lower.contains("rate limit") || lower.contains("quota") {
        return format!("Rate limit/quota: {msg}");
    }
    if lower.contains("unauthorized") || lower.contains("invalid api key") || lower.contains("auth") {
        return format!("Authentication: {msg}");
    }
    if lower.contains("not found") {
        return format!("Not found: {msg}");
    }
    msg
}

pub fn extract_text_content(result: &Value) -> String {
    if let Some(content) = result.get("content").and_then(|v| v.as_array()) {
        let texts: Vec<String> = content.iter().filter_map(|item| {
            if item.get("type").and_then(|v| v.as_str()) == Some("text") {
                item.get("text").and_then(|v| v.as_str()).map(|s| s.to_string())
            } else {
                None
            }
        }).collect();
        if !texts.is_empty() { return texts.join("\n"); }
    }
    if let Some(s) = result.as_str() { return s.to_string(); }
    serde_json::to_string_pretty(result).unwrap_or_else(|_| result.to_string())
}

#[cfg(feature = "gui")]
pub async fn list_tools(server: &McpServer) -> Result<Vec<McpTool>, String> {
    let init = json!({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "forgepath", "version": "0.1.0"}
        }
    });
    let (_init_resp, session_id) = post_jsonrpc(server, &init, None).await?;
    let initialized = json!({"jsonrpc":"2.0","method":"notifications/initialized","params":{}});
    let _ = post_jsonrpc(server, &initialized, session_id.as_deref()).await;

    let req = json!({"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}});
    let (resp, _) = post_jsonrpc(server, &req, session_id.as_deref()).await?;
    if let Some(err) = resp.get("error") {
        return Err(format_jsonrpc_error(err));
    }
    let result = resp.get("result").cloned().unwrap_or(resp);
    let tools = result.get("tools").and_then(|v| v.as_array()).cloned().unwrap_or_default();
    Ok(tools.into_iter().filter_map(|t| {
        let name = t.get("name").and_then(|v| v.as_str())?.to_string();
        let description = t.get("description").and_then(|v| v.as_str()).unwrap_or("").to_string();
        Some(McpTool { name, description })
    }).collect())
}

#[derive(Clone, Debug)]
pub struct McpTool {
    pub name: String,
    pub description: String,
}

pub fn resolve_tool_name(tools: &[McpTool], configured: Option<&str>, preferred: &[&str]) -> Option<String> {
    if let Some(name) = configured.map(str::trim).filter(|s| !s.is_empty()) {
        return Some(name.to_string());
    }
    for candidate in preferred {
        if tools.iter().any(|t| t.name == *candidate) {
            return Some((*candidate).to_string());
        }
    }
    // fuzzy fallback: contains keyword
    for candidate in preferred {
        let needle = candidate.trim_start_matches("search_").trim_start_matches("save_").trim_start_matches("add_");
        if let Some(tool) = tools.iter().find(|t| t.name.contains(needle)) {
            return Some(tool.name.clone());
        }
    }
    None
}
