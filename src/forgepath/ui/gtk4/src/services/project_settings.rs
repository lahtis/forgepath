use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProjectUiSettings {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub path: String,
    #[serde(default)]
    pub notes: String,
    /// Reference only; core config.toml is never written by UI.
    #[serde(default)]
    pub core_config_path: String,
    #[serde(default = "default_true")]
    pub dry_run_default: bool,
    #[serde(default)]
    pub no_branch_default: bool,
    #[serde(default)]
    pub planner_model: String,
    #[serde(default)]
    pub coder_model: String,
    #[serde(default)]
    pub reviewer_model: String,
    #[serde(default)]
    pub tester_model: String,
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub provider_addresses: std::collections::BTreeMap<String, ProviderAddress>,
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

pub fn resolve_provider_url(url: &str, values: Option<&ProviderAddress>) -> Result<String, AddressError> {
    let mut resolved = String::new();
    let mut rest = url;
    while let Some((before, after)) = rest.split_once('{') {
        resolved.push_str(before);
        let (placeholder, next) = after.split_once('}')
            .ok_or_else(|| AddressError::Unknown(after.to_owned()))?;
        let (field, value) = match placeholder {
            "resource_name" | "resource-name" => ("ui-project-address-resource", values.map(|v| v.resource_name.as_str())),
            "account_id" | "accountid" | "account-id" => ("ui-project-address-account", values.map(|v| v.account_id.as_str())),
            "workspace_id" | "workspaceid" | "workspace-id" => ("ui-project-address-workspace", values.map(|v| v.workspace_id.as_str())),
            "region" => ("ui-project-address-region", values.map(|v| v.region.as_str())),
            _ => return Err(AddressError::Unknown(placeholder.to_owned())),
        };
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

pub fn projects_dir() -> Option<PathBuf> {
    dirs::config_dir().map(|p| p.join("forgepath").join("ui").join("gtk4").join("projects"))
}

fn slug(path: &str) -> String {
    let mut out = String::new();
    for c in path.chars() {
        let ch = if c.is_ascii_alphanumeric() { c.to_ascii_lowercase() } else { '-' };
        if ch == '-' {
            if !out.ends_with('-') { out.push('-'); }
        } else {
            out.push(ch);
        }
    }
    let trimmed = out.trim_matches('-').to_string();
    if trimmed.is_empty() { "project".into() } else { trimmed.chars().take(80).collect() }
}

pub fn settings_file_for_project(project_path: &str) -> Option<PathBuf> {
    projects_dir().map(|d| d.join(format!("{}.toml", slug(project_path))))
}

pub fn load_project_settings(project_path: &str) -> ProjectUiSettings {
    let Some(path) = settings_file_for_project(project_path) else { return default_for(project_path); };
    let Ok(data) = fs::read_to_string(path) else { return default_for(project_path); };
    let mut cfg: ProjectUiSettings = toml::from_str(&data).unwrap_or_else(|_| default_for(project_path));
    if cfg.path.is_empty() { cfg.path = project_path.to_string(); }
    if cfg.name.is_empty() { cfg.name = default_name(project_path); }
    cfg
}

pub fn save_project_settings(settings: &ProjectUiSettings) -> std::io::Result<()> {
    let Some(path) = settings_file_for_project(&settings.path) else {
        return Err(std::io::Error::new(std::io::ErrorKind::NotFound, "no config dir"));
    };
    if let Some(parent) = path.parent() { fs::create_dir_all(parent)?; }
    let body = toml::to_string_pretty(settings).unwrap_or_default();
    fs::write(path, body)
}

pub fn default_for(project_path: &str) -> ProjectUiSettings {
    ProjectUiSettings {
        name: default_name(project_path),
        path: project_path.to_string(),
        core_config_path: String::new(),
        dry_run_default: true,
        ..ProjectUiSettings::default()
    }
}

fn default_name(path: &str) -> String {
    Path::new(path).file_name().and_then(|s| s.to_str()).unwrap_or(path).to_string()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resolves_endpoint_aliases_and_reports_missing_or_invalid_values() {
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
    fn slug_and_file_path() {
        let f = settings_file_for_project("/home/user/My Repo").unwrap();
        assert!(f.to_string_lossy().ends_with("home-user-my-repo.toml"));
    }

    #[test]
    fn default_has_name_and_path() {
        let d = default_for("/tmp/demo-repo");
        assert_eq!(d.name, "demo-repo");
        assert_eq!(d.path, "/tmp/demo-repo");
        assert!(d.dry_run_default);
    }
}
