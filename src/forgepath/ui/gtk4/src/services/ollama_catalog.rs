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
    let current = parameter_count(id);
    let mut variants = Variants {
        smaller: Vec::new(),
        larger: Vec::new(),
        other: Vec::new(),
    };
    let mut candidates: Vec<_> = catalog
        .iter()
        .filter(|candidate| split_tag(&candidate.id).0 == family && !candidate.matches(model))
        .collect();
    candidates.sort_by(|first, second| {
        parameter_count(&first.id)
            .unwrap_or_default()
            .total_cmp(&parameter_count(&second.id).unwrap_or_default())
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

pub fn cache_path() -> Option<std::path::PathBuf> {
    dirs::cache_dir().map(|dir| dir.join("forgepath").join("ollama-models.toml"))
}

pub fn bundled() -> Vec<CatalogModel> {
    toml::from_str::<Catalog>(BUNDLED_CATALOG_TOML)
        .expect("bundled Ollama model catalog must be valid TOML")
        .models
}

/// Load the Ollama model catalog from the user cache, falling back to the
/// bundled default. The cache file is `~/.cache/forgepath/ollama-models.toml`.
pub fn load() -> Vec<CatalogModel> {
    if let Some(path) = cache_path() {
        if let Ok(text) = std::fs::read_to_string(&path) {
            if let Ok(parsed) = toml::from_str::<Catalog>(&text) {
                if !parsed.models.is_empty() {
                    return parsed.models;
                }
            }
        } else {
            // Seed the cache with the bundled default so it can be updated.
            if let Some(parent) = path.parent() {
                let _ = std::fs::create_dir_all(parent);
            }
            let _ = std::fs::write(&path, BUNDLED_CATALOG_TOML);
        }
    }
    bundled()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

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
