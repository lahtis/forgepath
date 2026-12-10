use serde::Deserialize;

use super::chat_models::{split_tag, InstalledModel};

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Purpose {
    Coding,
    Chat,
    Images,
}

#[derive(Clone, Deserialize)]
pub struct CatalogModel {
    pub id: String,
    pub title: String,
    pub purpose: Purpose,
    pub size: String,
    pub digest_prefix: String,
}

impl CatalogModel {
    pub fn matches(&self, model: &InstalledModel) -> bool {
        model.name == self.id
            || model.digest.as_deref().is_some_and(|digest| {
                digest
                    .trim_start_matches("sha256:")
                    .starts_with(&self.digest_prefix)
            })
    }

    pub fn is_installed(&self, installed: &[InstalledModel]) -> bool {
        installed.iter().any(|model| self.matches(model))
    }
}

pub struct Variants<'a> {
    pub smaller: Vec<&'a CatalogModel>,
    pub larger: Vec<&'a CatalogModel>,
    pub other: Vec<&'a CatalogModel>,
}

pub fn variants<'a>(catalog: &'a [CatalogModel], model: &InstalledModel) -> Variants<'a> {
    let identity = catalog.iter().find(|candidate| candidate.matches(model));
    let id = identity.map_or(model.name.as_str(), |candidate| candidate.id.as_str());
    let (family, _) = split_tag(id);
    let series = series_key(family);
    let current = parameter_count(id);
    let mut variants = Variants {
        smaller: Vec::new(),
        larger: Vec::new(),
        other: Vec::new(),
    };
    let mut candidates: Vec<_> = catalog
        .iter()
        .filter(|candidate| {
            let candidate_family = split_tag(&candidate.id).0;
            !candidate.matches(model)
                && (candidate_family == family || series_key(candidate_family) == series)
        })
        .collect();
    candidates.sort_by(|first, second| {
        parameter_count(&first.id)
            .unwrap_or_default()
            .total_cmp(&parameter_count(&second.id).unwrap_or_default())
            .then_with(|| first.id.cmp(&second.id))
    });
    for candidate in candidates {
        match (current, parameter_count(&candidate.id)) {
            (Some(current), Some(count)) if count < current => variants.smaller.push(candidate),
            (Some(current), Some(count)) if count > current => variants.larger.push(candidate),
            _ => variants.other.push(candidate),
        }
    }
    variants.smaller.reverse();
    variants
}

fn series_key(family: &str) -> String {
    let mut lower = family.to_ascii_lowercase();
    // Strip common qualifier suffixes so glm-5.3-flash groups with glm-5.3.
    for suffix in [
        "-flash", "-lite", "-pro", "-code", "-small", "-mini", "-large", "-medium",
        "-instruct", "-chat", "-preview", "-distill", "-thinking",
    ] {
        if lower.ends_with(suffix) && lower.len() > suffix.len() + 2 {
            lower.truncate(lower.len() - suffix.len());
            break;
        }
    }
    // Drop trailing version segment: glm-5.3 -> glm-5, llama3.2 -> llama3.
    let mut s = lower.as_str();
    if let Some((head, tail)) = s.rsplit_once('.') {
        if !head.is_empty()
            && tail.chars().all(|c| c.is_ascii_digit())
            && head.chars().last().is_some_and(|c| c.is_ascii_digit() || c == '-')
        {
            s = head;
            return s.trim_end_matches(['-', '_', '.']).to_string();
        }
    }
    s.trim_end_matches(['-', '_', '.']).to_string()
}

fn parameter_count(id: &str) -> Option<f64> {
    let size = split_tag(id).1?.split('-').next()?;
    if let Some(billions) = size.strip_suffix('b') {
        return billions.parse::<f64>().ok();
    }
    size.strip_suffix('m')?
        .parse::<f64>()
        .ok()
        .map(|millions| millions / 1000.0)
}

#[derive(Deserialize)]
struct Catalog {
    models: Vec<CatalogModel>,
}

const BUNDLED_CATALOG_TOML: &str = include_str!("../../data/ollama-models.toml");
const OLLAMA_LIBRARY_URL: &str = "https://ollama.com/api/tags";
const HF_GGUF_MODELS_URL: &str = "https://huggingface.co/api/models?filter=gguf&sort=downloads&direction=-1&limit=100&full=false";

pub fn bundled() -> Vec<CatalogModel> {
    toml::from_str::<Catalog>(BUNDLED_CATALOG_TOML)
        .expect("bundled Ollama model catalog must be valid TOML")
        .models
}

#[derive(Deserialize)]
struct RemoteTags {
    models: Vec<RemoteModel>,
}

#[derive(Deserialize)]
struct RemoteModel {
    name: String,
    #[serde(default)]
    size: u64,
    #[serde(default)]
    digest: String,
    #[serde(default)]
    capabilities: Vec<String>,
    #[serde(default)]
    details: RemoteDetails,
}

#[derive(Default, Deserialize)]
struct RemoteDetails {
    #[serde(default)]
    parameter_size: String,
}

fn format_size(bytes: u64) -> String {
    if bytes == 0 {
        return "?".to_string();
    }
    let gb = bytes as f64 / 1_000_000_000.0;
    if gb >= 1.0 {
        if gb >= 10.0 {
            format!("{:.0} GB", gb)
        } else {
            format!("{:.1} GB", gb).replace(".0 ", " ")
        }
    } else {
        let mb = bytes as f64 / 1_000_000.0;
        format!("{:.0} MB", mb)
    }
}

fn title_for(name: &str, param: &str) -> String {
    let (family, tag) = split_tag(name);
    let base = family
        .split(['-', '_', '/'])
        .filter(|p| !p.is_empty())
        .map(|p| {
            let mut chars = p.chars();
            match chars.next() {
                Some(c) => c.to_uppercase().collect::<String>() + chars.as_str(),
                None => String::new(),
            }
        })
        .collect::<Vec<_>>()
        .join(" ");
    let suffix = if !param.trim().is_empty() {
        param.trim().to_uppercase()
    } else if let Some(tag) = tag {
        tag.to_uppercase()
    } else {
        String::new()
    };
    if suffix.is_empty() || base.to_uppercase().ends_with(&suffix.to_uppercase()) {
        base
    } else {
        format!("{base} · {suffix}")
    }
}

fn purpose_for(caps: &[String], name: &str) -> Purpose {
    let has = |needle: &str| caps.iter().any(|c| c.eq_ignore_ascii_case(needle));
    let lower = name.to_lowercase();
    if has("vision") {
        return Purpose::Images;
    }
    if lower.contains("coder") || lower.contains("code") || lower.contains("devstral") {
        return Purpose::Coding;
    }
    // Default to chat for general completion models.
    Purpose::Chat
}

fn parse_remote_catalog(body: &str) -> Result<Vec<CatalogModel>, String> {
    let parsed: RemoteTags = serde_json::from_str(body).map_err(|e| e.to_string())?;
    let mut models = Vec::new();
    for m in parsed.models {
        let name = m.name.trim().to_string();
        if name.is_empty() {
            continue;
        }
        let digest_prefix = m
            .digest
            .trim()
            .trim_start_matches("sha256:")
            .chars()
            .take(12)
            .collect::<String>();
        models.push(CatalogModel {
            title: title_for(&name, &m.details.parameter_size),
            purpose: purpose_for(&m.capabilities, &name),
            size: format_size(m.size),
            digest_prefix,
            id: name,
        });
    }
    models.sort_by(|a, b| a.id.cmp(&b.id));
    models.dedup_by(|a, b| a.id == b.id);
    Ok(models)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CatalogSource {
    OllamaLibrary,
    HuggingFaceGguf,
}

impl CatalogSource {
    pub fn cache_name(self) -> &'static str {
        match self {
            Self::OllamaLibrary => "ollama-models.toml",
            Self::HuggingFaceGguf => "huggingface-gguf-models.toml",
        }
    }
    pub fn url(self) -> &'static str {
        match self {
            Self::OllamaLibrary => OLLAMA_LIBRARY_URL,
            Self::HuggingFaceGguf => HF_GGUF_MODELS_URL,
        }
    }
}

pub fn cache_path_for(source: CatalogSource) -> Option<std::path::PathBuf> {
    let base = dirs::cache_dir()?;
    let new_path = base.join("forgepath").join("ui").join("gtk4").join(source.cache_name());
    let old_path = base.join("forgepath").join(source.cache_name());
    if !new_path.exists() && old_path.exists() {
        if let Some(parent) = new_path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let _ = std::fs::rename(&old_path, &new_path).or_else(|_| {
            std::fs::copy(&old_path, &new_path).map(|_| ()).and_then(|_| std::fs::remove_file(&old_path))
        });
    }
    Some(new_path)
}

fn save_cache_to(path: &std::path::Path, models: &[CatalogModel]) -> Option<()> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).ok()?;
    }
    let mut out = String::from("# Cached model catalog. Auto-refreshed by Forgepath.\n");
    for model in models {
        let purpose = match model.purpose {
            Purpose::Coding => "coding",
            Purpose::Chat => "chat",
            Purpose::Images => "images",
        };
        out.push_str("\n[[models]]\n");
        out.push_str(&format!("id = {:?}\n", model.id));
        out.push_str(&format!("title = {:?}\n", model.title));
        out.push_str(&format!("purpose = {:?}\n", purpose));
        out.push_str(&format!("size = {:?}\n", model.size));
        out.push_str(&format!("digest_prefix = {:?}\n", model.digest_prefix));
    }
    std::fs::write(path, out).ok()?;
    Some(())
}

pub fn load_for(source: CatalogSource) -> Vec<CatalogModel> {
    let base = dirs::cache_dir().map(|dir| dir.join("forgepath"));
    let new_path = base.as_ref().map(|b| b.join("ui").join("gtk4").join(source.cache_name()));
    let old_path = base.as_ref().map(|b| b.join(source.cache_name()));

    let read_models = |path: &std::path::Path| -> Option<Vec<CatalogModel>> {
        let text = std::fs::read_to_string(path).ok()?;
        let parsed = toml::from_str::<Catalog>(&text).ok()?;
        (!parsed.models.is_empty()).then_some(parsed.models)
    };

    if let Some(path) = new_path.as_ref() {
        if let Some(models) = read_models(path) {
            return models;
        }
    }
    if let Some(path) = old_path.as_ref() {
        if let Some(models) = read_models(path) {
            // Best-effort migration to the new location.
            if let Some(new_path) = new_path.as_ref() {
                let _ = save_cache_to(new_path, &models);
            }
            return models;
        }
    }
    if source == CatalogSource::OllamaLibrary {
        if let Some(path) = new_path.as_ref() {
            let _ = save_cache_to(path, &bundled());
        }
        return bundled();
    }
    Vec::new()
}

fn compact_count(n: u64) -> String {
    if n >= 1_000_000 { format!("{:.1}M", n as f64 / 1_000_000.0) }
    else if n >= 1_000 { format!("{:.1}k", n as f64 / 1_000.0) }
    else { n.to_string() }
}

fn parse_hf_catalog(body: &str) -> Result<Vec<CatalogModel>, String> {
    let items: Vec<serde_json::Value> = serde_json::from_str(body).map_err(|e| e.to_string())?;
    let mut models = Vec::new();
    for item in items {
        let id = item.get("modelId").or_else(|| item.get("id")).and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
        if id.is_empty() { continue; }
        let downloads = item.get("downloads").and_then(|v| v.as_u64()).unwrap_or(0);
        let pipeline = item.get("pipeline_tag").and_then(|v| v.as_str()).unwrap_or("");
        let tags: Vec<String> = item.get("tags").and_then(|v| v.as_array()).map(|a| a.iter().filter_map(|x| x.as_str().map(str::to_string)).collect()).unwrap_or_default();
        let lower = id.to_lowercase();
        let purpose = if tags.iter().any(|t| t.contains("vision")) || lower.contains("vision") || lower.contains("llava") {
            Purpose::Images
        } else if lower.contains("coder") || lower.contains("code") || pipeline.contains("code") {
            Purpose::Coding
        } else {
            Purpose::Chat
        };
        let title = id.replace('/', " / ");
        let size = if downloads > 0 { format!("↓{}", compact_count(downloads)) } else { "?".into() };
        models.push(CatalogModel { id, title, purpose, size, digest_prefix: String::new() });
    }
    models.sort_by(|a, b| a.id.cmp(&b.id));
    models.dedup_by(|a, b| a.id == b.id);
    Ok(models)
}

#[cfg(feature = "gui")]
pub async fn refresh_remote(source: CatalogSource) -> Result<Vec<CatalogModel>, String> {
    use gtk4::gio::{Subprocess, SubprocessFlags};
    use std::ffi::OsStr;
    let url = source.url();
    let args = [
        "curl", "--disable", "--noproxy", "*", "--proto", "=http,https",
        "--silent", "--location", "--max-time", "20", "--max-filesize", "8388608",
        "--write-out", "\n%{http_code}", "--globoff",
        "--header", "Accept: application/json", "--", url,
    ];
    let argv: Vec<_> = args.iter().map(OsStr::new).collect();
    let process = Subprocess::newv(&argv, SubprocessFlags::STDOUT_PIPE).map_err(|e| e.to_string())?;
    let (stdout, _) = process.communicate_utf8_future(None).await.map_err(|e| e.to_string())?;
    if !process.is_successful() { return Err("curl failed".into()); }
    let (body, code) = stdout.as_deref().and_then(|output| output.rsplit_once('\n')).ok_or("invalid response")?;
    if code != "200" { return Err(format!("HTTP {code}")); }
    let models = match source {
        CatalogSource::OllamaLibrary => parse_remote_catalog(body)?,
        CatalogSource::HuggingFaceGguf => parse_hf_catalog(body)?,
    };
    if models.is_empty() { return Err("empty catalog".into()); }
    if let Some(path) = cache_path_for(source) { let _ = save_cache_to(&path, &models); }
    Ok(models)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn parses_remote_ollama_library_catalog() {
        let body = r#"{"models":[
            {"name":"qwen3:4b","size":2600000000,"digest":"sha256:abc123def456789","capabilities":["completion","tools"],"details":{"parameter_size":"4B"}},
            {"name":"llava:7b","size":4700000000,"digest":"def456abc123789","capabilities":["completion","vision"],"details":{"parameter_size":"7B"}}
        ]}"#;
        let models = parse_remote_catalog(body).expect("parse");
        assert_eq!(models.len(), 2);
        assert_eq!(models[0].id, "llava:7b");
        assert_eq!(models[0].digest_prefix, "def456abc123");
        assert_eq!(models[1].id, "qwen3:4b");
        assert_eq!(models[1].size, "2.6 GB");
        assert!(matches!(models[0].purpose, Purpose::Images));
        assert!(matches!(models[1].purpose, Purpose::Chat));
    }

    #[test]
    fn parses_huggingface_gguf_catalog() {
        let body = r#"[
            {"modelId":"TheBloke/CodeLlama-7B-GGUF","downloads":12345,"pipeline_tag":"text-generation","tags":["gguf","code"]},
            {"modelId":"mys/llava-gguf","downloads":99,"pipeline_tag":"image-text-to-text","tags":["gguf","vision"]}
        ]"#;
        let models = parse_hf_catalog(body).expect("parse");
        assert_eq!(models.len(), 2);
        assert_eq!(models[0].id, "TheBloke/CodeLlama-7B-GGUF");
        assert!(matches!(models[0].purpose, Purpose::Coding));
        assert_eq!(models[1].id, "mys/llava-gguf");
        assert!(matches!(models[1].purpose, Purpose::Images));
    }

    #[test]
    fn recommends_nearest_smaller_and_larger_variants_for_an_alias() {
        let catalog = bundled();
        let mut installed = InstalledModel::from_name("qwen2.5-coder:latest".into());
        installed.digest = Some("dae161e27b0e".into());
        let alternatives = variants(&catalog, &installed);
        assert_eq!(
            alternatives
                .smaller
                .iter()
                .map(|model| model.id.as_str())
                .collect::<Vec<_>>(),
            ["qwen2.5-coder:3b"]
        );
        assert_eq!(
            alternatives
                .larger
                .iter()
                .map(|model| model.id.as_str())
                .collect::<Vec<_>>(),
            ["qwen2.5-coder:14b", "qwen2.5-coder:32b"]
        );
    }

    #[test]
    fn groups_same_series_versions_as_related_variants() {
        let catalog = vec![
            CatalogModel { id: "glm-5.3:cloud".into(), title: "GLM 5.3".into(), purpose: Purpose::Chat, size: "-".into(), digest_prefix: "".into() },
            CatalogModel { id: "glm-5.4:cloud".into(), title: "GLM 5.4".into(), purpose: Purpose::Chat, size: "-".into(), digest_prefix: "".into() },
            CatalogModel { id: "glm-5.3-flash".into(), title: "GLM 5.3 Flash".into(), purpose: Purpose::Chat, size: "-".into(), digest_prefix: "".into() },
            CatalogModel { id: "llama3.2:3b".into(), title: "Llama 3.2 3B".into(), purpose: Purpose::Chat, size: "2 GB".into(), digest_prefix: "".into() },
            CatalogModel { id: "llama3.1:8b".into(), title: "Llama 3.1 8B".into(), purpose: Purpose::Chat, size: "4.7 GB".into(), digest_prefix: "".into() },
            CatalogModel { id: "qwen3:8b".into(), title: "Qwen3 8B".into(), purpose: Purpose::Chat, size: "5 GB".into(), digest_prefix: "".into() },
            CatalogModel { id: "kimi-k2.6".into(), title: "Kimi K2.6".into(), purpose: Purpose::Chat, size: "-".into(), digest_prefix: "".into() },
            CatalogModel { id: "kimi-k2.7-code".into(), title: "Kimi K2.7 Code".into(), purpose: Purpose::Chat, size: "-".into(), digest_prefix: "".into() },
            CatalogModel { id: "minimax-m3".into(), title: "Minimax M3".into(), purpose: Purpose::Chat, size: "-".into(), digest_prefix: "".into() },
            CatalogModel { id: "minimax-m3.1-flash".into(), title: "Minimax M3.1 Flash".into(), purpose: Purpose::Chat, size: "-".into(), digest_prefix: "".into() },
        ];
        let installed = InstalledModel::from_name("glm-5.3:cloud".into());
        let related = variants(&catalog, &installed);
        let ids: Vec<_> = related.other.iter().map(|m| m.id.as_str()).collect();
        assert!(ids.contains(&"glm-5.4:cloud"));
        assert!(ids.contains(&"glm-5.3-flash"));

        let installed = InstalledModel::from_name("llama3.2:3b".into());
        let related = variants(&catalog, &installed);
        let ids: Vec<_> = related.smaller.iter().chain(related.larger.iter()).chain(related.other.iter()).map(|m| m.id.as_str()).collect();
        assert!(ids.contains(&"llama3.1:8b"));
        assert!(!ids.contains(&"qwen3:8b"));

        let installed = InstalledModel::from_name("kimi-k2.6".into());
        let related = variants(&catalog, &installed);
        let ids: Vec<_> = related.smaller.iter().chain(related.larger.iter()).chain(related.other.iter()).map(|m| m.id.as_str()).collect();
        assert!(ids.contains(&"kimi-k2.7-code"));

        let installed = InstalledModel::from_name("minimax-m3".into());
        let related = variants(&catalog, &installed);
        let ids: Vec<_> = related.smaller.iter().chain(related.larger.iter()).chain(related.other.iter()).map(|m| m.id.as_str()).collect();
        assert!(ids.contains(&"minimax-m3.1-flash"));
    }

    #[test]
    fn bundled_catalog_excludes_installed_tags_and_matching_aliases() {
        let catalog = bundled();
        let unique: BTreeSet<_> = catalog.iter().map(|model| &model.id).collect();
        assert_eq!(unique.len(), catalog.len());
        assert!(catalog.iter().all(|model| model.digest_prefix.len() == 12
            && model
                .digest_prefix
                .bytes()
                .all(|byte| byte.is_ascii_hexdigit())));

        let candidate = catalog
            .iter()
            .find(|model| model.id == "qwen2.5-coder:7b")
            .unwrap();
        let installed = InstalledModel::from_name(candidate.id.clone());
        assert!(candidate.is_installed(&[installed]));

        let mut alias = InstalledModel::from_name("qwen2.5-coder:latest".into());
        alias.digest = Some(candidate.digest_prefix.clone());
        assert!(candidate.is_installed(&[alias]));
        assert!(!candidate.is_installed(&[InstalledModel::from_name("qwen2.5-coder:3b".into())]));
    }
}
