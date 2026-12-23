use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

use serde::Deserialize;

use super::router_drafts;

#[derive(Clone, Debug)]
pub struct ProviderEntry {
    pub name: String,
    pub base_url: String,
    pub api_key_env: String,
    pub models_url: String,
    pub timeout: String,
    pub protocol: String,
    pub max_catalog_bytes: i64,
    pub models: Vec<String>,
}

pub fn load(directory: Option<&Path>) -> std::io::Result<BTreeMap<String, ProviderEntry>> {
    load_from(directory, router_drafts::ui_drafts_dir().as_deref(), false)
}

pub fn local_defaults(directory: Option<&Path>) -> BTreeMap<String, ProviderEntry> {
    load_from(directory, router_drafts::ui_drafts_dir().as_deref(), true).unwrap_or_default()
}

fn toml_paths(directory: &Path) -> std::io::Result<Vec<PathBuf>> {
    if !directory.is_dir() {
        return Err(std::io::Error::new(std::io::ErrorKind::NotFound, "Catalog directory not found"));
    }
    Ok(router_drafts::list_directory(directory)?.into_iter().map(|entry| entry.path).collect())
}

fn load_from(
    directory: Option<&Path>,
    user_directory: Option<&Path>,
    include_local: bool,
) -> std::io::Result<BTreeMap<String, ProviderEntry>> {
    let mut paths = match directory {
        Some(directory) => toml_paths(directory)?,
        None => router_drafts::list_drafts(Path::new("."))
            .into_iter()
            .filter(|draft| draft.source != "ui")
            .map(|draft| draft.path)
            .collect(),
    };
    if let Some(user_paths) = user_directory.and_then(|directory| toml_paths(directory).ok()) {
        paths.extend(user_paths);
    }
    let mut result = BTreeMap::new();
    for path in paths {
        let Ok((form, raw)) = router_drafts::load_form(&path) else {
            continue;
        };
        if form.id.is_empty()
            || !(form.base_url.starts_with("https://")
                || include_local && form.base_url.starts_with("http://"))
        {
            continue;
        }
        let models = merge_models(
            form.models.lines().map(str::to_owned),
            [form.model].into_iter(),
        );
        let fields = raw.get("provider").and_then(toml::Value::as_table);
        let local = form.tier == "local" || form.region == "local";
        if local != include_local {
            continue;
        }
        if !include_local && !matches!(form.research_status.as_str(), "checked" | "verified_with_account_limits") {
            result.remove(&form.id);
            continue;
        }
        let protocol = fields
            .and_then(|provider| provider.get("protocol"))
            .and_then(toml::Value::as_str)
            .unwrap_or_default();
        let max_catalog_bytes = fields
            .and_then(|provider| provider.get("models_max_bytes"))
            .and_then(toml::Value::as_integer)
            .filter(|value| *value > 0)
            .unwrap_or(8 * 1024 * 1024);
        let entry = ProviderEntry {
            name: form.name,
            base_url: form.base_url,
            api_key_env: form.api_key_env,
            models_url: form.models_addr,
            timeout: form.timeout,
            protocol: protocol.into(),
            max_catalog_bytes,
            models,
        };
        if include_local {
            result.entry(form.id).or_insert(entry);
        } else {
            result.insert(form.id, entry);
        }
    }
    Ok(result)
}

pub fn merge_models(
    first: impl IntoIterator<Item = String>,
    second: impl IntoIterator<Item = String>,
) -> Vec<String> {
    first
        .into_iter()
        .chain(second)
        .filter(|id| !id.is_empty())
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect()
}

#[derive(Deserialize)]
#[serde(untagged)]
enum ModelList {
    Wrapped { data: Vec<ModelEntry> },
    Array(Vec<ModelEntry>),
}

#[derive(Deserialize)]
struct ModelEntry {
    id: String,
}

fn parse_model_list(response: &str) -> Result<Vec<String>, String> {
    let response: ModelList = serde_json::from_str(response).map_err(|e| e.to_string())?;
    let models = match response {
        ModelList::Wrapped { data } | ModelList::Array(data) => data,
    };
    Ok(merge_models(models.into_iter().map(|model| model.id), []))
}

#[cfg(feature = "gui")]
pub async fn refresh_openrouter(
    entry: &ProviderEntry,
    base_url: &str,
) -> Result<Vec<String>, String> {


    let allowed_endpoint = format!("{}/models", entry.base_url.trim_end_matches('/'));
    let valid_endpoint = entry.models_url == allowed_endpoint
        && base_url.trim_end_matches('/') == entry.base_url.trim_end_matches('/');
    if !valid_endpoint {
        return Err("The connection URL does not match the catalog endpoint".into());
    }
    if !entry
        .timeout
        .parse::<f64>()
        .is_ok_and(|seconds| seconds > 0.0 && seconds.is_finite())
    {
        return Err("The router profile has no valid timeout".into());
    }

    fetch_public_models(&entry.models_url, &entry.timeout, entry.max_catalog_bytes).await
}

#[cfg(feature = "gui")]
pub async fn fetch_public_models(url: &str, timeout: &str, max_bytes: i64) -> Result<Vec<String>, String> {
    fetch_models(url, timeout, max_bytes, None).await
}

#[cfg(feature = "gui")]
pub async fn fetch_configured_models(
    url: &str,
    base_urls: &[&str],
    env: &str,
    method: &str,
) -> Result<Vec<String>, String> {
    let anthropic = url == "https://api.anthropic.com/v1/models";
    let method = if anthropic && method.is_empty() { "x-api-key" } else { method };
    if matches!(method, "" | "none") {
        return fetch_public_models(url, "20", 8 * 1024 * 1024).await;
    }
    let same_origin = base_urls.iter().any(|base| same_https_origin(url, base.trim()));
    if !anthropic {
        match fetch_public_models(url, "20", 8 * 1024 * 1024).await {
            Ok(models) => return Ok(models),
            Err(error) if !same_origin => return Err(error),
            Err(_) => {}
        }
    }
    if !same_origin {
        return Err("The model-list URL must use the same HTTPS host and port as a configured API URL for authenticated discovery.".into());
    }
    let key = configured_model_api_key(env)
        .ok_or("Set the configured API key in the environment or in Forgepath’s .env file.")?;
    let mut headers = match method {
        "bearer" => format!("Authorization: Bearer {key}\n"),
        "x-api-key" => format!("x-api-key: {key}\n"),
        "api_key" => format!("api_key: {key}\n"),
        _ => return Err("Select a supported authentication method for model discovery.".into()),
    };
    if anthropic {
        headers.push_str("anthropic-version: 2023-06-01\n");
    }
    fetch_models(url, "20", 8 * 1024 * 1024, Some(&headers)).await
}

#[cfg(feature = "gui")]
pub(super) fn configured_model_api_key(env: &str) -> Option<String> {
    let path = dirs::config_dir().map(|dir| dir.join("forgepath").join(".env"));
    model_api_key(env, path.as_deref())
}

#[cfg(feature = "gui")]
fn model_api_key(env: &str, env_file: Option<&Path>) -> Option<String> {
    let valid = |key: &String| !key.is_empty() && key.bytes().all(|byte| matches!(byte, 33..=126));
    std::env::var(env).ok().filter(valid).or_else(|| {
        super::mcp_client::read_env_file_value(env_file?, env).filter(valid)
    })
}

#[cfg(feature = "gui")]
fn same_https_origin(url: &str, base: &str) -> bool {
    use gtk4::glib::{Uri, UriFlags};

    let origin = |address: &str| {
        let uri = Uri::parse(address, UriFlags::NONE).ok()?;
        if uri.scheme() != "https" || uri.userinfo().is_some() {
            return None;
        }
        let host = uri.host()?.to_ascii_lowercase();
        let port = if uri.port() == -1 { 443 } else { uri.port() };
        Some((host, port))
    };
    origin(url).is_some_and(|origin_url| origin(base).as_ref() == Some(&origin_url))
}

#[cfg(feature = "gui")]
async fn fetch_models(
    url: &str,
    timeout: &str,
    max_bytes: i64,
    headers: Option<&str>,
) -> Result<Vec<String>, String> {
    use gtk4::{gio, glib};
    use std::ffi::OsStr;

    let valid_url = glib::Uri::parse(url, glib::UriFlags::NONE).is_ok_and(|uri| {
        uri.scheme() == "https"
            && uri.host().is_some_and(|host| !host.is_empty())
            && uri.userinfo().is_none()
            && uri.query().is_none()
            && uri.fragment().is_none()
    });
    if !valid_url {
        return Err("Enter a complete HTTPS model-list URL without credentials, query, or fragment.".into());
    }
    // Keep requests bounded and disable curl configuration and redirects.
    let max_catalog_bytes = max_bytes.to_string();
    let mut args = vec![
        "curl",
        "--disable",
        "--proto",
        "=https",
        "--fail",
        "--silent",
        "--max-time",
        timeout,
        "--max-filesize",
        &max_catalog_bytes,
        "--globoff",
        "--header",
        "Accept: application/json",
    ];
    let mut flags = gio::SubprocessFlags::STDOUT_PIPE;
    if headers.is_some() {
        args.extend(["--header", "@-"]);
        flags |= gio::SubprocessFlags::STDIN_PIPE;
    }
    args.extend(["--", url]);
    let argv: Vec<_> = args.iter().map(OsStr::new).collect();
    let process = gio::Subprocess::newv(&argv, flags)
        .map_err(|err| err.to_string())?;
    let (response, _) = process
        .communicate_utf8_future(headers.map(str::to_owned))
        .await
        .map_err(|err| err.to_string())?;
    if !process.is_successful() {
        return Err("Model list request failed".into());
    }
    parse_model_list(response.as_deref().unwrap_or_default())
        .map_err(|_| "The URL did not return a JSON model list. Check that it points to the API models endpoint, not a documentation page.".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[cfg(feature = "gui")]
    #[test]
    fn model_api_key_falls_back_to_forgepath_env_file() {
        let temp = tempfile::tempdir().unwrap();
        let file = temp.path().join(".env");
        fs::write(&file, "export FORGEPATH_TEST_MODEL_KEY=\"fixture.part_two-42\"\n").unwrap();
        assert_eq!(model_api_key("FORGEPATH_TEST_MODEL_KEY", Some(&file)).as_deref(), Some("fixture.part_two-42"));
        assert!(model_api_key("FORGEPATH_TEST_MISSING_KEY", Some(&file)).is_none());
    }

    #[cfg(feature = "gui")]
    #[test]
    fn authenticated_model_url_must_match_https_origin() {
        let api = "https://api.example.test/v1";
        assert!(same_https_origin("https://API.example.test:443/v1/models", api));
        assert!(!same_https_origin("https://api.example.test:8443/models", api));
        assert!(!same_https_origin("https://api.example.test.other.test/models", api));
        assert!(!same_https_origin("http://api.example.test/models", api));
        assert!(!same_https_origin("https://user@api.example.test/models", api));
    }

    #[test]
    fn loads_openrouter_defaults_and_model_ids_from_router_toml() {
        let catalog = load(None).unwrap();
        let openrouter = catalog
            .get("openrouter")
            .expect("OpenRouter router template");
        assert_eq!(openrouter.api_key_env, "OPENROUTER_API_KEY");
        assert!(openrouter.models_url.starts_with(&openrouter.base_url));
        assert!(openrouter.models.len() > 1);
    }

    #[test]
    fn uses_checked_user_definitions_and_hides_unchecked_overrides() {
        let temp = tempfile::tempdir().unwrap();
        let directory = temp.path().join("moved");
        assert!(load_from(Some(&directory), None, false).is_err());
        fs::create_dir(&directory).unwrap();
        fs::write(
            directory.join("demo.toml"),
            "[provider]\nid = 'demo'\nbase_url = 'https://example.test/v1'\n[research]\nstatus = 'checked'\n",
        )
        .unwrap();
        let user = temp.path().join("user");
        fs::create_dir(&user).unwrap();
        fs::write(
            user.join("demo.toml"),
            "[provider]\nid = 'demo'\nbase_url = 'https://duplicate.test/v1'\n[research]\nstatus = 'documentation_only'\n",
        )
        .unwrap();
        fs::write(
            user.join("extra.toml"),
            "[provider]\nid = 'extra'\nbase_url = 'https://extra.test/v1'\n[research]\nstatus = 'verified_with_account_limits'\n",
        )
        .unwrap();
        let catalog = load_from(Some(&directory), Some(&user), false).unwrap();
        assert_eq!(catalog.into_keys().collect::<Vec<_>>(), ["extra"]);
    }

    #[test]
    fn parses_public_catalog_array_using_model_ids() {
        let models = parse_model_list(
            r#"[{"id":"gpt-oss-20b","name":"Display name"},{"id":"gpt-oss-20b"},{"id":"qwen"}]"#,
        ).unwrap();
        assert_eq!(models, ["gpt-oss-20b", "qwen"]);
    }

    #[test]
    fn combines_catalog_and_manual_ids_without_duplicates() {
        let remote =
            parse_model_list(r#"{"data":[{"id":"a"},{"id":"a"},{"id":"b"}]}"#).unwrap();
        assert_eq!(
            merge_models(["manual".into(), "a".into()], remote),
            ["a", "b", "manual"]
        );
    }
}
