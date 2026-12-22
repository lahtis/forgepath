use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

use rusqlite::{params, Connection, TransactionBehavior};
use serde_json::Value;

use super::free_api_routes::{fetch, fetch_catalog};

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

const GOOGLE: &str = "https://generativelanguage.googleapis.com/v1beta/models";
const HUGGING_FACE: &str = "https://huggingface.co/api/models";
type ModelTags = BTreeSet<&'static str>;

fn gemini_id(id: &str) -> &str {
    id.strip_prefix("models/").unwrap_or(id)
}

fn google_models(key: &str) -> Result<BTreeMap<String, ModelTags>, Box<dyn std::error::Error>> {
    if !key
        .bytes()
        .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_'))
    {
        return Err("Invalid Gemini API key format".into());
    }
    let header = format!("x-goog-api-key: {key}");
    let mut models = BTreeMap::new();
    let mut seen_tokens = BTreeSet::new();
    let mut page_token = String::new();
    loop {
        let parameter = format!("pageToken={page_token}");
        let mut query = vec!["pageSize=1000"];
        if !page_token.is_empty() {
            query.push(&parameter);
        }
        let page: Value = serde_json::from_str(&fetch_catalog(GOOGLE, Some(&header), &query)?)?;
        let entries = page["models"]
            .as_array()
            .ok_or("Missing Gemini model list")?;
        for model in entries {
            let name = model["name"].as_str().ok_or("Missing Gemini model name")?;
            let methods = &model["supportedGenerationMethods"];
            let mut tags = ModelTags::new();
            for (method, tag) in [
                ("generateContent", "content_generation"),
                ("embedContent", "embeddings"),
                ("batchEmbedContents", "embeddings"),
            ] {
                if has_value(methods, method) {
                    tags.insert(tag);
                }
            }
            if model["thinking"].as_bool() == Some(true) {
                tags.insert("reasoning");
            }
            models.insert(gemini_id(name).to_owned(), tags);
        }
        let Some(next) = page["nextPageToken"]
            .as_str()
            .filter(|token| !token.is_empty())
        else {
            return Ok(models);
        };
        if !seen_tokens.insert(next.to_owned()) {
            return Err("Gemini returned a repeated page token".into());
        }
        page_token = next.to_owned();
    }
}

fn hugging_face_tags(model: &Value) -> ModelTags {
    let tags: &[&str] = match model["pipeline_tag"].as_str().unwrap_or_default() {
        "text-generation" | "text2text-generation" => &["text"],
        "text-classification" | "token-classification" | "zero-shot-classification" => {
            &["text", "classification"]
        }
        "feature-extraction" | "sentence-similarity" => &["embeddings"],
        "summarization" => &["text", "summarization"],
        "translation" => &["text", "translation"],
        "question-answering" => &["text", "question_answering"],
        "image-classification" => &["images", "image_input", "classification"],
        "object-detection" | "image-segmentation" => &["images", "image_input"],
        "image-text-to-text" | "visual-question-answering" | "image-to-text" => {
            &["images", "image_input", "text", "multimodal"]
        }
        "text-to-image" => &["text", "images", "image_output"],
        "text-to-video" => &["text", "video", "video_output"],
        "text-to-speech" => &["text", "audio", "audio_output", "text_to_speech"],
        "automatic-speech-recognition" => &["audio", "audio_input", "text", "speech_recognition"],
        _ => &[],
    };
    tags.iter().copied().collect()
}

fn hugging_face_models() -> Result<BTreeMap<String, ModelTags>, Box<dyn std::error::Error>> {
    let response: Value = serde_json::from_str(&fetch_catalog(
        HUGGING_FACE,
        None,
        &[
            "inference_provider=all",
            "sort=downloads",
            "direction=-1",
            "limit=1000",
            "expand=pipeline_tag",
        ],
    )?)?;
    let entries = response
        .as_array()
        .filter(|models| !models.is_empty())
        .ok_or("Missing Hugging Face model list")?;
    entries
        .iter()
        .map(|model| {
            let id = model["id"]
                .as_str()
                .ok_or("Missing Hugging Face repository ID")?;
            Ok((id.to_owned(), hugging_face_tags(model)))
        })
        .collect()
}

fn registry_model_tags(catalog: &Value, provider: &str, id: &str) -> ModelTags {
    let (registry_provider, id) = match provider {
        "google-aistudio" | "gemini" => ("google", gemini_id(id)),
        "openrouter" => return ModelTags::new(),
        _ => (provider, id),
    };
    let models = &catalog[registry_provider]["models"];
    models.get(id).map(registry_tags).unwrap_or_default()
}

fn save_tags(
    path: &Path,
    source: &str,
    model_tags: impl Fn(&str, &str) -> Option<ModelTags>,
) -> rusqlite::Result<()> {
    let mut db = Connection::open(path)?;
    db.busy_timeout(std::time::Duration::from_secs(2))?;
    db.pragma_update(None, "foreign_keys", true)?;
    let transaction = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
    {
        let mut query = transaction.prepare("SELECT provider, model FROM models")?;
        let models = query.query_map([], |row| {
            Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
        })?;
        let mut delete = transaction.prepare(
            "DELETE FROM automatic_model_tags WHERE provider = ?1 AND model = ?2 AND source = ?3",
        )?;
        let mut register = transaction.prepare("INSERT OR IGNORE INTO tags (id) VALUES (?1)")?;
        let mut insert = transaction.prepare(
            "INSERT INTO automatic_model_tags (provider, model, tag, source, checked_at)
             VALUES (?1, ?2, ?3, ?4, CURRENT_TIMESTAMP)",
        )?;
        for entry in models {
            let (provider, model) = entry?;
            let Some(tags) = model_tags(&provider, &model) else {
                continue;
            };
            delete.execute(params![provider, model, source])?;
            for tag in tags {
                register.execute([tag])?;
                insert.execute(params![provider, model, tag, source])?;
            }
        }
    }
    transaction.commit()
}

pub(super) fn refresh(path: &Path, google_key_env: Option<&str>) -> Vec<String> {
    let mut errors = Vec::new();
    let mut record = |source, result: Result<(), Box<dyn std::error::Error>>| {
        if let Err(error) = result {
            errors.push(format!("{source} — {error}"));
        }
    };

    record(
        MODELS_DEV,
        (|| {
            let catalog: Value = serde_json::from_str(&fetch(MODELS_DEV)?)?;
            if !catalog.as_object().is_some_and(|providers| {
                providers
                    .values()
                    .any(|provider| provider["models"].is_object())
            }) {
                return Err("Missing Models.dev provider catalog".into());
            }
            save_tags(path, MODELS_DEV, |provider, id| {
                Some(registry_model_tags(&catalog, provider, id))
            })?;
            Ok(())
        })(),
    );

    let mut hub_ids = BTreeMap::new();
    record(
        OPENROUTER,
        (|| {
            let catalog: Value = serde_json::from_str(&fetch(OPENROUTER)?)?;
            let entries = catalog["data"]
                .as_array()
                .filter(|models| !models.is_empty())
                .ok_or("Missing OpenRouter model list")?;
            let models: BTreeMap<_, _> = entries
                .iter()
                .filter_map(|model| Some((model["id"].as_str()?, model)))
                .collect();
            hub_ids.extend(models.iter().filter_map(|(&id, model)| {
                let repo = model["hugging_face_id"]
                    .as_str()
                    .filter(|repo| !repo.is_empty())?;
                Some((id.to_owned(), repo.to_owned()))
            }));
            save_tags(path, OPENROUTER, |provider, id| {
                if provider == "openrouter" {
                    return Some(
                        models
                            .get(id)
                            .map(|model| openrouter_tags(model))
                            .unwrap_or_default(),
                    );
                }
                None
            })?;
            Ok(())
        })(),
    );

    let key = google_key_env
        .into_iter()
        .chain(["GEMINI_API_KEY", "GOOGLE_API_KEY"])
        .filter_map(|name| std::env::var(name).ok())
        .find(|key| !key.trim().is_empty());
    record(
        GOOGLE,
        (|| {
            let key = key.ok_or("Gemini API key is unavailable")?;
            let models = google_models(key.trim())?;
            save_tags(path, GOOGLE, |provider, id| {
                if matches!(provider, "google-aistudio" | "gemini") {
                    return Some(models.get(gemini_id(id)).cloned().unwrap_or_default());
                }
                None
            })?;
            Ok(())
        })(),
    );

    record(
        HUGGING_FACE,
        (|| {
            let models = hugging_face_models()?;
            save_tags(path, HUGGING_FACE, |provider, id| {
                let id = if provider == "openrouter" {
                    hub_ids.get(id).map(String::as_str).unwrap_or(id)
                } else {
                    id
                };
                models.get(id).cloned()
            })?;
            Ok(())
        })(),
    );

    errors
}
