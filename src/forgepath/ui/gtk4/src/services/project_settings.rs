use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

pub type ModelResponseTokens = BTreeMap<String, BTreeMap<String, BTreeMap<String, u32>>>;

pub type ProviderModelCandidates = BTreeMap<String, Vec<String>>;

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProjectUiSettings {
    #[serde(default, flatten)]
    pub extra: BTreeMap<String, toml::Value>,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub path: String,
    #[serde(default)]
    pub notes: String,
    /// Reference only; core config.toml is never written by UI.
    #[serde(default)]
    pub core_config_path: String,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub model_response_tokens: ModelResponseTokens,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub model_context_windows: BTreeMap<String, BTreeMap<String, u32>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub node_pool_selection: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub node_pool_roles: std::collections::BTreeMap<String, ProviderRole>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub node_pool_fallbacks: Vec<String>,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub routing_state_db: String,
    /// Optional path to GTK model-help SQLite DB (help.sql) for tag/latency-aware routing trial.
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub model_help_db: String,
    /// Enable soft routing signals from model_help_db.
    #[serde(default)]
    pub model_help_routing: bool,
    /// Comma/space separated private LAN IPs allowed for local model endpoints.
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub lan_allowlist: String,
    /// Core agent opt-ins written to generated Forgepath config.
    #[serde(default)]
    pub tool_loop_default: bool,
    #[serde(default)]
    pub hot_reload: bool,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub auto_sync_models: String, // off|suggest|apply
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_quota_attempts_per_account: Option<u32>,
    #[serde(default)]
    pub rate_limits_enabled: bool,

    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub prompt_guard_enabled: Option<bool>,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub prompt_guard_model_path: String,
    #[serde(default)]
    pub prompt_guard_filter_web: bool,

    // Security-sensitive core config (tools.exec / tools.git_write).
    #[serde(default)]
    pub run_shell_enabled: bool,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_mode: String, // allowlist
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_runner: String, // local|oci|bwrap
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_sandbox_profile: String, // off|ci|always
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_sandbox_runner: String, // bwrap|oci
    #[serde(default)]
    pub run_shell_timeout_max: u32,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_allowlist: String, // one command per line, argv space-separated
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_denylist: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_env_allowlist: String, // comma/space separated
    #[serde(default)]
    pub git_write_enabled: bool,
    #[serde(default = "default_true")]
    pub git_write_require_confirm: bool,
    #[serde(default)]
    pub git_write_require_clean_checkout: bool,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub git_write_protected_branches: String, // comma/space separated
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub oci_executable: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub oci_image: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub oci_network: String,
    #[serde(default)]
    pub oci_read_only_root: bool,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub bwrap_executable: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub bwrap_network: String,
    #[serde(default)]
    pub bwrap_read_only_root: bool,

    #[serde(default)]
    pub routing_graph: crate::domain::graph::Graph,

    #[serde(default = "default_true")]
    pub dry_run_default: bool,
    #[serde(default)]
    pub no_branch_default: bool,
    #[serde(default)]
    pub structure: super::settings::ScaffoldSettings,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub structure_folders: Vec<String>,
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub provider_addresses: std::collections::BTreeMap<String, ProviderAddress>,
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub provider_modes: std::collections::BTreeMap<String, ProviderMode>,
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub provider_roles: std::collections::BTreeMap<String, ProviderRole>,
    #[serde(default)]
    pub direct_provider: String,
    #[serde(default)]
    pub fallback_provider: String,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub backup_services: Vec<String>,
    /// Per-role backup provider order (planner/coder/reviewer/tester/security).
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub role_backup_services: std::collections::BTreeMap<String, Vec<String>>,
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub local_instances: std::collections::BTreeMap<String, LocalInstance>,
    /// Per-project model override for local connections, keyed by provider id.
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub provider_models: std::collections::BTreeMap<String, String>,
    /// Explicit candidates selected in cloud model help, in selection order.
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub provider_model_candidates: ProviderModelCandidates,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LocalInstance {
    pub engine: String,
    pub number: u32,
    pub address: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ProviderMode {
    Normal,
    Node,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum ProviderRole {
    #[default]
    Planner,
    Coder,
    Reviewer,
    Tester,
    Security,
}

impl ProviderRole {
    pub const ALL: [Self; 5] = [Self::Planner, Self::Coder, Self::Reviewer, Self::Tester, Self::Security];

    pub fn label(self) -> &'static str {
        match self {
            Self::Planner => "Planner",
            Self::Coder => "Coder",
            Self::Reviewer => "Reviewer",
            Self::Tester => "Tester",
            Self::Security => "Security",
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProviderAddress {
    #[serde(default)]
    pub resource_name: String,
    #[serde(default)]
    pub account_id: String,
    #[serde(default)]
    pub workspace_id: String,
    #[serde(default)]
    pub region: String,
}

#[derive(Debug, PartialEq, Eq)]
pub enum AddressError {
    Missing(&'static str),
    Invalid(&'static str),
    Unknown(String),
}

pub const ADDRESS_FIELDS: [&str; 4] = [
    "ui-project-address-resource",
    "ui-project-address-account",
    "ui-project-address-workspace",
    "ui-project-address-region",
];

fn address_field(placeholder: &str) -> Option<usize> {
    match placeholder {
        "resource_name" | "resource-name" => Some(0),
        "account_id" | "accountid" | "account-id" => Some(1),
        "workspace_id" | "workspaceid" | "workspace-id" => Some(2),
        "region" => Some(3),
        _ => None,
    }
}

pub fn required_address_fields(url: &str) -> [bool; 4] {
    let mut fields = [false; 4];
    for part in url.split('{').skip(1) {
        if let Some((placeholder, _)) = part.split_once('}') {
            if let Some(index) = address_field(placeholder) {
                fields[index] = true;
            }
        }
    }
    fields
}

pub fn resolve_provider_url(url: &str, values: Option<&ProviderAddress>) -> Result<String, AddressError> {
    let mut resolved = String::new();
    let mut rest = url;
    while let Some((before, after)) = rest.split_once('{') {
        resolved.push_str(before);
        let (placeholder, next) = after.split_once('}')
            .ok_or_else(|| AddressError::Unknown(after.to_owned()))?;
        let index = address_field(placeholder)
            .ok_or_else(|| AddressError::Unknown(placeholder.to_owned()))?;
        let field = ADDRESS_FIELDS[index];
        let value = values.map(|v| [
            v.resource_name.as_str(), v.account_id.as_str(), v.workspace_id.as_str(), v.region.as_str(),
        ][index]);
        let value = value.map(str::trim).filter(|v| !v.is_empty()).ok_or(AddressError::Missing(field))?;
        if matches!(value, "." | "..")
            || !value.bytes().all(|ch| ch.is_ascii_alphanumeric() || matches!(ch, b'-' | b'_' | b'.' | b'~'))
        {
            return Err(AddressError::Invalid(field));
        }
        resolved.push_str(value);
        rest = next;
    }
    resolved.push_str(rest);
    Ok(resolved)
}

fn default_true() -> bool { true }

// A generated config lives outside the project. Resolve model paths against
// their original base before handing the generated file to Python.
pub fn apply_prompt_guard(
    root: &mut toml::Table,
    settings: &ProjectUiSettings,
    global: &crate::services::settings::UiSettings,
    project: &Path,
    source: Option<&Path>,
) -> Result<(), String> {
    use toml::Value;

    let enabled = global.prompt_guard_enabled.or(settings.prompt_guard_enabled);
    let model_path = if !global.prompt_guard_model_path.trim().is_empty() {
        global.prompt_guard_model_path.as_str()
    } else {
        settings.prompt_guard_model_path.as_str()
    };
    let filter_web = global.prompt_guard_filter_web || settings.prompt_guard_filter_web;

    if enabled == Some(false) {
        root.remove("prompt_guard");
        return Ok(());
    }

    if enabled == Some(true) {
        let path = model_path.trim();
        if path.is_empty() {
            return Err("Prompt Guard requires a local model directory".into());
        }
        let table = root.entry("prompt_guard").or_insert_with(|| Value::Table(Default::default()));
        let table = table.as_table_mut().ok_or("Invalid prompt_guard table")?;
        table.insert("model_path".into(), Value::String(model_path_from(path, project)));
        let web_mode = if filter_web { "filter" } else { "warn" };
        table.insert("web_mode".into(), Value::String(web_mode.into()));
        return Ok(());
    }

    if let Some(path) = root.get_mut("prompt_guard").and_then(Value::as_table_mut)
        .and_then(|table| table.get_mut("model_path"))
    {
        if let (Some(value), Some(source)) = (path.as_str(), source) {
            let resolved = source.canonicalize().unwrap_or_else(|_| source.to_owned());
            if let Some(base) = resolved.parent() {
                *path = Value::String(model_path_from(value.trim(), base));
            }
        }
    }
    Ok(())
}

fn model_path_from(path: &str, base: &Path) -> String {
    if path.is_empty() || path == "~" || path.starts_with("~/") {
        return path.to_owned();
    }
    base.join(path).to_string_lossy().into_owned()
}

pub fn projects_dir() -> Option<PathBuf> {
    dirs::config_dir().map(|p| p.join("forgepath").join("projects"))
}

fn project_file_stem(name: &str) -> String {
    let stem: String = name.chars().map(|ch| {
        if matches!(ch, '/' | '\\') || ch.is_control() { '_' } else { ch }
    }).collect();
    if stem.trim().is_empty() { "project".into() } else { stem }
}

pub fn saved_projects() -> Vec<ProjectUiSettings> {
    let Some(entries) = projects_dir().and_then(|dir| fs::read_dir(dir).ok()) else {
        return Vec::new();
    };
    let mut projects: Vec<ProjectUiSettings> = entries.flatten().filter_map(|entry| {
        let path = entry.path();
        if path.extension()?.to_str()? != "toml" || !entry.file_type().ok()?.is_file() {
            return None;
        }
        let mut settings: ProjectUiSettings = toml::from_str(&fs::read_to_string(path).ok()?).ok()?;
        if settings.path.is_empty() {
            return None;
        }
        if settings.name.is_empty() {
            settings.name = default_name(&settings.path);
        }
        Some(settings)
    }).collect();
    projects.sort_by(|left, right| left.name.cmp(&right.name).then_with(|| left.path.cmp(&right.path)));
    projects
}

fn find_project_settings(dir: &Path, project_path: &str) -> Option<(PathBuf, ProjectUiSettings)> {
    let mut files: Vec<_> = fs::read_dir(dir).ok()?.flatten().map(|entry| entry.path())
        .filter(|path| path.extension().is_some_and(|ext| ext == "toml")).collect();
    files.sort_unstable();
    files.into_iter().find_map(|path| {
        if !fs::symlink_metadata(&path).ok()?.is_file() {
            return None;
        }
        let settings: ProjectUiSettings = toml::from_str(&fs::read_to_string(&path).ok()?).ok()?;
        (settings.path == project_path).then_some((path, settings))
    })
}

pub fn load_project_settings(project_path: &str) -> ProjectUiSettings {
    let Some((_, mut settings)) = projects_dir().and_then(|dir| find_project_settings(&dir, project_path)) else {
        return default_for(project_path);
    };
    if settings.name.is_empty() {
        settings.name = default_name(project_path);
    }
    settings
}

pub fn save_project_settings(settings: &ProjectUiSettings) -> std::io::Result<()> {
    let dir = projects_dir().ok_or_else(|| {
        std::io::Error::new(std::io::ErrorKind::NotFound, "no config dir")
    })?;
    save_in_directory(&dir, settings)
}

fn save_in_directory(dir: &Path, settings: &ProjectUiSettings) -> std::io::Result<()> {
    use std::io::Write;

    let body = toml::to_string_pretty(settings).map_err(std::io::Error::other)?;
    fs::create_dir_all(dir)?;
    if let Some((path, _)) = find_project_settings(dir, &settings.path) {
        let mut temporary = tempfile::NamedTempFile::new_in(dir)?;
        temporary.write_all(body.as_bytes())?;
        temporary.persist(path).map_err(|error| error.error)?;
        return Ok(());
    }

    let name = project_file_stem(&settings.name);
    let mut temporary = tempfile::NamedTempFile::new_in(dir)?;
    temporary.write_all(body.as_bytes())?;
    for index in 1.. {
        let filename = if index == 1 { format!("{name}.toml") } else { format!("{name}-{index}.toml") };
        match temporary.persist_noclobber(dir.join(filename)) {
            Ok(_) => return Ok(()),
            Err(error) if error.error.kind() == std::io::ErrorKind::AlreadyExists => {
                temporary = error.file;
            }
            Err(error) => return Err(error.error),
        }
    }
    unreachable!()
}

pub fn default_for(project_path: &str) -> ProjectUiSettings {
    ProjectUiSettings {
        name: default_name(project_path),
        path: project_path.to_string(),
        core_config_path: String::new(),
        routing_state_db: String::new(),
        routing_graph: Default::default(),
        dry_run_default: true,
        ..ProjectUiSettings::default()
    }
}

fn default_name(path: &str) -> String {
    Path::new(path).file_name().and_then(|s| s.to_str()).unwrap_or(path).to_string()
}

#[derive(Default)]
pub struct ProjectCloudSelection {
    candidates: ProviderModelCandidates,
    edited_providers: BTreeSet<String>,
}

impl ProjectCloudSelection {
    pub fn models(&self, provider: &str) -> Option<&[String]> {
        self.candidates.get(provider).filter(|models| !models.is_empty()).map(Vec::as_slice)
    }

    pub fn contains(&self, provider: &str, model: &str) -> bool {
        self.candidates.get(provider).is_some_and(|models| models.iter().any(|id| id == model))
    }

    pub fn set(&mut self, provider: &str, model: &str, enabled: bool) {
        let models = self.candidates.entry(provider.to_owned()).or_default();
        if enabled {
            if !models.iter().any(|id| id == model) {
                models.push(model.to_owned());
            }
        } else {
            models.retain(|id| id != model);
        }
        self.edited_providers.insert(provider.to_owned());
    }

    pub fn load(&mut self, mut saved: ProviderModelCandidates) -> bool {
        for provider in &self.edited_providers {
            if let Some(models) = self.candidates.get(provider) {
                saved.insert(provider.clone(), models.clone());
            }
        }
        let changed = self.candidates != saved;
        self.candidates = saved;
        changed
    }

    pub fn save(&mut self, path: &str) -> std::io::Result<()> {
        if self.edited_providers.is_empty() {
            return Ok(());
        }
        let mut settings = load_project_settings(path);
        for provider in &self.edited_providers {
            match self.candidates.get(provider).filter(|models| !models.is_empty()) {
                Some(models) => {
                    settings.provider_model_candidates.insert(provider.clone(), models.clone());
                }
                None => {
                    settings.provider_model_candidates.remove(provider);
                }
            }
        }
        save_project_settings(&settings)?;
        self.edited_providers.clear();
        self.candidates = settings.provider_model_candidates;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resolves_endpoint_aliases_and_reports_missing_or_invalid_values() {
        assert_eq!(
            required_address_fields("https://{region}.example.test/{account-id}/{workspaceid}"),
            [false, true, true, true],
        );
        let address = ProviderAddress {
            resource_name: "my-resource".into(),
            account_id: "abc123".into(),
            workspace_id: "demo".into(),
            region: "eu-west".into(),
        };
        for placeholder in ["account_id", "accountid", "account-id"] {
            let url = format!("https://{{resource-name}}.example.test/{{{placeholder}}}/{{workspaceid}}/{{region}}");
            assert_eq!(resolve_provider_url(&url, Some(&address)).unwrap(),
                "https://my-resource.example.test/abc123/demo/eu-west");
        }
        assert_eq!(resolve_provider_url("/{workspace_id}", None),
            Err(AddressError::Missing("ui-project-address-workspace")));
        let invalid = ProviderAddress { region: "other.example/path".into(), ..address };
        assert_eq!(resolve_provider_url("/{region}", Some(&invalid)),
            Err(AddressError::Invalid("ui-project-address-region")));
    }

    #[test]
    fn provider_model_overrides_are_optional_for_existing_projects() {
        let legacy: ProjectUiSettings = toml::from_str("name = \"demo\"\npath = \"/tmp/demo\"\n")
            .unwrap();
        assert!(legacy.provider_models.is_empty());

        let mut settings = legacy;
        settings
            .provider_models
            .insert("local:instance:ollama:2".into(), "qwen2.5-coder:7b".into());
        let text = toml::to_string(&settings).unwrap();
        assert!(text.contains("qwen2.5-coder:7b"));
        let restored: ProjectUiSettings = toml::from_str(&text).unwrap();
        assert_eq!(
            restored
                .provider_models
                .get("local:instance:ollama:2")
                .map(String::as_str),
            Some("qwen2.5-coder:7b")
        );
    }

    #[test]
    fn named_project_settings_keep_paths_separate() {
        let dir = tempfile::tempdir().unwrap();
        let mut first = default_for("/tmp/one");
        first.name = "My Repo".into();
        let mut second = default_for("/tmp/two");
        second.name.clone_from(&first.name);
        save_in_directory(dir.path(), &first).unwrap();
        save_in_directory(dir.path(), &second).unwrap();
        first.notes = "Updated".into();
        save_in_directory(dir.path(), &first).unwrap();
        let (file, loaded) = find_project_settings(dir.path(), &first.path).unwrap();
        assert_eq!(file, dir.path().join("My Repo.toml"));
        assert_eq!(loaded.notes, "Updated");
        let (file, _) = find_project_settings(dir.path(), &second.path).unwrap();
        assert_eq!(file, dir.path().join("My Repo-2.toml"));
    }

    #[test]
    fn prompt_guard_preserves_inherited_threshold_and_resolves_model_paths() {
        let project = tempfile::tempdir().unwrap();
        let core = tempfile::tempdir().unwrap();
        let source = core.path().join("config.toml");
        let text = "[prompt_guard]\nmodel_path = \"models/22M\"\nthreshold = 0.75\n";
        fs::write(&source, text).unwrap();
        let original: toml::Table = toml::from_str(text).unwrap();
        let mut settings: ProjectUiSettings = toml::from_str("name = \"demo\"").unwrap();
        let global: crate::services::settings::UiSettings = toml::from_str("").unwrap();
        assert_eq!(settings.prompt_guard_enabled, None);

        let mut inherited = original.clone();
        apply_prompt_guard(&mut inherited, &settings, &global, project.path(), Some(&source)).unwrap();
        let expected = core.path().canonicalize().unwrap().join("models/22M");
        assert_eq!(inherited["prompt_guard"]["model_path"].as_str(), expected.to_str());

        settings.prompt_guard_enabled = Some(true);
        assert!(apply_prompt_guard(&mut inherited, &settings, &global, project.path(), Some(&source)).is_err());
        settings.prompt_guard_model_path = "models/86M".into();
        apply_prompt_guard(&mut inherited, &settings, &global, project.path(), Some(&source)).unwrap();
        assert_eq!(inherited["prompt_guard"]["model_path"].as_str(), project.path().join("models/86M").to_str());
        assert_eq!(inherited["prompt_guard"]["threshold"].as_float(), Some(0.75));
        assert_eq!(inherited["prompt_guard"]["web_mode"].as_str(), Some("warn"));
        settings.prompt_guard_filter_web = true;
        let restored: ProjectUiSettings = toml::from_str(&toml::to_string(&settings).unwrap()).unwrap();
        apply_prompt_guard(&mut inherited, &restored, &global, project.path(), Some(&source)).unwrap();
        assert_eq!(inherited["prompt_guard"]["web_mode"].as_str(), Some("filter"));

        settings.prompt_guard_enabled = Some(false);
        let body = toml::to_string(&settings).unwrap();
        let restored: ProjectUiSettings = toml::from_str(&body).unwrap();
        assert_eq!(restored.prompt_guard_enabled, Some(false));
        assert_eq!(restored.prompt_guard_model_path, "models/86M");
        apply_prompt_guard(&mut inherited, &restored, &global, project.path(), Some(&source)).unwrap();
        assert!(!inherited.contains_key("prompt_guard"));
        assert_eq!(fs::read_to_string(source).unwrap(), text);
    }

    #[test]
    fn default_has_name_and_path() {
        let d = default_for("/tmp/demo-repo");
        assert_eq!(d.name, "demo-repo");
        assert_eq!(d.path, "/tmp/demo-repo");
        assert!(d.dry_run_default);
    }
}
