
use crate::i18n::Lang;
use crate::ui::chat_view::ChatView;

pub(super) fn load_mcp_settings() -> Result<(std::path::PathBuf, crate::services::settings::UiSettings), String> {
    let Some(path) = crate::services::settings::default_settings_file() else {
        return Err("No settings file".into());
    };
    let settings = crate::services::settings::load_settings(&path);
    if !settings.mcp.enabled {
        return Err("MCP is not enabled in settings".into());
    }
    if settings.mcp.url.as_deref().unwrap_or("").trim().is_empty() {
        return Err("MCP server URL is missing".into());
    }
    Ok((path, settings))
}

pub(super) fn mcp_server_from_settings(settings: &crate::services::settings::UiSettings) -> crate::services::mcp_client::McpServer {
    let mcp = &settings.mcp;
    crate::services::mcp_client::McpServer {
        name: mcp.name.clone().unwrap_or_else(|| "mcp".into()),
        url: mcp.url.clone().unwrap_or_default(),
        bearer_env: mcp.api_key_env.clone(),
        env_file: mcp.env_file.clone(),
    }
}

pub(super) async fn ensure_mcp_space(
    server: &crate::services::mcp_client::McpServer,
    settings_path: &std::path::PathBuf,
    settings: &mut crate::services::settings::UiSettings,
) -> Result<Option<String>, String> {
    let configured = settings.mcp.space_id.clone().filter(|s| !s.trim().is_empty());
    let space_name = settings.mcp.space_name.clone().filter(|s| !s.trim().is_empty()).unwrap_or_else(|| "Forgepath Memory".to_string());

    // If configured, verify it still exists by listing spaces (MCP has no get_space tool).
    if let Some(space_id) = configured.clone() {
        let listed = crate::services::mcp_client::call_tool(server, "list_spaces", serde_json::json!({})).await;
        if let Ok(value) = listed {
            if let Some(spaces) = extract_spaces(&value) {
                if spaces.iter().any(|s| s.uuid.as_deref() == Some(space_id.as_str())) {
                    return Ok(Some(space_id));
                }
                // Stale/missing configured ID: fall through to resolve by name.
            } else {
                // Couldn't parse list; keep configured ID to avoid destructive surprises.
                return Ok(Some(space_id));
            }
        } else {
            // Listing failed; keep configured ID.
            return Ok(Some(space_id));
        }
    }

    // Resolve by name.
    let listed = crate::services::mcp_client::call_tool(server, "list_spaces", serde_json::json!({})).await?;
    let spaces = extract_spaces(&listed).ok_or_else(|| {
        let raw = crate::services::mcp_client::extract_text_content(&listed);
        let sample: String = raw.chars().take(300).collect();
        format!("MCP list_spaces returned an invalid response: {sample}")
    })?;
    let matches: Vec<_> = spaces.into_iter().filter(|s| s.name.as_deref() == Some(space_name.as_str()) && s.uuid.as_deref().is_some()).collect();
    if matches.len() == 1 {
        let uuid = matches[0].uuid.clone().unwrap();
        settings.mcp.space_id = Some(uuid.clone());
        let _ = crate::services::settings::save_settings(settings_path, settings);
        return Ok(Some(uuid));
    }
    if matches.len() > 1 {
        return Err(format!("Multiple MyMemory spaces named '{space_name}' found; set mcp.space_id manually"));
    }

    // Create.
    let created = crate::services::mcp_client::call_tool(server, "create_space", serde_json::json!({"spaceName": space_name, "isPublic": false})).await?;
    let uuid = extract_created_space_id(&created).ok_or("MCP create_space did not return a space UUID")?;
    settings.mcp.space_id = Some(uuid.clone());
    let _ = crate::services::settings::save_settings(settings_path, settings);
    Ok(Some(uuid))
}

#[derive(Clone, Debug, Default)]
pub(super) struct SpaceInfo { uuid: Option<String>, name: Option<String> }

pub(super) fn extract_spaces(value: &serde_json::Value) -> Option<Vec<SpaceInfo>> {
    let v = unwrap_mcp_json(value);
    let arr = v.get("spaces").and_then(|v| v.as_array())
        .or_else(|| v.get("data").and_then(|v| v.as_array()))
        .or_else(|| v.as_array())
        .cloned()?;
    Some(arr.into_iter().map(|s| {
        if let Some(name) = s.as_str() {
            return SpaceInfo { uuid: Some(name.to_string()), name: Some(name.to_string()) };
        }
        SpaceInfo {
            uuid: s.get("uuid").and_then(|v| v.as_str())
                .or_else(|| s.get("spaceId").and_then(|v| v.as_str()))
                .or_else(|| s.get("id").and_then(|v| v.as_str()))
                .map(|s| s.to_string()),
            name: s.get("name").and_then(|v| v.as_str())
                .or_else(|| s.get("spaceName").and_then(|v| v.as_str()))
                .or_else(|| s.get("title").and_then(|v| v.as_str()))
                .map(|s| s.to_string()),
        }
    }).collect())
}

pub(super) fn extract_created_space_id(value: &serde_json::Value) -> Option<String> {
    let v = unwrap_mcp_json(value);
    v.get("uuid").and_then(|v| v.as_str())
        .or_else(|| v.get("id").and_then(|v| v.as_str()))
        .or_else(|| v.get("space").and_then(|s| s.get("uuid")).and_then(|v| v.as_str()))
        .map(|s| s.to_string())
}

pub(super) fn unwrap_mcp_json(value: &serde_json::Value) -> serde_json::Value {
    // Sometimes MCP content text contains JSON.
    let text = crate::services::mcp_client::extract_text_content(value);
    if let Ok(v) = serde_json::from_str::<serde_json::Value>(text.trim()) {
        return v;
    }
    value.clone()
}

pub(super) fn start_mcp_memory_search(query: String, project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (settings_path, mut settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => {
            chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured")));
            return;
        }
    };
    let server = mcp_server_from_settings(&settings);
    let configured = settings.mcp.tool_search.clone();
    status.set_label(&crate::i18n::t(lang, "chat-mcp-searching"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        let space_id = match ensure_mcp_space(&server, &settings_path, &mut settings).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let tool = match resolve_mcp_tool(&server, configured.as_deref(), &["search_memories", "search", "memory_search"]).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let mut args = serde_json::json!({"query": query, "limit": 5});
        if let Some(space_id) = space_id {
            args["spaceId"] = serde_json::json!(space_id);
        }
        let result = crate::services::mcp_client::call_tool(&server, &tool, args).await;
        match result {
            Ok(value) => {
                let text = format_mcp_search_result(&value);
                chat_done.append_message("mcp/memory", &text);
                super::chat::log_chat(&project, conversation.as_deref(), "assistant", "mcp_search", &text);
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => {
                chat_done.append_message("error", &err);
                status_done.set_label(&crate::i18n::t(lang, "common-error"));
            }
        }
    });
}

pub(super) fn start_mcp_memory_save(content: String, title: Option<String>, tags: Vec<String>, project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (settings_path, mut settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => {
            chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured")));
            return;
        }
    };
    let server = mcp_server_from_settings(&settings);
    let configured = settings.mcp.tool_save.clone();
    status.set_label(&crate::i18n::t(lang, "chat-mcp-saving"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        let space_id = match ensure_mcp_space(&server, &settings_path, &mut settings).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let tool = match resolve_mcp_tool(&server, configured.as_deref(), &["save_memory", "add_memory", "memory_add"]).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let mut args = serde_json::json!({"text": content, "content": content});
        if let Some(title) = title { args["title"] = serde_json::json!(title); }
        if !tags.is_empty() { args["tags"] = serde_json::json!(tags); }
        if let Some(space_id) = space_id {
            args["spaces"] = serde_json::json!([space_id]);
        }
        let result = crate::services::mcp_client::call_tool(&server, &tool, args).await;
        match result {
            Ok(value) => {
                let text = crate::services::mcp_client::extract_text_content(&value);
                let msg = if text.trim().is_empty() { "Saved.".to_string() } else { text };
                chat_done.append_message("mcp/memory", &msg);
                super::chat::log_chat(&project, conversation.as_deref(), "assistant", "mcp_save", &msg);
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => {
                chat_done.append_message("error", &err);
                status_done.set_label(&crate::i18n::t(lang, "common-error"));
            }
        }
    });
}

pub(super) async fn resolve_mcp_tool(server: &crate::services::mcp_client::McpServer, configured: Option<&str>, preferred: &[&str]) -> Result<String, String> {
    if let Some(name) = configured.map(str::trim).filter(|s| !s.is_empty()) {
        return Ok(name.to_string());
    }
    match crate::services::mcp_client::list_tools(server).await {
        Ok(tools) => crate::services::mcp_client::resolve_tool_name(&tools, None, preferred)
            .ok_or_else(|| format!("No matching MCP tool found. Available: {}", tools.iter().map(|t| t.name.as_str()).collect::<Vec<_>>().join(", "))),
        Err(_) => {
            // Fallback to first preferred name when list fails.
            preferred.first().map(|s| s.to_string()).ok_or_else(|| "No MCP tool configured".to_string())
        }
    }
}

pub(super) fn start_mcp_memory_read(id: String, project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (_settings_path, settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => { chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured"))); return; }
    };
    let server = mcp_server_from_settings(&settings);
    status.set_label(&crate::i18n::t(lang, "chat-mcp-searching"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        let tool = match resolve_mcp_tool(&server, None, &["get_memory_by_id", "get_memory", "memory_get"]).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let result = crate::services::mcp_client::call_tool(&server, &tool, serde_json::json!({"id": id, "uuid": id})).await;
        match result {
            Ok(value) => {
                let text = crate::services::mcp_client::extract_text_content(&value);
                chat_done.append_message("mcp/memory", &text);
                super::chat::log_chat(&project, conversation.as_deref(), "assistant", "mcp_read", &text);
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); }
        }
    });
}

pub(super) fn start_mcp_memory_ask(question: String, project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (_settings_path, settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => { chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured"))); return; }
    };
    let server = mcp_server_from_settings(&settings);
    status.set_label(&crate::i18n::t(lang, "chat-mcp-searching"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        let tool = match resolve_mcp_tool(&server, None, &["ask_memories", "ask_memory", "memory_ask"]).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let result = crate::services::mcp_client::call_tool(&server, &tool, serde_json::json!({"question": question, "query": question})).await;
        match result {
            Ok(value) => {
                let text = crate::services::mcp_client::extract_text_content(&value);
                chat_done.append_message("mcp/memory", &text);
                super::chat::log_chat(&project, conversation.as_deref(), "assistant", "mcp_ask", &text);
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); }
        }
    });
}

pub(super) fn start_mcp_memory_spaces(project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (_settings_path, settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => { chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured"))); return; }
    };
    let server = mcp_server_from_settings(&settings);
    status.set_label(&crate::i18n::t(lang, "chat-mcp-searching"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        let tool = match resolve_mcp_tool(&server, None, &["list_spaces", "spaces_list"]).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let result = crate::services::mcp_client::call_tool(&server, &tool, serde_json::json!({})).await;
        match result {
            Ok(value) => {
                let text = format_spaces_result(&value);
                chat_done.append_message("mcp/memory", &text);
                super::chat::log_chat(&project, conversation.as_deref(), "assistant", "mcp_spaces", &text);
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); }
        }
    });
}

pub(super) fn format_spaces_result(value: &serde_json::Value) -> String {
    let v = unwrap_mcp_json(value);
    let arr = v.get("spaces").and_then(|v| v.as_array())
        .or_else(|| v.get("data").and_then(|v| v.as_array()))
        .or_else(|| v.as_array())
        .cloned();
    if let Some(arr) = arr {
        if arr.is_empty() { return "No spaces.".to_string(); }
        let mut out = String::new();
        for s in arr {
            let name = s.get("name").and_then(|v| v.as_str()).or_else(|| s.get("spaceName").and_then(|v| v.as_str())).unwrap_or("(unnamed)");
            let id = s.get("uuid").and_then(|v| v.as_str()).or_else(|| s.get("id").and_then(|v| v.as_str())).unwrap_or("");
            if id.is_empty() { out.push_str(&format!("- {name}\n")); }
            else { out.push_str(&format!("- {name} ({id})\n")); }
        }
        return out.trim_end().to_string();
    }
    crate::services::mcp_client::extract_text_content(value)
}

pub(super) fn start_mcp_memory_tools(project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (_settings_path, settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => {
            chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured")));
            return;
        }
    };
    let server = mcp_server_from_settings(&settings);
    status.set_label(&crate::i18n::t(lang, "chat-mcp-searching"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        match crate::services::mcp_client::list_tools(&server).await {
            Ok(tools) => {
                let mut out = String::new();
                for t in &tools {
                    out.push_str(&format!("- {}{}\n", t.name, if t.description.is_empty() { String::new() } else { format!(": {}", t.description) }));
                }
                if out.is_empty() { out = "No tools.".to_string(); }
                chat_done.append_message("mcp/tools", out.trim_end());
                super::chat::log_chat(&project, conversation.as_deref(), "assistant", "mcp_tools", out.trim_end());
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => {
                chat_done.append_message("error", &err);
                status_done.set_label(&crate::i18n::t(lang, "common-error"));
            }
        }
    });
}

pub(super) fn format_mcp_search_result(value: &serde_json::Value) -> String {
    // Prefer readable text content from MCP.
    let text = crate::services::mcp_client::extract_text_content(value);
    if !text.trim().is_empty() && text.trim() != "null" {
        // If it's JSON with results array, render a compact summary.
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(&text) {
            if let Some(results) = v.get("results").and_then(|r| r.as_array()) {
                return format_search_results(results, ignored_fields(&v));
            }
        }
        if let Some(results) = value.get("results").and_then(|r| r.as_array()) {
            return format_search_results(results, ignored_fields(value));
        }
        return text;
    }
    if let Some(results) = value.get("results").and_then(|r| r.as_array()) {
        return format_search_results(results, ignored_fields(value));
    }
    serde_json::to_string_pretty(value).unwrap_or_else(|_| value.to_string())
}

pub(super) fn ignored_fields(v: &serde_json::Value) -> Vec<String> {
    v.get("ignoredFields")
        .and_then(|v| v.as_array())
        .map(|arr| arr.iter().filter_map(|v| v.as_str().map(|s| s.to_string())).collect())
        .unwrap_or_default()
}

pub(super) fn format_search_results(results: &[serde_json::Value], ignored: Vec<String>) -> String {
    let mut out = String::new();
    if !ignored.is_empty() {
        out.push_str(&format!("Warning: ignored fields: {}\n\n", ignored.join(", ")));
    }
    if results.is_empty() {
        out.push_str("No results.");
        return out;
    }
    for (i, r) in results.iter().take(10).enumerate() {
        let title = r.get("title").and_then(|v| v.as_str()).unwrap_or("(untitled)");
        let url = r.get("url").and_then(|v| v.as_str()).unwrap_or("");
        let snippet = r.get("content").and_then(|v| v.as_str())
            .or_else(|| r.get("description").and_then(|v| v.as_str()))
            .unwrap_or("");
        let snippet: String = snippet.chars().take(180).collect();
        out.push_str(&format!("{}. {}", i + 1, title));
        if !url.is_empty() { out.push_str(&format!("\n   {url}")); }
        if !snippet.trim().is_empty() { out.push_str(&format!("\n   {}", snippet.trim())); }
        out.push('\n');
    }
    out.trim_end().to_string()
}

