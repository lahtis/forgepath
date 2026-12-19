use std::{collections::BTreeMap, path::Path, process::Command, sync::mpsc::Sender};

use rusqlite::{Connection, params};
use serde::Deserialize;

const SOURCES: [(&str, &str, &str); 3] = [
    ("OpenRouter", "https://openrouter.ai/api/v1/models", "https://openrouter.ai/docs/api_reference/limits"),
    ("Groq", "https://console.groq.com/docs/rate-limits.md", "https://console.groq.com/docs/rate-limits"),
    ("Google AI Studio", "https://aistudio.google.com/docs/pricing.md", "https://aistudio.google.com/docs/pricing"),
];

#[derive(Default)]
pub struct Snapshot {
    pub checked_at: String,
    pub models: BTreeMap<String, String>,
}

pub enum Update {
    Cached(BTreeMap<String, Snapshot>),
    Fetching(&'static str),
    Updated(&'static str, Snapshot),
    Failed(&'static str, String),
    CacheError(String),
}

pub fn refresh(path: &Path, updates: Sender<Update>) {
    let cache = open_cache(path);
    match &cache {
        Ok(cache) => match read_cache(cache) {
            Ok(cached) => { let _ = updates.send(Update::Cached(cached)); }
            Err(error) => { let _ = updates.send(Update::CacheError(error.to_string())); }
        },
        Err(error) => { let _ = updates.send(Update::CacheError(error.clone())); }
    }
    for (provider, url, _) in SOURCES {
        if updates.send(Update::Fetching(provider)).is_err() {
            return;
        }
        let result = fetch(url).and_then(|body| match provider {
            "OpenRouter" => openrouter_models(&body),
            "Groq" => groq_models(&body),
            _ => google_models(&body),
        });
        match result {
            Ok(models) if !models.is_empty() => {
                let snapshot = Snapshot {
                    checked_at: gtk4::glib::DateTime::now_utc().ok()
                        .and_then(|time| time.format("%Y-%m-%d %H:%M UTC").ok())
                        .map_or_else(String::new, |time| time.to_string()),
                    models,
                };
                if let Ok(cache) = &cache {
                    if let Err(error) = write_cache(cache, provider, &snapshot) {
                        let _ = updates.send(Update::CacheError(error.to_string()));
                    }
                }
                let _ = updates.send(Update::Updated(provider, snapshot));
            }
            Ok(_) => { let _ = updates.send(Update::Failed(provider, "No free routes recognized in the source".into())); }
            Err(error) => { let _ = updates.send(Update::Failed(provider, error)); }
        }
    }
}

pub fn sources() -> impl Iterator<Item = (&'static str, &'static str)> {
    SOURCES.into_iter().map(|(name, _, reference)| (name, reference))
}

fn fetch(url: &str) -> Result<String, String> {
    let output = Command::new("curl")
        .args(["--disable", "--fail", "--silent", "--show-error", "--proto", "=https",
            "--connect-timeout", "6", "--max-time", "18", "--max-filesize", "8388608", "--", url])
        .output().map_err(|error| error.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_owned());
    }
    String::from_utf8(output.stdout).map_err(|error| error.to_string())
}

#[derive(Deserialize)]
struct RouterCatalog {
    data: Vec<RouterModel>,
}

#[derive(Deserialize)]
struct RouterModel {
    id: String,
    pricing: BTreeMap<String, serde_json::Value>,
}

fn openrouter_models(body: &str) -> Result<BTreeMap<String, String>, String> {
    let catalog: RouterCatalog = serde_json::from_str(body).map_err(|error| error.to_string())?;
    fn zero(value: &serde_json::Value) -> bool {
        value.as_f64().or_else(|| value.as_str()?.parse().ok()) == Some(0.0)
    }
    Ok(catalog.data.into_iter().filter(|model| {
        model.pricing.get("prompt").is_some_and(zero)
            && model.pricing.get("completion").is_some_and(zero)
            && model.pricing.values().filter(|value| !value.is_null()).all(zero)
    }).map(|model| (model.id, String::new())).collect())
}

fn groq_models(body: &str) -> Result<BTreeMap<String, String>, String> {
    // The published Markdown exposes the same default free-plan table as the docs page.
    let mut lines = body.lines().skip_while(|line| !line.contains("| MODEL ID | RPM | RPD | TPM | TPD |"));
    if lines.next().is_none() {
        return Err("Groq rate-limit table is missing".into());
    }
    Ok(lines.take_while(|line| line.starts_with('|')).filter_map(|line| {
        let cells: Vec<_> = line.trim_matches('|').split('|').map(str::trim).collect();
        let [model, rpm, rpd, tpm, tpd, ..] = cells.as_slice() else { return None };
        if !model.bytes().any(|byte| byte.is_ascii_alphabetic()) || rpm.parse::<u32>().is_err() {
            return None;
        }
        let limits = [(rpm, "RPM"), (rpd, "RPD"), (tpm, "TPM"), (tpd, "TPD")].into_iter()
            .filter(|(value, _)| value.bytes().any(|byte| byte.is_ascii_digit()))
            .map(|(value, unit)| format!("{value} {unit}"))
            .collect::<Vec<_>>().join(" · ");
        Some((model.to_string(), limits))
    }).collect())
}

fn google_models(body: &str) -> Result<BTreeMap<String, String>, String> {
    let mut models = BTreeMap::new();
    for section in body.split("\n## ").skip(1) {
        let Some((_, rest)) = section.split_once("[`") else { continue };
        let Some((id, _)) = rest.split_once("`](/docs/models/") else { continue };
        if id.is_empty() || !id.bytes().all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'.' | b'_')) {
            continue;
        }
        // Use the first pricing table for a model, before any Batch/Flex variants.
        let Some((_, table)) = section.split_once("<table>") else { continue };
        let Some((table, _)) = table.split_once("</table>") else { continue };
        if !table.contains("Free Tier") {
            continue;
        }
        let free = |kind: &str| table.split("<tr>").any(|row| {
            let Some((title, cells)) = row.split_once("price") else { return false };
            if !title.contains(kind) {
                return false;
            }
            cells.split_once("</t").and_then(|(_, cells)| cells.split_once('>'))
                .and_then(|(_, cells)| cells.split_once('>').map(|(_, value)| value))
                .and_then(|value| value.split_once("</t").map(|(value, _)| value.trim()))
                == Some("Free of charge")
        });
        if free("Input") && free("Output") {
            models.insert(id.into(), String::new());
        }
    }
    Ok(models)
}

fn open_cache(path: &Path) -> Result<Connection, String> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(|error| error.to_string())?;
    }
    let connection = Connection::open(path).map_err(|error| error.to_string())?;
    connection.execute_batch(
        "CREATE TABLE IF NOT EXISTS free_api_routes (
            provider TEXT NOT NULL, model TEXT NOT NULL, limits TEXT NOT NULL,
            checked_at TEXT NOT NULL, PRIMARY KEY (provider, model)
        );",
    ).map_err(|error| error.to_string())?;
    Ok(connection)
}

fn read_cache(cache: &Connection) -> rusqlite::Result<BTreeMap<String, Snapshot>> {
    let mut query = cache.prepare("SELECT provider, model, limits, checked_at FROM free_api_routes ORDER BY model")?;
    let records = query.query_map([], |row| {
        Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?, row.get::<_, String>(2)?, row.get::<_, String>(3)?))
    })?;
    let mut cached = BTreeMap::<String, Snapshot>::new();
    for record in records {
        let (provider, model, limits, checked_at) = record?;
        let snapshot = cached.entry(provider).or_default();
        snapshot.checked_at = checked_at;
        snapshot.models.insert(model, limits);
    }
    Ok(cached)
}

fn write_cache(cache: &Connection, provider: &str, snapshot: &Snapshot) -> rusqlite::Result<()> {
    let tx = cache.unchecked_transaction()?;
    tx.execute("DELETE FROM free_api_routes WHERE provider = ?1", [provider])?;
    {
        let mut insert = tx.prepare("INSERT INTO free_api_routes VALUES (?1, ?2, ?3, ?4)")?;
        for (model, limits) in &snapshot.models {
            insert.execute(params![provider, model, limits, snapshot.checked_at])?;
        }
    }
    tx.commit()
}
