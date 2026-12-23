use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RouterDraftSummary {
    pub name: String,
    pub path: PathBuf,
    pub source: String, // repo | ui
}

#[derive(Debug, Clone, Default)]
pub struct TierForm {
    pub id: String,    // e.g. tier0
    pub label: String, // e.g. free
    pub rpm: String,
    pub rpd: String,
    pub tpm: String,
    pub tpd: String,
    pub account_regions: String,
    pub service_regions: String,
    pub data_regions: String,
    pub concurrency: String,
    pub neurons_per_day: String,
    pub neurons_reset_utc: String,
    pub model_concurrency: String,
}

#[derive(Debug, Clone, Default)]
pub struct RouterForm {
    pub id: String,
    pub name: String,
    pub base_url: String,
    pub openai_base_url: String,
    pub native_base_url: String,
    pub auth_notes: String,
    pub auth_method: String,
    pub country: String,
    pub region: String,
    pub api_key_env: String,
    pub api_key_optional: bool,
    pub timeout: String,
    pub tier: String,
    pub model: String,
    pub models: String, // one per line
    pub models_addr: String,
    pub model_switching: bool,
    pub error_template: String,
    pub local_engine: bool,
    pub num_ctx: String,
    pub tiers: Vec<TierForm>,
    pub research_status: String,
    pub checked_on: String,
    pub notes: String,
    pub sources: String, // one per line
}

/// Suggest a portable environment-variable name, preferring the stable provider ID.
pub fn suggest_api_key_env(id: &str, name: &str) -> Option<String> {
    let source = if id.trim().is_empty() { name.trim() } else { id.trim() };
    let mut prefix = String::new();
    for ch in source.chars() {
        if ch.is_ascii_alphanumeric() {
            prefix.push(ch.to_ascii_uppercase());
        } else if !prefix.is_empty() && !prefix.ends_with('_') {
            prefix.push('_');
        }
    }
    let mut prefix = prefix.trim_end_matches('_').to_owned();
    if prefix.is_empty() {
        return None;
    }
    if prefix.starts_with(|ch: char| ch.is_ascii_digit()) {
        prefix.insert(0, '_');
    }
    Some(format!("{prefix}_API_KEY"))
}

pub fn repo_routers_dir(repo_root: &Path) -> PathBuf {
    repo_root.join("routers")
}

pub fn ui_drafts_dir() -> Option<PathBuf> {
    dirs::config_dir().map(|p| p.join("forgepath").join("ui").join("gtk4").join("routers"))
}

fn find_routers_upwards(start: &Path) -> Option<PathBuf> {
    let mut cur = Some(start);
    while let Some(dir) = cur {
        let candidate = dir.join("routers");
        if candidate.is_dir() {
            return Some(candidate);
        }
        cur = dir.parent();
    }
    None
}

pub fn list_drafts(repo_root: &Path) -> Vec<RouterDraftSummary> {
    let mut out = Vec::new();
    let mut seen = std::collections::HashSet::new();
    let mut add_dir = |dir: PathBuf, source: &str| {
        for mut entry in list_directory(&dir).unwrap_or_default() {
            let key = entry.path.canonicalize().unwrap_or_else(|_| entry.path.clone());
            if seen.insert(key) {
                entry.source = source.to_owned();
                out.push(entry);
            }
        }
    };

    add_dir(repo_routers_dir(repo_root), "repo");
    if let Ok(cwd) = std::env::current_dir() {
        add_dir(repo_routers_dir(&cwd), "cwd");
        if let Some(found) = find_routers_upwards(&cwd) {
            add_dir(found, "cwd");
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            if let Some(found) = find_routers_upwards(dir) {
                add_dir(found, "cwd");
            }
        }
    }
    if let Some(ui) = ui_drafts_dir() {
        add_dir(ui, "ui");
    }
    out.sort_by(|a, b| a.name.cmp(&b.name).then(a.source.cmp(&b.source)));
    out
}

/// Resolve one catalog directory, without mixing in user drafts.
pub fn catalog_directory(repo_root: &Path) -> PathBuf {
    let repo = repo_routers_dir(repo_root);
    if repo.is_dir() {
        return repo;
    }
    std::env::current_dir().ok().and_then(|cwd| find_routers_upwards(&cwd))
        .or_else(|| std::env::current_exe().ok().and_then(|exe| {
            exe.parent().and_then(find_routers_upwards)
        }))
        .unwrap_or(repo)
}

/// List only files from the explicitly selected source directory.
pub fn list_directory(dir: &Path) -> std::io::Result<Vec<RouterDraftSummary>> {
    let mut entries = list_direct_files(dir)?;
    let local = dir.join("local");
    if local.is_dir() {
        entries.extend(list_direct_files(&local)?);
    }
    entries.sort_by(|a, b| a.name.cmp(&b.name));
    Ok(entries)
}

fn list_direct_files(dir: &Path) -> std::io::Result<Vec<RouterDraftSummary>> {
    let mut out = Vec::new();
    let entries = match fs::read_dir(dir) {
        Ok(entries) => entries,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(out),
        Err(error) => return Err(error),
    };
    for entry in entries {
        let path = entry?.path();
        if !path.is_file() || path.extension().and_then(|s| s.to_str()) != Some("toml") {
            continue;
        }
        let name = path.file_name().and_then(|s| s.to_str()).unwrap_or_default().to_owned();
        out.push(RouterDraftSummary { name, path, source: String::new() });
    }
    out.sort_by(|a, b| a.name.cmp(&b.name));
    Ok(out)
}

pub fn load_form(path: &Path) -> Result<(RouterForm, toml::Value), String> {
    let raw = fs::read_to_string(path).map_err(|e| e.to_string())?;
    let value: toml::Value = toml::from_str(&raw).map_err(|e| e.to_string())?;
    let form = load_form_from_value(&value)?;
    Ok((form, value))
}

fn load_tiers(provider: Option<&toml::value::Table>) -> Vec<TierForm> {
    let mut ids: Vec<String> = Vec::new();
    if let Some(tiers) = provider.and_then(|p| p.get("tiers")).and_then(|v| v.as_table()) {
        for k in tiers.keys() { ids.push(k.clone()); }
    }
    if let Some(p) = provider {
        for k in p.keys() {
            if k.strip_prefix("tier").is_some_and(|suffix| !suffix.is_empty() && suffix.chars().all(|c| c.is_ascii_digit())) && !ids.contains(k) {
                ids.push(k.clone());
            }
        }
    }
    ids.sort();
    ids.dedup();
    ids.into_iter().map(|id| {
        let label = provider.and_then(|p| p.get("tiers")).and_then(|v| v.as_table()).and_then(|t| t.get(&id)).and_then(|v| v.as_str()).unwrap_or_default().to_string();
        let tier = provider.and_then(|p| p.get(&id)).and_then(toml::Value::as_table);
        let limits = tier.and_then(|t| t.get("limits")).and_then(toml::Value::as_table);
        let model_concurrency = tier.and_then(|t| t.get("model_limits"))
            .and_then(toml::Value::as_table).into_iter().flatten()
            .filter_map(|(model, limits)| {
                let cap = limits.get("concurrency")?.as_integer()?;
                Some(format!("{model} = {cap}"))
            }).collect::<Vec<_>>().join("\n");
        let get = |k: &str| limits.and_then(|t| t.get(k)).map(value_to_string).unwrap_or_default();
        TierForm { id, label, rpm: get("rpm"), rpd: get("rpd"), tpm: get("tpm"), tpd: get("tpd"),
            account_regions: get_str(tier, "account_regions"),
            service_regions: get_str(tier, "service_regions"),
            data_regions: get_str(tier, "data_regions"),
            neurons_reset_utc: get_str(tier, "neurons_reset_utc"),
            concurrency: get("concurrency"),
            neurons_per_day: get("neurons_per_day"),
            model_concurrency,
        }
    }).collect()
}

pub fn error_template_reference(value: &toml::Value) -> Option<&str> {
    value.get("template_selection").and_then(|table| table.get("error_template"))
        .or_else(|| value.get("error_template")).and_then(toml::Value::as_str)
}

pub fn format_provider_toml(value: &toml::Value) -> Result<String, toml::ser::Error> {
    let mut body = value.clone();
    let selection = body.as_table_mut().and_then(|table| table.remove("template_selection"));
    let mut text = toml::to_string_pretty(&body)?;
    if let Some(selection) = selection {
        if !text.is_empty() {
            text.push('\n');
        }
        let section = toml::Table::from_iter([("template_selection".to_owned(), selection)]);
        text.push_str(&toml::to_string_pretty(&section)?);
    }
    Ok(text)
}

pub fn load_form_from_value(value: &toml::Value) -> Result<RouterForm, String> {
    let provider = value.get("provider").and_then(|v| v.as_table());
    let research = value.get("research").and_then(|v| v.as_table());
    let form = RouterForm {
        id: get_str(provider, "id"),
        name: get_str(provider, "name"),
        base_url: get_str(provider, "base_url"),
        openai_base_url: get_str(provider, "openai_base_url"),
        native_base_url: get_str(provider, "native_base_url"),
        auth_notes: get_str(provider, "auth_notes"),
        auth_method: provider.and_then(|table| table.get("auth"))
            .and_then(toml::Value::as_table)
            .map(|auth| {
                let header = get_str(Some(auth), "header");
                let scheme = get_str(Some(auth), "scheme");
                match (header.to_ascii_lowercase().as_str(), scheme.to_ascii_lowercase().as_str()) {
                    ("authorization" | "", "bearer") => "bearer",
                    ("x-api-key", "") => "x-api-key",
                    ("api_key", "") => "api_key",
                    ("authorization" | "", "none") => "none",
                    _ => "custom",
                }.to_owned()
            }).unwrap_or_default(),
        country: get_str(provider, "country"),
        region: get_str(provider, "region"),
        api_key_env: get_str(provider, "api_key_env"),
        api_key_optional: provider.and_then(|t| t.get("api_key_optional")).and_then(toml::Value::as_bool).unwrap_or_default(),
        timeout: provider.and_then(|t| t.get("timeout")).map(value_to_string).unwrap_or_default(),
        tier: get_str(provider, "tier"),
        model: get_str(provider, "model"),
        models: provider
            .and_then(|t| t.get("models"))
            .and_then(|v| v.as_array())
            .map(|a| a.iter().filter_map(|v| v.as_str().map(str::to_string)).collect::<Vec<_>>().join("\n"))
            .unwrap_or_default(),
        models_addr: get_str(provider, "models_addr"),
        error_template: error_template_reference(value).unwrap_or_default().to_owned(),
        model_switching: provider.and_then(|table| table.get("model_switching"))
            .and_then(toml::Value::as_bool).unwrap_or_default(),
        local_engine: provider.and_then(|table| table.get("local_engine"))
            .and_then(toml::Value::as_bool)
            .unwrap_or_else(|| provider.and_then(|t| t.get("num_ctx")).is_some()),
        num_ctx: provider.and_then(|t| t.get("num_ctx")).map(value_to_string).unwrap_or_default(),
        tiers: load_tiers(provider),
        research_status: get_str(research, "status"),
        checked_on: get_str(research, "checked_on"),
        notes: get_str(research, "notes"),
        sources: research
            .and_then(|t| t.get("sources"))
            .and_then(|v| v.as_array())
            .map(|a| a.iter().filter_map(|v| v.as_str().map(str::to_string)).collect::<Vec<_>>().join("\n"))
            .unwrap_or_default(),
    };
    Ok(form)
}

fn get_str(table: Option<&toml::value::Table>, key: &str) -> String {
    table.and_then(|t| t.get(key)).and_then(|v| v.as_str()).unwrap_or_default().to_string()
}

fn value_to_string(v: &toml::Value) -> String {
    match v {
        toml::Value::String(s) => s.clone(),
        toml::Value::Integer(i) => i.to_string(),
        toml::Value::Float(f) => f.to_string(),
        toml::Value::Boolean(b) => b.to_string(),
        _ => String::new(),
    }
}

pub fn apply_form(mut value: toml::Value, form: &RouterForm) -> Result<toml::Value, String> {
    if !value.is_table() { value = toml::Value::Table(Default::default()); }
    let root = value.as_table_mut().ok_or("root not table")?;
    root.insert("schema_version".into(), toml::Value::Integer(1));
    root.remove("error_template");
    if !form.error_template.trim().is_empty() || root.contains_key("template_selection") {
        let selection = root.entry("template_selection")
            .or_insert_with(|| toml::Value::Table(Default::default()));
        let selection = selection.as_table_mut().ok_or("template_selection must be a table")?;
        set_optional_str(selection, "error_template", &form.error_template);
        if selection.is_empty() {
            root.remove("template_selection");
        }
    }

    let provider = root.entry("provider").or_insert_with(|| toml::Value::Table(Default::default()));
    let provider = provider.as_table_mut().ok_or("provider not table")?;
    set_str(provider, "id", &form.id);
    set_str(provider, "name", &form.name);
    set_str(provider, "base_url", &form.base_url);
    set_optional_str(provider, "openai_base_url", &form.openai_base_url);
    set_optional_str(provider, "native_base_url", &form.native_base_url);
    set_optional_str(provider, "auth_notes", &form.auth_notes);
    let method = match form.auth_method.as_str() {
        "bearer" => Some(("Authorization", "Bearer")),
        "x-api-key" => Some(("X-API-Key", "")),
        "api_key" => Some(("api_key", "")),
        "none" => Some(("Authorization", "none")),
        _ => None,
    };
    if let Some((header, scheme)) = method {
        let auth = provider.entry("auth").or_insert_with(|| toml::Value::Table(Default::default()))
            .as_table_mut().ok_or("provider.auth must be a table")?;
        set_str(auth, "header", header);
        set_optional_str(auth, "scheme", scheme);
    } else if form.auth_method.is_empty() {
        provider.remove("auth");
    }
    set_optional_str(provider, "country", &form.country);
    set_optional_str(provider, "region", &form.region);
    set_str(provider, "api_key_env", &form.api_key_env);
    if form.api_key_optional || provider.contains_key("api_key_optional") {
        provider.insert("api_key_optional".into(), toml::Value::Boolean(form.api_key_optional));
    }
    if let Some(timeout) = parse_optional_int(&form.timeout)? {
        provider.insert("timeout".into(), toml::Value::Integer(timeout));
    } else {
        provider.remove("timeout");
    }
    set_optional_str(provider, "tier", &form.tier);
    set_optional_str(provider, "model", &form.model);
    set_optional_str(provider, "models_addr", &form.models_addr);
    if form.model_switching || provider.contains_key("model_switching") {
        provider.insert("model_switching".into(), toml::Value::Boolean(form.model_switching));
    }
    let models: Vec<toml::Value> = form.models.lines().map(str::trim).filter(|s| !s.is_empty()).map(|s| toml::Value::String(s.to_string())).collect();
    if models.is_empty() {
        provider.remove("models");
    } else {
        provider.insert("models".into(), toml::Value::Array(models));
    }
    if form.local_engine {
        provider.insert("local_engine".into(), toml::Value::Boolean(true));
    } else {
        provider.remove("local_engine");
    }
    if let Some(num_ctx) = parse_optional_int(&form.num_ctx)? {
        provider.insert("num_ctx".into(), toml::Value::Integer(num_ctx));
    } else {
        provider.remove("num_ctx");
    }

    // Limits: write into provider.tier0.limits when values provided; preserve existing nested structure.
    apply_limits(provider, form)?;

    let research = root.entry("research").or_insert_with(|| toml::Value::Table(Default::default()));
    let research = research.as_table_mut().ok_or("research not table")?;
    set_str(research, "status", &form.research_status);
    set_str(research, "checked_on", &form.checked_on);
    set_str(research, "notes", &form.notes);
    let sources = form.sources.lines().map(str::trim).filter(|s| !s.is_empty()).map(|s| toml::Value::String(s.to_string())).collect();
    research.insert("sources".into(), toml::Value::Array(sources));
    Ok(value)
}

fn set_str(table: &mut toml::value::Table, key: &str, val: &str) {
    table.insert(key.into(), toml::Value::String(val.trim().to_string()));
}

fn set_optional_str(table: &mut toml::value::Table, key: &str, val: &str) {
    let t = val.trim();
    if t.is_empty() {
        table.remove(key);
    } else {
        table.insert(key.into(), toml::Value::String(t.to_string()));
    }
}

fn tier_has_content(t: &TierForm) -> bool {
    !t.label.trim().is_empty() || !t.rpm.trim().is_empty() || !t.rpd.trim().is_empty() || !t.tpm.trim().is_empty() || !t.tpd.trim().is_empty()
        || [&t.account_regions, &t.service_regions, &t.data_regions, &t.concurrency, &t.neurons_per_day, &t.neurons_reset_utc, &t.model_concurrency].iter().any(|value| !value.trim().is_empty())
}

fn apply_limits(provider: &mut toml::value::Table, form: &RouterForm) -> Result<(), String> {
    let tiers: Vec<&TierForm> = form.tiers.iter().filter(|t| !t.id.trim().is_empty()).collect();
    if tiers.is_empty() {
        return Ok(());
    }

    let tiers_map = provider.entry("tiers").or_insert_with(|| toml::Value::Table(Default::default()));
    let tiers_map = tiers_map.as_table_mut().ok_or("provider.tiers not table")?;
    for t in &tiers {
        if tier_has_content(t) || tiers_map.contains_key(t.id.trim()) {
            tiers_map.insert(t.id.trim().to_string(), toml::Value::String(t.label.trim().to_string()));
        }
    }

    for t in &tiers {
        let id = t.id.trim();
        let existing = provider.get(id).is_some();
        if !tier_has_content(t) && !existing {
            continue;
        }
        let tier = provider.entry(id.to_string()).or_insert_with(|| toml::Value::Table(Default::default()));
        let tier = tier.as_table_mut().ok_or("provider.<tier> not table")?;
        let limits = tier.entry("limits").or_insert_with(|| toml::Value::Table(Default::default()));
        let limits = limits.as_table_mut().ok_or("provider.<tier>.limits not table")?;
        for (k, v) in [("rpm", &t.rpm), ("rpd", &t.rpd), ("tpm", &t.tpm), ("tpd", &t.tpd)] {
            if let Some(n) = parse_optional_int(v)? { limits.insert(k.into(), toml::Value::Integer(n)); }
            else { limits.remove(k); }
        }
        for (key, value) in [("concurrency", &t.concurrency), ("neurons_per_day", &t.neurons_per_day)] {
            match parse_optional_int(value)? {
                Some(limit) if limit > 0 => { limits.insert(key.into(), toml::Value::Integer(limit)); }
                Some(_) => return Err(format!("{id}.limits.{key}: expected a positive integer")),
                None => { limits.remove(key); }
            }
        }
        for (key, value) in [
            ("account_regions", &t.account_regions),
            ("service_regions", &t.service_regions),
            ("data_regions", &t.data_regions),
            ("neurons_reset_utc", &t.neurons_reset_utc),
        ] {
            set_optional_str(tier, key, value);
        }
        apply_model_concurrency(tier, &t.model_concurrency)?;
    }
    Ok(())
}

fn apply_model_concurrency(tier: &mut toml::Table, input: &str) -> Result<(), String> {
    if input.trim().is_empty() && !tier.contains_key("model_limits") {
        return Ok(());
    }
    let models = tier.entry("model_limits").or_insert_with(|| toml::Value::Table(Default::default()))
        .as_table_mut().ok_or("model_limits must be a table")?;
    for limits in models.iter_mut().filter_map(|(_, limits)| limits.as_table_mut()) {
        limits.remove("concurrency");
    }
    let mut seen = std::collections::BTreeSet::new();
    for line in input.lines().map(str::trim).filter(|line| !line.is_empty()) {
        let (model, limit) = line.rsplit_once('=').ok_or("Expected model = concurrency")?;
        let model = model.trim();
        let limit = parse_optional_int(limit)?.filter(|limit| *limit > 0)
            .ok_or("Model concurrency must be a positive integer")?;
        if model.is_empty() || !seen.insert(model) {
            return Err("Model concurrency requires unique, non-empty model IDs".into());
        }
        let limits = models.entry(model).or_insert_with(|| toml::Value::Table(Default::default()))
            .as_table_mut().ok_or("Model limits must be a table")?;
        limits.insert("concurrency".into(), toml::Value::Integer(limit));
    }
    Ok(())
}

fn parse_optional_int(s: &str) -> Result<Option<i64>, String> {
    let t = s.trim();
    if t.is_empty() { return Ok(None); }
    t.parse::<i64>().map(Some).map_err(|_| format!("numero ei kelpaa: {t}"))
}

pub fn validate_value(value: &toml::Value) -> Vec<String> {
    let mut problems = Vec::new();
    let Some(root) = value.as_table() else { problems.push("root ei ole taulu".into()); return problems; };
    match root.get("schema_version") {
        Some(toml::Value::Integer(1)) => {}
        _ => problems.push("schema_version must be 1".into()),
    }
    let Some(provider) = root.get("provider").and_then(|v| v.as_table()) else {
        problems.push("Missing provider table".into());
        return problems;
    };
    for key in ["id", "name", "base_url", "api_key_env"] {
        let v = provider.get(key).and_then(|v| v.as_str()).unwrap_or("");
        if v.trim().is_empty() { problems.push(format!("Missing provider.{key}")); }
    }
    // A catalog template can declare several account tiers without selecting one.
    if provider.get("tier").is_some_and(|tier| !tier.is_str()) {
        problems.push("provider.tier must be text when specified".into());
    }
    match provider.get("timeout") {
        Some(toml::Value::Integer(i)) if *i > 0 => {}
        Some(toml::Value::Integer(_)) => problems.push("provider.timeout must be positive".into()),
        Some(_) => problems.push("provider.timeout must be a number".into()),
        None => {} // optional
    }
    match provider.get("num_ctx") {
        Some(toml::Value::Integer(i)) if *i > 0 => {}
        Some(toml::Value::Integer(_)) => problems.push("provider.num_ctx must be positive".into()),
        Some(_) => problems.push("provider.num_ctx must be a number".into()),
        None => {} // optional
    }

    let Some(research) = root.get("research").and_then(|v| v.as_table()) else {
        problems.push("Missing research table".into());
        return problems;
    };
    for key in ["status", "checked_on", "notes"] {
        if research.get(key).is_none() { problems.push(format!("Missing research.{key}")); }
    }
    match research.get("sources") {
        Some(toml::Value::Array(_)) => {}
        _ => problems.push("research.sources must be a list".into()),
    }

    // No empty numbers in known numeric fields (scan recursively)
    scan_empty_numbers(value, "".into(), &mut problems);
    problems
}

fn scan_empty_numbers(v: &toml::Value, path: String, problems: &mut Vec<String>) {
    match v {
        toml::Value::Table(t) => {
            for (k, val) in t {
                let p = if path.is_empty() { k.clone() } else { format!("{path}.{k}") };
                scan_empty_numbers(val, p, problems);
            }
        }
        toml::Value::Array(a) => {
            for (i, val) in a.iter().enumerate() {
                scan_empty_numbers(val, format!("{path}[{i}]"), problems);
            }
        }
        toml::Value::String(s) => {
            // flag strings that look like numbers left empty accidentally in form? no
            let _ = s;
        }
        _ => {}
    }
    // Note: invalid TOML like `rpd =` would fail parse before this. We guard here for
    // explicit bad string-number placeholders in known numeric keys.
    if let Some(t) = v.as_table() {
        for (k, val) in t {
            let p = if path.is_empty() { k.clone() } else { format!("{path}.{k}") };
            if is_numeric_key(k) {
                match val {
                    toml::Value::String(s) if s.trim().is_empty() => problems.push(format!("{p}: empty numeric value")),
                    toml::Value::String(s) if s.trim().parse::<f64>().is_err() => problems.push(format!("{p}: numero ei kelpaa")),
                    _ => {}
                }
            }
        }
    }
}

fn is_numeric_key(key: &str) -> bool {
    matches!(key, "timeout" | "num_ctx" | "rpm" | "rpd" | "tpm" | "tpd" | "cooldown_seconds" | "max_retries_per_model" | "cap_hours" | "default_hours" | "quarantine_hours" | "base_max_seconds")
}

pub fn save_provider_to_directory(
    dir: &Path,
    value: &toml::Value,
    snapshot: Option<(&Path, &toml::Value)>,
) -> Result<PathBuf, String> {
    let provider = value.get("provider").and_then(toml::Value::as_table);
    let id = get_str(provider, "id");
    let name = id.trim().replace('/', "-");
    let name = if name.is_empty() { "draft" } else { &name };
    if snapshot.is_some_and(|(path, _)| {
        !path.parent().is_some_and(|parent| {
            [dir.to_owned(), dir.join("local")].iter().any(|dir| {
            parent == dir || parent.canonicalize().ok()
                .zip(dir.canonicalize().ok())
                .is_some_and(|(parent, dir)| parent == dir)
            })
        })
    }) {
        return Err("The open provider belongs to another directory. Open a provider from the selected list before saving.".into());
    }
    let file = snapshot.map(|(path, _)| path.to_owned())
        .unwrap_or_else(|| dir.join(format!("{name}.toml")));
    fs::create_dir_all(dir).map_err(|error| error.to_string())?;
    let body = format_provider_toml(value).map_err(|e| e.to_string())?;
    write_ui_draft(&file, &body, snapshot)?;
    Ok(file)
}

fn write_ui_draft(
    file: &Path,
    body: &str,
    snapshot: Option<(&Path, &toml::Value)>,
) -> Result<(), String> {
    use std::io::Write;

    let conflict = || "A newer or unopened copy exists. Reopen your saved provider before saving.".to_string();
    if let Some((opened, original)) = snapshot {
        if opened == file {
            if fs::symlink_metadata(file).map_err(|error| error.to_string())?.file_type().is_symlink() {
                return Err("Cannot overwrite a symbolic link. Open the original provider file instead.".into());
            }
            let (_, current) = load_form(file).map_err(|_| conflict())?;
            if &current != original {
                return Err(conflict());
            }
            return fs::write(file, body).map_err(|error| error.to_string());
        }
    }

    let mut target = fs::OpenOptions::new().write(true).create_new(true).open(file)
        .map_err(|error| {
            if error.kind() == std::io::ErrorKind::AlreadyExists {
                conflict()
            } else {
                error.to_string()
            }
        })?;
    target.write_all(body.as_bytes()).map_err(|error| error.to_string())
}

fn sanitize_name(s: &str) -> String {
    let mut out = String::new();
    for c in s.chars() {
        if c.is_ascii_alphanumeric() || c == '-' || c == '_' || c == '.' {
            out.push(c);
        } else {
            out.push('-');
        }
    }
    let out = out.trim_matches('-').to_string();
    if out.is_empty() { "model".to_string() } else { out }
}

fn table_get_i64(t: &toml::value::Table, key: &str) -> Option<i64> {
    t.get(key).and_then(|v| v.as_integer())
}

pub fn export_runtime_config_toml(value: &toml::Value) -> Result<String, String> {
    let root = value.as_table().ok_or("root ei ole taulu")?;
    let provider = root.get("provider").and_then(|v| v.as_table()).ok_or("Missing provider table")?;
    let id = get_str(Some(provider), "id");
    if id.trim().is_empty() { return Err("Missing provider.id".into()); }
    let base_url = get_str(Some(provider), "base_url");
    let api_key_env = get_str(Some(provider), "api_key_env");
    let tier = get_str(Some(provider), "tier");
    let timeout = provider.get("timeout").and_then(|v| v.as_integer()).unwrap_or(120);
    let default_model = get_str(Some(provider), "model");
    let models: Vec<String> = provider.get("models").and_then(|v| v.as_array())
        .map(|a| a.iter().filter_map(|v| v.as_str().map(|s| s.trim().to_string())).filter(|s| !s.is_empty()).collect())
        .unwrap_or_default();
    let models = if models.is_empty() && !default_model.trim().is_empty() { vec![default_model.clone()] } else { models };
    if models.is_empty() { return Err("Missing provider.models or provider.model".into()); }

    let mut out = String::new();
    out.push_str(&format!("# Runtime config snippet exported from router draft: {}\n", id));
    out.push_str("# Move manually into your Forgepath config. Review before use.\n\n");

    let mut endpoints: Vec<String> = Vec::new();
    for model in &models {
        let ep = format!("{}-{}", id, sanitize_name(model));
        endpoints.push(ep.clone());
        out.push_str(&format!("[providers.{}]\n", ep));
        out.push_str(&format!("base_url = {}\n", toml::Value::String(base_url.clone())));
        out.push_str(&format!("api_key_env = {}\n", toml::Value::String(api_key_env.clone())));
        if !tier.trim().is_empty() {
            out.push_str(&format!("tier = {}\n", toml::Value::String(tier.clone())));
        }
        out.push_str(&format!("model = {}\n", toml::Value::String(model.clone())));
        out.push_str(&format!("timeout = {}\n", timeout));
        out.push_str(&format!("error_policy = {}\n\n", toml::Value::String(id.clone())));
    }

    out.push_str(&format!("[router_templates.{}]\n", id));
    out.push_str("quota_tier = \"tier0\"\n");
    out.push_str(&format!("provider = {}\n", toml::Value::String(id.clone())));
    out.push_str("endpoints = [\n");
    for ep in &endpoints { out.push_str(&format!("  {},\n", toml::Value::String(ep.clone()))); }
    out.push_str("]\n");
    let default_template = if id.to_lowercase().contains("mistral") {
        "builtin:mistral"
    } else {
        "builtin:openai-compatible"
    };
    let error_template = error_template_reference(value)
        .filter(|reference| !reference.trim().is_empty())
        .unwrap_or(default_template);
    out.push_str(&format!(
        "error_template = {}\n",
        toml::Value::String(error_template.to_owned())
    ));
    out.push_str("# error_template_sha256 = \"<set if you pin the template>\"\n\n");

    // Quotas (best-effort from draft tier0 limits/model_limits)
    let tier0 = provider.get("tier0").and_then(|v| v.as_table());
    let limits = tier0.and_then(|t| t.get("limits")).and_then(|v| v.as_table());
    let model_limits = tier0.and_then(|t| t.get("model_limits")).and_then(|v| v.as_table());
    out.push_str(&format!("[router_templates.{}.quota]\n", id));
    out.push_str("default_tier = \"free\"\n\n");
    out.push_str(&format!("[router_templates.{}.quota.tiers.free]\n", id));
    if let Some(l) = limits {
        if let Some(v) = table_get_i64(l, "rpm") { out.push_str(&format!("rpm = {}\n", v)); }
        if let Some(v) = table_get_i64(l, "rpd") { out.push_str(&format!("rpd = {}\n", v)); }
        if let Some(v) = table_get_i64(l, "tpm") { out.push_str(&format!("tpm = {}\n", v)); }
        if let Some(v) = table_get_i64(l, "tpd") { out.push_str(&format!("tpd = {}\n", v)); }
    }
    out.push_str("\n");
    if let Some(ml) = model_limits {
        for (model_name, mv) in ml {
            let Some(mt) = mv.as_table() else { continue; };
            out.push_str(&format!("[router_templates.{}.quota.tiers.free.models.{}]\n", id, toml::Value::String(model_name.clone())));
            if let Some(v) = table_get_i64(mt, "rpm") { out.push_str(&format!("rpm = {}\n", v)); }
            if let Some(v) = table_get_i64(mt, "rpd") { out.push_str(&format!("rpd = {}\n", v)); }
            if let Some(v) = table_get_i64(mt, "tpm") { out.push_str(&format!("tpm = {}\n", v)); }
            if let Some(v) = table_get_i64(mt, "tpd") { out.push_str(&format!("tpd = {}\n", v)); }
            out.push_str("\n");
        }
    }

    Ok(out)
}

pub fn save_runtime_config_export(value: &toml::Value) -> Result<PathBuf, String> {
    let body = export_runtime_config_toml(value)?;
    let dir = ui_drafts_dir().ok_or("no config dir")?;
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let name = value
        .get("provider")
        .and_then(|p| p.get("id"))
        .and_then(|v| v.as_str())
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .unwrap_or("draft");
    let file = dir.join(format!("{}.runtime.toml", name.replace('/', "-")));
    fs::write(&file, body).map_err(|e| e.to_string())?;
    Ok(file)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn saving_refuses_unopened_and_changed_personal_copies() {
        let temp = tempfile::tempdir().unwrap();
        let file = temp.path().join("demo.toml");
        let original = "[provider]\nid = 'demo'\nname = 'Original'";
        let newer = "[provider]\nid = 'demo'\nname = 'Newer'";
        write_ui_draft(&file, original, None).unwrap();
        let (_, snapshot) = load_form(&file).unwrap();
        assert!(write_ui_draft(&file, newer, None).is_err());
        write_ui_draft(&file, newer, Some((&file, &snapshot))).unwrap();
        assert!(write_ui_draft(&file, original, Some((&file, &snapshot))).is_err());
        assert_eq!(fs::read_to_string(file).unwrap(), newer);
    }


    #[test]
    fn catalog_save_and_personal_export_use_separate_files() {
        let temp = tempfile::tempdir().unwrap();
        let catalog = temp.path().join("catalog");
        let own = temp.path().join("own");
        let original: toml::Value = "[provider]\nid = 'demo'\nname = 'Original'".parse().unwrap();
        let mut updated = original.clone();
        updated["provider"]["name"] = toml::Value::String("Updated".into());
        let catalog_file = save_provider_to_directory(&catalog, &original, None).unwrap();
        let personal_file = save_provider_to_directory(&own, &original, None).unwrap();

        save_provider_to_directory(&catalog, &updated, Some((&catalog_file, &original))).unwrap();
        assert_eq!(load_form(&catalog_file).unwrap().1, updated);
        assert_eq!(load_form(&personal_file).unwrap().1, original);
        assert!(save_provider_to_directory(&own, &updated, None).is_err());
        assert!(save_provider_to_directory(&own, &updated, Some((&catalog_file, &updated))).is_err());
        assert_eq!(load_form(&personal_file).unwrap().1, original);
        save_provider_to_directory(&own, &updated, Some((&personal_file, &original))).unwrap();
        assert_eq!(load_form(&personal_file).unwrap().1, updated);
    }

    #[test]
    fn runtime_export_preserves_the_cloudflare_error_template() {
        let profile: toml::Value =
            include_str!("../../../../../../routers/cloudflare.toml").parse().unwrap();
        let runtime: toml::Value = export_runtime_config_toml(&profile).unwrap().parse().unwrap();
        assert_eq!(
            runtime["router_templates"]["cloudflare"]["error_template"].as_str(),
            Some("builtin:cloudflare")
        );
    }

    #[test]
    fn catalog_limits_and_endpoints_round_trip() {
        let original: toml::Value = r#"
            error_template = "builtin:openai-compatible"
            [provider]
            openai_base_url = "https://example.com/accounts/{account_id}/v1"
            native_base_url = "https://example.com/native"
            country = "Yhdysvallat"
            region = "americas"
            [provider.tier0]
            account_regions = "Finland"
            service_regions = "Singapore"
            data_regions = "EU"
            neurons_reset_utc = "00:00"
            [provider.tier0.limits]
            concurrency = 10
            neurons_per_day = 10000
            [provider.tier0.model_limits."example/model"]
            concurrency = 500
            rpm = 30
        "#.parse().unwrap();
        let mut form = load_form_from_value(&original).unwrap();
        assert_eq!(form.tiers[0].model_concurrency, "example/model = 500");
        form.tiers[0].model_concurrency = "example/model = 2500".into();
        let saved = apply_form(original.clone(), &form).unwrap();
        assert!(saved.get("error_template").is_none());
        assert_eq!(error_template_reference(&saved), Some("builtin:openai-compatible"));
        let text = format_provider_toml(&saved).unwrap();
        assert!(text.trim_end().ends_with("[template_selection]\nerror_template = \"builtin:openai-compatible\""));
        assert_eq!(text.parse::<toml::Value>().unwrap(), saved);
        let before = original["provider"].as_table().unwrap();
        let after = saved["provider"].as_table().unwrap();
        for field in ["openai_base_url", "native_base_url", "country", "region"] {
            assert_eq!(after[field], before[field]);
        }
        let mut expected = before["tier0"].clone();
        expected["model_limits"]["example/model"]["concurrency"] = toml::Value::Integer(2500);
        assert_eq!(after["tier0"], expected);
    }

    #[test]
    fn selected_directory_does_not_mix_same_named_templates() {
        let temp = tempfile::tempdir().unwrap();
        let catalog = temp.path().join("routers");
        let own = temp.path().join("config/routers");
        fs::create_dir_all(&catalog).unwrap();
        fs::create_dir_all(&own).unwrap();
        for dir in [&catalog, &own] {
            fs::write(dir.join("demo.toml"), "").unwrap();
        }
        fs::write(own.join("private.toml"), "").unwrap();
        fs::write(catalog.join("README.md"), "").unwrap();
        fs::create_dir(catalog.join("folder.toml")).unwrap();
        let templates = list_directory(&catalog).unwrap();
        assert_eq!(templates.len(), 1);
        assert_eq!(templates[0].path, catalog.join("demo.toml"));
        let templates = list_directory(&own).unwrap();
        assert_eq!(templates.len(), 2);
        assert!(templates.iter().all(|entry| entry.path.parent() == Some(own.as_path())));
        assert!(list_directory(&temp.path().join("missing")).unwrap().is_empty());
        assert!(list_directory(&catalog.join("demo.toml")).is_err());
        assert_eq!(catalog_directory(temp.path()), catalog);
    }

    #[test]
    fn groq_template_validates_without_a_default_tier() {
        let mut value: toml::Value = include_str!("../../../../../../routers/groq.toml").parse().unwrap();
        value["provider"].as_table_mut().unwrap().remove("tier");
        let form = load_form_from_value(&value).unwrap();
        assert_eq!(form.id, "groq");
        assert!(form.tier.is_empty());
        let updated = apply_form(value, &form).unwrap();
        assert!(validate_value(&updated).is_empty());
    }

    #[test]
    fn default_tier_is_not_loaded_as_an_account_tier_table() {
        let value: toml::Value = include_str!("../../../../../../routers/groq.toml").parse().unwrap();
        let mut form = load_form_from_value(&value).unwrap();
        form.tier = "free".into();
        let updated = apply_form(value, &form).unwrap();
        let reloaded = load_form_from_value(&updated).unwrap();
        assert_eq!(reloaded.tiers.len(), 2);
        assert!(reloaded.tiers.iter().all(|tier| tier.id != "tier"));
        assert!(apply_form(updated, &reloaded).is_ok());
    }

    #[test]
    fn provider_name_does_not_replace_a_missing_identifier() {
        let value: toml::Value = include_str!("../../../../../../routers/groq.toml").parse().unwrap();
        let mut form = load_form_from_value(&value).unwrap();
        form.id.clear();
        let updated = apply_form(value, &form).unwrap();
        let errors = validate_value(&updated);
        assert_eq!(errors.len(), 1);
        assert!(errors[0].contains("provider.id"));
    }

    #[test]
    fn api_key_env_suggestions_are_portable_and_prefer_the_identifier() {
        for (id, name, expected) in [
            ("nvidia", "NVIDIA NIM", Some("NVIDIA_API_KEY")),
            ("my-provider", "Other", Some("MY_PROVIDER_API_KEY")),
            ("", " NVIDIA NIM ", Some("NVIDIA_NIM_API_KEY")),
            (" 123 / cloud ", "", Some("_123_CLOUD_API_KEY")),
            ("", "", None),
            ("---", "", None),
        ] {
            assert_eq!(suggest_api_key_env(id, name).as_deref(), expected);
        }
    }

    #[test]
    fn validate_accepts_minimal_draft() {
        let form = RouterForm {
            id: "demo".into(),
            name: "Demo".into(),
            base_url: "https://example.com/v1".into(),
            api_key_env: "DEMO_API_KEY".into(),
            api_key_optional: false,
            timeout: "120".into(),
            tier: "free".into(),
            model: "model-a".into(),
            models: "model-a\nmodel-b".into(),
            models_addr: "https://example.com/v1/models".into(),
            local_engine: false,
            num_ctx: "8192".into(),
            tiers: vec![TierForm { id: "tier0".into(), label: "free".into(), rpm: "60".into(), rpd: "1000".into(), tpm: "".into(), tpd: "".into(), ..TierForm::default() }],
            research_status: "draft".into(),
            checked_on: "".into(),
            notes: "".into(),
            sources: "https://example.com/docs".into(),
            ..RouterForm::default()
        };
        let value = apply_form(toml::Value::Table(Default::default()), &form).unwrap();
        let problems = validate_value(&value);
        assert!(problems.is_empty(), "{problems:?}");
    }

    #[test]
    fn validate_rejects_missing_required() {
        let form = RouterForm::default();
        let value = apply_form(toml::Value::Table(Default::default()), &form).unwrap();
        let problems = validate_value(&value);
        assert!(problems.iter().any(|p| p.contains("provider.id")));
    }
}
