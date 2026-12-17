use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

pub const DEFAULTS_FILE_NAME: &str = "catalog_defaults.json";

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct TierDefault {
    pub id: String,
    pub label_en: String,
    pub label_fi: String,
}

impl TierDefault {
    pub fn label(&self, lang: crate::i18n::Lang) -> &str {
        match lang {
            crate::i18n::Lang::Fi if !self.label_fi.trim().is_empty() => &self.label_fi,
            _ if !self.label_en.trim().is_empty() => &self.label_en,
            _ => &self.id,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct CountryDefault {
    pub name_en: String,
    pub name_fi: String,
}

impl CountryDefault {
    pub fn label(&self, lang: crate::i18n::Lang) -> &str {
        match lang {
            crate::i18n::Lang::Fi if !self.label_fi().is_empty() => self.label_fi(),
            _ => self.label_en(),
        }
    }
    pub fn label_en(&self) -> &str { &self.name_en }
    pub fn label_fi(&self) -> &str { &self.name_fi }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct RegionDefault {
    pub id: String,
    pub label_en: String,
    pub label_fi: String,
}

impl RegionDefault {
    pub fn label(&self, lang: crate::i18n::Lang) -> &str {
        match lang {
            crate::i18n::Lang::Fi if !self.label_fi.trim().is_empty() => &self.label_fi,
            _ if !self.label_en.trim().is_empty() => &self.label_en,
            _ => &self.id,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct CatalogDefaults {
    #[serde(default)]
    pub default_tiers: Vec<TierDefault>,
    #[serde(default)]
    pub countries: Vec<CountryDefault>,
    #[serde(default)]
    pub regions: Vec<RegionDefault>,
}

impl CatalogDefaults {
    pub fn bundled() -> Self {
        let countries = include_str!("../../data/countries.tsv")
            .lines()
            .filter_map(|line| {
                let (en, fi) = line.split_once('\t')?;
                let en = en.trim();
                let fi = fi.trim();
                if en.is_empty() { return None; }
                Some(CountryDefault { name_en: en.to_owned(), name_fi: fi.to_owned() })
            })
            .collect();
        let regions = vec![
            RegionDefault { id: "africa".into(), label_en: "Africa".into(), label_fi: "Afrikka".into() },
            RegionDefault { id: "americas".into(), label_en: "Americas".into(), label_fi: "Amerikka".into() },
            RegionDefault { id: "asia".into(), label_en: "Asia".into(), label_fi: "Aasia".into() },
            RegionDefault { id: "europe".into(), label_en: "Europe".into(), label_fi: "Eurooppa".into() },
            RegionDefault { id: "oceania".into(), label_en: "Oceania".into(), label_fi: "Oseania".into() },
            RegionDefault { id: "local".into(), label_en: "Local".into(), label_fi: "Paikallinen".into() },
        ];
        let default_tiers = vec![
            TierDefault { id: "free".into(), label_en: "Free (free)".into(), label_fi: "Ilmainen (free)".into() },
            TierDefault { id: "trial".into(), label_en: "Trial".into(), label_fi: "Kokeilu (trial)".into() },
            TierDefault { id: "paid".into(), label_en: "Paid (paid)".into(), label_fi: "Maksullinen (paid)".into() },
            TierDefault { id: "pay_as_you_go".into(), label_en: "Pay as you go".into(), label_fi: "Käytön mukaan".into() },
            TierDefault { id: "free_and_pay_as_you_go".into(), label_en: "Free + pay as you go".into(), label_fi: "Ilmainen + käytön mukaan".into() },
            TierDefault { id: "local".into(), label_en: "Local (local)".into(), label_fi: "Paikallinen (local)".into() },
        ];
        Self { default_tiers, countries, regions }
    }

    pub fn normalized(mut self) -> Self {
        self.default_tiers.retain(|t| !t.id.trim().is_empty());
        for t in &mut self.default_tiers {
            t.id = t.id.trim().to_owned();
            t.label_en = t.label_en.trim().to_owned();
            t.label_fi = t.label_fi.trim().to_owned();
            if t.label_en.is_empty() { t.label_en = t.id.clone(); }
            if t.label_fi.is_empty() { t.label_fi = t.label_en.clone(); }
        }
        dedupe_by(&mut self.default_tiers, |t| t.id.clone());

        self.countries.retain(|c| !c.name_en.trim().is_empty() || !c.name_fi.trim().is_empty());
        for c in &mut self.countries {
            c.name_en = c.name_en.trim().to_owned();
            c.name_fi = c.name_fi.trim().to_owned();
            if c.name_en.is_empty() { c.name_en = c.name_fi.clone(); }
            if c.name_fi.is_empty() { c.name_fi = c.name_en.clone(); }
        }
        dedupe_by(&mut self.countries, |c| c.name_en.to_lowercase());

        self.regions.retain(|r| !r.id.trim().is_empty());
        for r in &mut self.regions {
            r.id = r.id.trim().to_owned();
            r.label_en = r.label_en.trim().to_owned();
            r.label_fi = r.label_fi.trim().to_owned();
            if r.label_en.is_empty() { r.label_en = r.id.clone(); }
            if r.label_fi.is_empty() { r.label_fi = r.label_en.clone(); }
        }
        dedupe_by(&mut self.regions, |r| r.id.clone());
        self
    }
}

fn dedupe_by<T, K: std::cmp::Ord>(items: &mut Vec<T>, key: fn(&T) -> K) {
    let mut seen = std::collections::BTreeSet::new();
    items.retain(|item| seen.insert(key(item)));
}

pub fn project_data_dir_candidates() -> Vec<PathBuf> {
    let mut out = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        out.push(cwd.join("src/forgepath/ui/gtk4/data"));
        out.push(cwd.join("data"));
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            out.push(dir.join("data"));
            out.push(dir.join("../../src/forgepath/ui/gtk4/data"));
        }
    }
    out
}

pub fn defaults_file_path() -> PathBuf {
    for dir in project_data_dir_candidates() {
        let candidate = dir.join(DEFAULTS_FILE_NAME);
        if candidate.is_file() {
            return candidate;
        }
    }
    // Prefer the repo's GTK4 data dir as the default save target when present.
    for dir in project_data_dir_candidates() {
        if dir.is_dir() {
            return dir.join(DEFAULTS_FILE_NAME);
        }
    }
    // Last resort: config dir.
    dirs::config_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join("forgepath/ui/gtk4/data")
        .join(DEFAULTS_FILE_NAME)
}

pub fn load_defaults() -> CatalogDefaults {
    let path = defaults_file_path();
    load_defaults_from(&path).unwrap_or_else(|_| CatalogDefaults::bundled())
}

pub fn load_defaults_from(path: &Path) -> Result<CatalogDefaults, String> {
    let raw = fs::read_to_string(path).map_err(|e| e.to_string())?;
    let parsed: CatalogDefaults = serde_json::from_str(&raw).map_err(|e| e.to_string())?;
    let normalized = parsed.normalized();
    if normalized.default_tiers.is_empty() && normalized.countries.is_empty() && normalized.regions.is_empty() {
        return Err("catalog defaults file is empty".to_owned());
    }
    Ok(normalized)
}

pub fn save_defaults(defaults: &CatalogDefaults) -> Result<PathBuf, String> {
    let path = defaults_file_path();
    save_defaults_to(&path, defaults)?;
    Ok(path)
}

pub fn save_defaults_to(path: &Path, defaults: &CatalogDefaults) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let normalized = defaults.clone().normalized();
    let raw = serde_json::to_string_pretty(&normalized).map_err(|e| e.to_string())?;
    fs::write(path, raw + "\n").map_err(|e| e.to_string())
}
