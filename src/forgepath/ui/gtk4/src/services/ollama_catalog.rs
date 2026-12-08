use serde::Deserialize;

use super::chat_models::InstalledModel;

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Purpose {
    Coding,
    Chat,
    Images,
}

#[derive(Deserialize)]
pub struct CatalogModel {
    pub id: String,
    pub title: String,
    pub purpose: Purpose,
    pub size: String,
    pub digest_prefix: String,
}

impl CatalogModel {
    pub fn is_installed(&self, installed: &[InstalledModel]) -> bool {
        installed.iter().any(|model| {
            model.name == self.id
                || model.digest.as_deref().is_some_and(|digest| {
                    digest
                        .trim_start_matches("sha256:")
                        .starts_with(&self.digest_prefix)
                })
        })
    }
}

#[derive(Deserialize)]
struct Catalog {
    models: Vec<CatalogModel>,
}

pub fn bundled() -> Vec<CatalogModel> {
    toml::from_str::<Catalog>(include_str!("../../data/ollama-models.toml"))
        .expect("bundled Ollama model catalog must be valid TOML")
        .models
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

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
