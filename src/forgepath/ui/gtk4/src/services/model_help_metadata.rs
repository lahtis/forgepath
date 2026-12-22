use std::{collections::BTreeSet, path::Path};

use rusqlite::{params, Connection, TransactionBehavior};
use serde_json::Value;

use super::free_api_routes::fetch;

const MODELS_DEV: &str = "https://models.dev/api.json";
const OPENROUTER: &str = "https://openrouter.ai/api/v1/models?output_modalities=all";

fn has_value(values: &Value, value: &str) -> bool {
    values
        .as_array()
        .is_some_and(|items| items.iter().any(|item| item.as_str() == Some(value)))
}

fn add_modalities(tags: &mut BTreeSet<&'static str>, input: &Value, output: &Value) {
    for (modality, input_tag, output_tag, purpose) in [
        ("image", "image_input", "image_output", "images"),
        ("audio", "audio_input", "audio_output", "audio"),
        ("video", "video_input", "video_output", "video"),
    ] {
        if has_value(input, modality) {
            tags.extend([input_tag, purpose]);
        }
        if has_value(output, modality) {
            tags.extend([output_tag, purpose]);
        }
    }
    if has_value(input, "text") || has_value(output, "text") {
        tags.insert("text");
    }
    if [input, output]
        .into_iter()
        .any(|values| values.as_array().is_some_and(|items| items.len() > 1))
    {
        tags.insert("multimodal");
    }
}

fn registry_tags(model: &Value) -> BTreeSet<&'static str> {
    let mut tags = BTreeSet::new();
    add_modalities(
        &mut tags,
        &model["modalities"]["input"],
        &model["modalities"]["output"],
    );
    for (field, tag) in [
        ("tool_call", "tool_calling"),
        ("structured_output", "structured_output"),
        ("reasoning", "reasoning"),
        ("open_weights", "open_weights"),
    ] {
        if model[field].as_bool() == Some(true) {
            tags.insert(tag);
        }
    }
    tags
}

fn openrouter_tags(model: &Value) -> BTreeSet<&'static str> {
    let mut tags = BTreeSet::new();
    let architecture = &model["architecture"];
    add_modalities(
        &mut tags,
        &architecture["input_modalities"],
        &architecture["output_modalities"],
    );
    let parameters = &model["supported_parameters"];
    for (parameter, tag) in [
        ("tools", "tool_calling"),
        ("structured_outputs", "structured_output"),
        ("reasoning", "reasoning"),
    ] {
        if has_value(parameters, parameter) {
            tags.insert(tag);
        }
    }
    tags
}

fn refresh_source(path: &Path, source: &str) -> Result<(), Box<dyn std::error::Error>> {
    let catalog: Value = serde_json::from_str(&fetch(source)?)?;
    let openrouter = source == OPENROUTER;
    let router_models = if openrouter {
        let models = catalog["data"]
            .as_array()
            .filter(|models| !models.is_empty())
            .ok_or("Missing OpenRouter model list")?;
        models
            .iter()
            .filter_map(|model| Some((model["id"].as_str()?, model)))
            .collect::<std::collections::BTreeMap<_, _>>()
    } else {
        if !catalog.as_object().is_some_and(|providers| {
            providers
                .values()
                .any(|provider| provider["models"].is_object())
        }) {
            return Err("Missing Models.dev provider catalog".into());
        }
        Default::default()
    };

    let mut db = Connection::open(path)?;
    db.busy_timeout(std::time::Duration::from_secs(2))?;
    db.pragma_update(None, "foreign_keys", true)?;
    let transaction = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
    {
        let mut query = transaction.prepare("SELECT provider, model FROM models")?;
        let models = query.query_map([], |row| {
            Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
        })?;
        transaction.execute(
            "DELETE FROM automatic_model_tags WHERE source = ?1",
            [source],
        )?;
        let mut register = transaction.prepare("INSERT OR IGNORE INTO tags (id) VALUES (?1)")?;
        let mut insert = transaction.prepare(
            "INSERT INTO automatic_model_tags (provider, model, tag, source, checked_at)
             VALUES (?1, ?2, ?3, ?4, CURRENT_TIMESTAMP)",
        )?;
        for entry in models {
            let (provider, model) = entry?;
            let tags = match (openrouter, provider.as_str()) {
                (true, "openrouter") => router_models
                    .get(model.as_str())
                    .map(|model| openrouter_tags(model))
                    .unwrap_or_default(),
                (true, _) | (false, "openrouter") => continue,
                (false, provider) => {
                    let models = if provider == "google-aistudio" {
                        &catalog["google"]["models"]
                    } else {
                        &catalog[provider]["models"]
                    };
                    let registry_model = models.get(model.as_str()).or_else(|| {
                        let id = (provider == "google-aistudio")
                            .then_some(model.as_str())?
                            .strip_prefix("models/")?;
                        models.get(id)
                    });
                    registry_model.map(registry_tags).unwrap_or_default()
                }
            };
            for tag in tags {
                register.execute([tag])?;
                insert.execute(params![provider, model, tag, source])?;
            }
        }
    }
    transaction.commit()?;
    Ok(())
}

pub(super) fn refresh(path: &Path) -> Vec<String> {
    [MODELS_DEV, OPENROUTER]
        .into_iter()
        .filter_map(|source| {
            refresh_source(path, source)
                .err()
                .map(|error| format!("{source} — {error}"))
        })
        .collect()
}
