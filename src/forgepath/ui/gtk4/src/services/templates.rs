use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};

pub const BUILTIN_ERROR_ID: &str = "builtin:openai-compatible";
pub const BUILTIN_MISTRAL_ERROR_ID: &str = "builtin:mistral";
pub const BUILTIN_CLOUDFLARE_ERROR_ID: &str = "builtin:cloudflare";
pub const BUILTIN_ERROR_TOML: &str =
    include_str!("../../../../data/error-rules/openai-compatible.toml");
const BUILTIN_CLOUDFLARE_ERROR_TOML: &str =
    include_str!("../../../../data/error-rules/cloudflare-error-rules.toml");

pub fn error_templates_dir() -> Option<PathBuf> {
    dirs::config_dir().map(|path| path.join("forgepath").join("error-rules"))
}

pub fn error_template_files(project: &Path) -> Vec<PathBuf> {
    let checkout = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../..");
    let router_catalog = super::router_drafts::catalog_directory(project);
    let mut directories = Vec::new();
    if let Some(user) = error_templates_dir() {
        directories.push(user);
    }
    for root in [
        Some(project),
        router_catalog.parent(),
        Some(checkout.as_path()),
    ]
    .into_iter()
    .flatten()
    {
        directories.push(root.join("error-rules"));
        directories.push(root.join("src/forgepath/data/error-rules"));
    }
    discover_error_templates(directories)
}

fn discover_error_templates(directories: impl IntoIterator<Item = PathBuf>) -> Vec<PathBuf> {
    let mut paths = std::collections::BTreeSet::new();
    let roots: std::collections::BTreeSet<_> = directories
        .into_iter()
        .filter_map(|path| path.canonicalize().ok())
        .collect();
    for root in roots {
        let mut pending = vec![root];
        while let Some(dir) = pending.pop() {
            let Ok(entries) = fs::read_dir(dir) else {
                continue;
            };
            for entry in entries.flatten() {
                let Ok(kind) = entry.file_type() else {
                    continue;
                };
                let path = entry.path();
                if kind.is_dir() {
                    pending.push(path);
                } else if kind.is_file()
                    && path
                        .extension()
                        .is_some_and(|ext| ext.eq_ignore_ascii_case("toml"))
                {
                    if fs::read_to_string(&path)
                        .is_ok_and(|text| parse_error_template(&text).is_ok())
                    {
                        paths.insert(path);
                    }
                }
            }
        }
    }
    let mut paths: Vec<_> = paths.into_iter().collect();
    paths.sort_by(|a, b| a.file_name().cmp(&b.file_name()).then(a.cmp(b)));
    paths
}

pub fn provider_template_id(value: &toml::Value) -> Result<&str, String> {
    if value
        .get("schema_version")
        .and_then(toml::Value::as_integer)
        != Some(1)
    {
        return Err("Expected a provider template with schema_version = 1".into());
    }
    let provider = value.get("provider").ok_or("Expected a provider table")?;
    let id = provider
        .get("id")
        .and_then(toml::Value::as_str)
        .filter(|id| !id.is_empty())
        .or_else(|| provider.get("name").and_then(toml::Value::as_str))
        .ok_or("Set provider.id before sharing the template")?;
    if !id
        .as_bytes()
        .first()
        .is_some_and(|byte| byte.is_ascii_lowercase() || byte.is_ascii_digit())
        || !id.bytes().all(|byte| {
            byte.is_ascii_lowercase() || byte.is_ascii_digit() || matches!(byte, b'-' | b'_')
        })
    {
        return Err("Set provider.id to a lowercase identifier before sharing the template".into());
    }
    Ok(id)
}

/// Resolve a provider's file-backed error template relative to its definition.
pub fn local_error_template_path(reference: &str, base: &Path) -> Option<PathBuf> {
    let path = reference.strip_prefix("file:").unwrap_or(reference);
    if path.trim().is_empty() || path.starts_with("builtin:") || path.contains("://") {
        return None;
    }
    let path = if let Some(rest) = path.strip_prefix("~/") {
        dirs::home_dir()?.join(rest)
    } else {
        base.join(path)
    };
    path.extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case("toml"))
        .then_some(path)
}

pub fn load_error_template(reference: &str) -> Result<toml::Value, String> {
    match reference {
        BUILTIN_ERROR_ID | BUILTIN_MISTRAL_ERROR_ID => parse_error_template(BUILTIN_ERROR_TOML),
        BUILTIN_CLOUDFLARE_ERROR_ID => parse_error_template(BUILTIN_CLOUDFLARE_ERROR_TOML),
        _ => {
            let raw = fs::read_to_string(reference).map_err(|error| error.to_string())?;
            parse_error_template(&raw)
        }
    }
}

pub fn parse_error_template(raw: &str) -> Result<toml::Value, String> {
    let value: toml::Value = raw
        .parse::<toml::Value>()
        .map_err(|error| error.to_string())?;
    if value
        .get("schema_version")
        .and_then(toml::Value::as_integer)
        != Some(1)
        || !value
            .get("kind")
            .and_then(toml::Value::as_str)
            .is_some_and(|kind| !kind.trim().is_empty())
        || value.get("rule").and_then(toml::Value::as_array).is_none()
        || value
            .get("policy")
            .and_then(toml::Value::as_table)
            .is_none()
    {
        return Err("Expected a version 1 error template with kind, rule and policy".into());
    }
    Ok(value)
}

pub fn write_new(path: &Path, text: &str) -> Result<(), String> {
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|error| format!("{}: {error}", path.display()))?;
    if let Err(error) = file.write_all(text.as_bytes()) {
        drop(file);
        let _ = fs::remove_file(path);
        return Err(error.to_string());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn embedded_template_can_open_without_checkout_lookup() {
        let value = load_error_template(BUILTIN_ERROR_ID).unwrap();
        assert_eq!(
            value.get("kind").and_then(toml::Value::as_str),
            Some("openai_compatible")
        );
        assert_eq!(
            value
                .get("rule")
                .and_then(toml::Value::as_array)
                .unwrap()
                .len(),
            24
        );
    }

    #[test]
    fn cloudflare_template_can_open_without_checkout_lookup() {
        let value = load_error_template(BUILTIN_CLOUDFLARE_ERROR_ID).unwrap();
        assert_eq!(
            value.get("kind").and_then(toml::Value::as_str),
            Some("cloudflare")
        );
    }

    #[test]
    fn discovers_nested_rule_files_without_listing_cases_or_duplicates() {
        let dir = tempfile::tempdir().unwrap();
        let nested = dir.path().join("example");
        fs::create_dir(&nested).unwrap();
        let rules = nested.join("rules.toml");
        fs::write(&rules, BUILTIN_ERROR_TOML).unwrap();
        fs::write(nested.join("cases.toml"), "schema_version = 1\n").unwrap();
        let files = discover_error_templates([dir.path().to_owned(), nested]);
        assert_eq!(files, vec![rules.canonicalize().unwrap()]);
    }

    #[test]
    fn writing_a_shared_template_preserves_existing_files() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("shared.toml");
        write_new(&path, "schema_version = 1\n").unwrap();
        assert!(write_new(&path, "other").is_err());
        assert_eq!(fs::read_to_string(path).unwrap(), "schema_version = 1\n");
    }
}
