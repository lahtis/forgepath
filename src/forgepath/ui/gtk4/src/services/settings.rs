
use super::cloud_profiles::CloudProfile;
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct McpSettings {
    #[serde(default)]
    pub enabled: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub url: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub api_key_env: Option<String>,
    /// Optional MyMemory space UUID to scope save/search.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub space_id: Option<String>,
    /// Optional MyMemory space name used when creating/resolving a space.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub space_name: Option<String>,
    /// Optional MCP tool name override for search.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_search: Option<String>,
    /// Optional MCP tool name override for save/add.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_save: Option<String>,
    /// Optional .env file path for API key lookup (KEY=VALUE lines).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub env_file: Option<String>,
    /// When true, planning chat fetches relevant memories before asking the model.
    #[serde(default)]
    pub auto_context: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct NotesRecallSettings {
    #[serde(default)]
    pub enabled: bool,
    #[serde(default = "default_true")]
    pub show_panel: bool,
    #[serde(default = "default_true")]
    pub inject_into_planner: bool,
    #[serde(default = "default_recall_max")]
    pub max_files: u32,
    #[serde(default = "default_recall_max")]
    pub max_snippets: u32,
    #[serde(default = "default_recall_sources")]
    pub sources: Vec<String>,
    #[serde(default)]
    pub extra_paths: Vec<String>,
    #[serde(default = "default_recall_exclude")]
    pub exclude: Vec<String>,
}

impl Default for NotesRecallSettings {
    fn default() -> Self {
        Self {
            enabled: false,
            show_panel: true,
            inject_into_planner: true,
            max_files: default_recall_max(),
            max_snippets: default_recall_max(),
            sources: default_recall_sources(),
            extra_paths: Vec::new(),
            exclude: default_recall_exclude(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ScaffoldSettings {
    #[serde(default = "default_scaffold_profile")]
    pub profile: String,
    #[serde(default = "default_true")]
    pub preview: bool,
    #[serde(default = "default_true")]
    pub create_missing_only: bool,
}

impl Default for ScaffoldSettings {
    fn default() -> Self {
        Self {
            profile: default_scaffold_profile(),
            preview: true,
            create_missing_only: true,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CatalogWindowState {
    pub width: i32,
    pub height: i32,
    pub maximized: bool,
}

impl Default for CatalogWindowState {
    fn default() -> Self {
        Self { width: 1100, height: 760, maximized: false }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct UiSettings {
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub cloud_model_tags: std::collections::BTreeMap<String, std::collections::BTreeMap<String, Vec<String>>>,
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub cloud_model_role_tags: std::collections::BTreeMap<String, std::collections::BTreeMap<String, Vec<super::project_settings::ProviderRole>>>,

    #[serde(default = "default_language")]
    pub language: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub planning_prompt: Option<String>,
    #[serde(default = "default_true")]
    pub dry_run_default: bool,
    #[serde(default)]
    pub forgepath_bin: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub egui_bin: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub coder_repo_map_chars: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub planner_repo_map_chars: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_context_files: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub coder_response_tokens: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub planner_response_tokens: Option<u32>,
    #[serde(default)]
    pub chat_model: Option<String>,
    #[serde(default)]
    pub ollama_hidden: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ollama_display_name: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ollama_host: Option<String>,
    #[serde(default = "default_probe_timeout")]
    pub local_probe_timeout_seconds: u32,
    #[serde(default, alias = "active_cloud_profile", skip_serializing_if = "Option::is_none")]
    pub active_provider_profile: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub provider_catalog_dir: Option<PathBuf>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub catalog_window: Option<CatalogWindowState>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub cloud_profiles: Vec<CloudProfile>,
    #[serde(default)]
    pub mcp: McpSettings,
    #[serde(default)]
    pub notes_recall: NotesRecallSettings,
    #[serde(default)]
    pub scaffold: ScaffoldSettings,

    // Program/machine settings (global). Project-specific data belongs in project_settings.
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub core_config_path: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub routing_state_db: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub lan_allowlist: String,
    #[serde(default)]
    pub tool_loop_default: bool,
    #[serde(default)]
    pub hot_reload: bool,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub auto_sync_models: String,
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
    #[serde(default)]
    pub run_shell_enabled: bool,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_mode: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_runner: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_sandbox_profile: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_sandbox_runner: String,
    #[serde(default)]
    pub run_shell_timeout_max: u32,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_allowlist: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_denylist: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub run_shell_env_allowlist: String,
    #[serde(default)]
    pub git_write_enabled: bool,
    #[serde(default = "default_true")]
    pub git_write_require_confirm: bool,
    #[serde(default)]
    pub git_write_require_clean_checkout: bool,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub git_write_protected_branches: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub oci_executable: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub firejail_executable: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub firejail_profile: String,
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
}

fn default_language() -> String { "fi".to_string() }
fn default_true() -> bool { true }
fn default_probe_timeout() -> u32 { 5 }
fn default_recall_max() -> u32 { 3 }
fn default_scaffold_profile() -> String { "python_modular".to_string() }
fn default_recall_sources() -> Vec<String> {
    vec!["AGENTS.md".into(), "BACKLOG.md".into(), "CHANGELOG.md".into(), "docs".into(), "README.md".into()]
}
fn default_recall_exclude() -> Vec<String> {
    vec![".git".into(), "node_modules".into(), "__pycache__".into(), "target".into(), ".venv".into()]
}

impl Default for UiSettings {
    fn default() -> Self {
        Self {
            cloud_model_tags: Default::default(),
            cloud_model_role_tags: Default::default(),
            language: default_language(),
            planning_prompt: None,
            dry_run_default: true,
            forgepath_bin: None,
            egui_bin: None,
            coder_repo_map_chars: None,
            planner_repo_map_chars: None,
            max_context_files: None,
            coder_response_tokens: None,
            planner_response_tokens: None,
            chat_model: None,
            ollama_hidden: false,
            ollama_display_name: None,
            ollama_host: None,
            local_probe_timeout_seconds: default_probe_timeout(),
            active_provider_profile: None,
            provider_catalog_dir: None,
            catalog_window: None,
            cloud_profiles: Vec::new(),
            mcp: McpSettings::default(),
            notes_recall: NotesRecallSettings::default(),
            scaffold: ScaffoldSettings::default(),
            core_config_path: String::new(),
            routing_state_db: String::new(),
            lan_allowlist: String::new(),
            tool_loop_default: false,
            hot_reload: false,
            auto_sync_models: String::new(),
            max_quota_attempts_per_account: None,
            rate_limits_enabled: false,
            prompt_guard_enabled: None,
            prompt_guard_model_path: String::new(),
            prompt_guard_filter_web: false,
            run_shell_enabled: false,
            run_shell_mode: String::new(),
            run_shell_runner: String::new(),
            run_shell_sandbox_profile: String::new(),
            run_shell_sandbox_runner: String::new(),
            run_shell_timeout_max: 0,
            run_shell_allowlist: String::new(),
            run_shell_denylist: String::new(),
            run_shell_env_allowlist: String::new(),
            git_write_enabled: false,
            git_write_require_confirm: true,
            git_write_require_clean_checkout: false,
            git_write_protected_branches: String::new(),
            oci_executable: String::new(),
            firejail_executable: String::new(),
            firejail_profile: String::new(),
            oci_image: String::new(),
            oci_network: String::new(),
            oci_read_only_root: false,
            bwrap_executable: String::new(),
            bwrap_network: String::new(),
            bwrap_read_only_root: false,
        }
    }
}

impl UiSettings {
    pub fn active_profile(&self) -> Option<&CloudProfile> {
        let name = self.active_provider_profile.as_deref()?;
        self.cloud_profiles.iter().find(|profile| profile.name == name)
    }
}

pub fn default_settings_file() -> Option<PathBuf> {
    dirs::config_dir().map(|p| p.join("forgepath").join("ui").join("gtk4").join("settings.toml"))
}

pub fn load_settings(path: &PathBuf) -> UiSettings {
    let Ok(data) = fs::read_to_string(path) else { return UiSettings::default(); };
    toml::from_str(&data).unwrap_or_default()
}

pub fn load_global_settings() -> UiSettings {
    default_settings_file().map(|p| load_settings(&p)).unwrap_or_default()
}

pub fn resolve_catalog_dir(settings_file: &Path, directory: &Path) -> PathBuf {
    settings_file.parent().unwrap_or_else(|| Path::new(".")).join(directory)
}

pub fn select_chat_model(
    path: &PathBuf,
    expected_profile: Option<&str>,
    model: Option<String>,
) -> std::io::Result<()> {
    let mut current = load_settings(path);
    if current.active_provider_profile.as_deref() != expected_profile {
        return Err(std::io::Error::other("The active provider changed"));
    }
    if let Some(profile_name) = expected_profile {
        let profile = current.cloud_profiles.iter_mut()
            .find(|profile| profile.name == profile_name)
            .ok_or_else(|| std::io::Error::other("The active provider no longer exists"))?;
        if let Some(model) = &model {
            profile.fallback_models.retain(|fallback| fallback != model);
        }
        profile.primary_model = model;
    } else {
        current.chat_model = model;
    }
    save_settings(path, &current)
}

pub fn save_settings(path: &PathBuf, settings: &UiSettings) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let body = toml::to_string_pretty(settings).unwrap_or_default();
    fs::write(path, body)
}
