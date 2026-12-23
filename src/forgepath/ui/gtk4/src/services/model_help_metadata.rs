use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
use serde_json::Value;

use super::{
    free_api_routes::{fetch, fetch_catalog, fetch_optional_catalog},
    provider_catalog::configured_model_api_key,
};

const MODELS_DEV: &str = "https://models.dev/api.json";
const MODELS_DEV_SCOPE: &str = "all-model-types";
const OPENROUTER: &str = "https://openrouter.ai/api/v1/models?output_modalities=all";

fn has_value(values: &Value, value: &str) -> bool {
    values
        .as_array()
        .is_some_and(|items| items.iter().any(|item| item.as_str() == Some(value)))
}

fn add_modalities(tags: &mut ModelTags, input: &Value, output: &Value) {
    for (modality, input_tag, output_tag, purpose) in [
        ("image", "image_input", "image_output", "images"),
        ("audio", "audio_input", "audio_output", "audio"),
        ("video", "video_input", "video_output", "video"),
    ] {
        if has_value(input, modality) {
            tags.extend([input_tag.to_owned(), purpose.to_owned()]);
        }
        if has_value(output, modality) {
            tags.extend([output_tag.to_owned(), purpose.to_owned()]);
        }
    }
    if has_value(input, "text") || has_value(output, "text") {
        tags.insert("text".into());
    }
    if [input, output]
        .into_iter()
        .any(|values| values.as_array().is_some_and(|items| items.len() > 1))
    {
        tags.insert("multimodal".into());
    }
}

fn add_specialized_output(tags: &mut ModelTags, kind: &str) {
    let specialized: &[&str] = match kind {
        "embedding" | "embeddings" => &["embeddings"],
        "rerank" | "reranking" => &["rerank"],
        "speech" => &["audio", "audio_output", "text_to_speech"],
        "transcription" => &["audio", "audio_input", "speech_recognition"],
        _ => &[],
    };
    tags.extend(specialized.iter().map(|tag| (*tag).to_owned()));
}

fn registry_tags(model: &Value) -> ModelTags {
    let mut tags = BTreeSet::new();
    add_modalities(
        &mut tags,
        &model["modalities"]["input"],
        &model["modalities"]["output"],
    );
    if let Some(kind) = model["type"].as_str() {
        add_specialized_output(&mut tags, kind);
    }
    for (field, tag) in [
        ("tool_call", "tool_calling"),
        ("structured_output", "structured_output"),
        ("reasoning", "reasoning"),
        ("open_weights", "open_weights"),
    ] {
        if model[field].as_bool() == Some(true) {
            tags.insert(tag.to_owned());
        }
    }
    tags
}

fn openrouter_tags(model: &Value) -> ModelTags {
    let mut tags = BTreeSet::new();
    let architecture = &model["architecture"];
    add_modalities(
        &mut tags,
        &architecture["input_modalities"],
        &architecture["output_modalities"],
    );
    if let Some(outputs) = architecture["output_modalities"].as_array() {
        for kind in outputs.iter().filter_map(Value::as_str) {
            add_specialized_output(&mut tags, kind);
        }
    }
    let parameters = &model["supported_parameters"];
    for (parameter, tag) in [
        ("tools", "tool_calling"),
        ("structured_outputs", "structured_output"),
        ("reasoning", "reasoning"),
    ] {
        if has_value(parameters, parameter) {
            tags.insert(tag.to_owned());
        }
    }
    tags
}

const GOOGLE: &str = "https://generativelanguage.googleapis.com/v1beta/models";
const HUGGING_FACE: &str = "https://huggingface.co/api/models";
type ModelTags = BTreeSet<String>;
type ModelKey = (String, String);

fn gemini_id(id: &str) -> &str {
    id.strip_prefix("models/").unwrap_or(id)
}

fn google_header(key: &str) -> Result<String, &'static str> {
    if !key
        .bytes()
        .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.'))
    {
        return Err("Invalid Gemini API key format");
    }
    Ok(format!("x-goog-api-key: {key}"))
}

fn google_tags(model: &Value) -> ModelTags {
    let methods = &model["supportedGenerationMethods"];
    let mut tags = ModelTags::new();
    for (method, tag) in [
        ("generateContent", "content_generation"),
        ("embedContent", "embeddings"),
        ("batchEmbedContents", "embeddings"),
        ("asyncBatchEmbedContent", "embeddings"),
    ] {
        if has_value(methods, method) {
            tags.insert(tag.to_owned());
        }
    }
    if model["thinking"].as_bool() == Some(true) {
        tags.insert("reasoning".into());
    }
    tags
}

fn google_models(header: &str) -> Result<BTreeMap<String, ModelTags>, Box<dyn std::error::Error>> {
    let mut models = BTreeMap::new();
    let mut seen_tokens = BTreeSet::new();
    let mut page_token = String::new();
    loop {
        let parameter = format!("pageToken={page_token}");
        let mut query = vec!["pageSize=1000"];
        if !page_token.is_empty() {
            query.push(&parameter);
        }
        let page: Value = serde_json::from_str(&fetch_catalog(GOOGLE, Some(header), &query)?)?;
        let entries = page["models"]
            .as_array()
            .ok_or("Missing Gemini model list")?;
        for model in entries {
            let name = model["name"].as_str().ok_or("Missing Gemini model name")?;
            models.insert(gemini_id(name).to_owned(), google_tags(model));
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
        "text-generation" | "text2text-generation" | "fill-mask" => &["text"],
        "text-classification" | "token-classification" | "zero-shot-classification" => {
            &["text", "classification"]
        }
        "feature-extraction" | "sentence-similarity" => &["embeddings"],
        "text-ranking" => &["rerank"],
        "summarization" => &["text", "summarization"],
        "translation" => &["text", "translation"],
        "question-answering" => &["text", "question_answering"],
        "image-classification" => &["images", "image_input", "classification"],
        "object-detection" | "image-segmentation" => &["images", "image_input"],
        "image-text-to-text" | "visual-question-answering" | "image-to-text" => {
            &["images", "image_input", "text", "multimodal"]
        }
        "text-to-image" => &["text", "images", "image_output"],
        "image-to-image" => &["images", "image_input", "image_output"],
        "text-to-video" => &["text", "video", "video_output"],
        "image-to-video" => &["images", "image_input", "video", "video_output"],
        "image-text-to-video" => &["text", "images", "image_input", "video", "video_output"],
        "audio-to-audio" => &["audio", "audio_input", "audio_output"],
        "text-to-audio" => &["text", "audio", "audio_output"],
        "text-to-speech" => &["text", "audio", "audio_output", "text_to_speech"],
        "automatic-speech-recognition" => &["audio", "audio_input", "text", "speech_recognition"],
        _ => &[],
    };
    tags.iter().map(|tag| (*tag).to_owned()).collect()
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
        "fireworks" => ("fireworks-ai", id),
        "cloudflare" => ("cloudflare-workers-ai", id),
        "openrouter" => return ModelTags::new(),
        _ => (provider, id),
    };
    let models = &catalog[registry_provider]["models"];
    models.get(id).map(registry_tags).unwrap_or_default()
}

#[derive(Default)]
struct SourceCache {
    details: String,
    catalog: String,
    pending: Vec<ModelKey>,
}

fn source_cache(path: &Path, source: &str, scope: &str) -> rusqlite::Result<SourceCache> {
    let db = Connection::open(path)?;
    let mut cache: SourceCache = db
        .query_row(
            "SELECT details, CASE WHEN scope = ?2 THEN catalog ELSE '' END
         FROM model_tag_refresh WHERE source = ?1",
            params![source, scope],
            |row| {
                Ok(SourceCache {
                    details: row.get(0)?,
                    catalog: row.get(1)?,
                    pending: Vec::new(),
                })
            },
        )
        .optional()?
        .unwrap_or_default();
    let mut query =
        db.prepare("SELECT provider, model FROM model_tag_pending WHERE source = ?1")?;
    let records = query.query_map([source], |row| Ok((row.get(0)?, row.get(1)?)))?;
    cache.pending = records.collect::<rusqlite::Result<_>>()?;
    Ok(cache)
}

type SourceResult = Result<bool, Box<dyn std::error::Error>>;
type TagResults = BTreeMap<ModelKey, Option<ModelTags>>;

fn save_tags(
    path: &Path,
    source: &str,
    snapshot: Option<(&str, &str, &str)>,
    pending_results: &TagResults,
    includes: impl Fn(&str, &str) -> bool,
    model_tags: impl Fn(&str, &str) -> Option<ModelTags>,
) -> rusqlite::Result<()> {
    let mut db = Connection::open(path)?;
    db.busy_timeout(std::time::Duration::from_secs(2))?;
    db.pragma_update(None, "foreign_keys", true)?;
    let transaction = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
    {
        let mut delete = transaction.prepare(
            "DELETE FROM automatic_model_tags WHERE provider = ?1 AND model = ?2 AND source = ?3",
        )?;
        let mut register = transaction.prepare("INSERT OR IGNORE INTO tags (id) VALUES (?1)")?;
        let mut insert = transaction.prepare(
            "INSERT INTO automatic_model_tags (provider, model, tag, source, checked_at)
             VALUES (?1, ?2, ?3, ?4, CURRENT_TIMESTAMP)",
        )?;
        let mut finish = transaction.prepare(
            "DELETE FROM model_tag_pending WHERE source = ?1 AND provider = ?2 AND model = ?3",
        )?;
        let mut save_model =
            |provider: &str, model: &str, tags: Option<ModelTags>| -> rusqlite::Result<()> {
                if let Some(tags) = tags {
                    delete.execute(params![provider, model, source])?;
                    for tag in tags {
                        register.execute([&tag])?;
                        insert.execute(params![provider, model, tag, source])?;
                    }
                }
                finish.execute(params![source, provider, model])?;
                Ok(())
            };
        if snapshot.is_some() {
            let mut query = transaction.prepare("SELECT provider, model FROM models")?;
            let models = query.query_map([], |row| {
                Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
            })?;
            for entry in models {
                let (provider, model) = entry?;
                if includes(&provider, &model) {
                    save_model(&provider, &model, model_tags(&provider, &model))?;
                }
            }
        } else {
            for ((provider, model), tags) in pending_results {
                save_model(provider, model, tags.clone())?;
            }
        }
    }
    if let Some((scope, details, catalog)) = snapshot {
        transaction.execute(
            "INSERT INTO model_tag_refresh (source, scope, checked_at, details, catalog)
             VALUES (?1, ?2, unixepoch(), ?3, ?4)
             ON CONFLICT(source) DO UPDATE SET scope = excluded.scope,
                 checked_at = excluded.checked_at, details = excluded.details, catalog = excluded.catalog",
            params![source, scope, details, catalog],
        )?;
    }
    transaction.commit()
}

fn import_pending(
    path: &Path,
    source: &str,
    pending: Vec<ModelKey>,
    mut lookup: impl FnMut(&str, &str) -> Result<Option<ModelTags>, Box<dyn std::error::Error>>,
) -> SourceResult {
    let mut results = TagResults::new();
    let mut failure = None;
    for (provider, model) in pending {
        match lookup(&provider, &model) {
            Ok(tags) => {
                results.insert((provider, model), tags);
            }
            Err(error) => {
                failure = Some(error);
            }
        }
    }
    save_tags(path, source, None, &results, |_, _| true, |_, _| None)?;
    if let Some(error) = failure {
        return Err(error);
    }
    Ok(!results.is_empty())
}

fn fetch_model(
    url: &str,
    header: Option<&str>,
    query: &[&str],
) -> Result<Option<Value>, Box<dyn std::error::Error>> {
    fetch_optional_catalog(url, header, query)?
        .map(|body| serde_json::from_str(&body).map_err(Into::into))
        .transpose()
}

fn model_path(id: &str, segments: usize) -> bool {
    id.split('/').count() == segments
        && id.split('/').all(|part| {
            !matches!(part, "" | "." | "..")
                && part.bytes().all(|byte| {
                    byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.' | b':')
                })
        })
}

fn cached_catalog<T: serde::de::DeserializeOwned + Default>(
    catalog: &str,
) -> serde_json::Result<T> {
    if catalog.is_empty() {
        Ok(T::default())
    } else {
        serde_json::from_str(catalog)
    }
}

fn save_snapshot(
    path: &Path,
    source: &str,
    scope: &str,
    details: &str,
    catalog: &impl serde::Serialize,
    includes: impl Fn(&str, &str) -> bool,
    lookup: impl Fn(&str, &str) -> Option<ModelTags>,
) -> SourceResult {
    let catalog = serde_json::to_string(catalog)?;
    save_tags(
        path,
        source,
        Some((scope, details, &catalog)),
        &TagResults::new(),
        includes,
        lookup,
    )?;
    Ok(true)
}

type HubIds = BTreeMap<String, String>;
type CatalogTags = BTreeMap<String, ModelTags>;

fn hub_id(model: &Value) -> Option<&str> {
    model["hugging_face_id"]
        .as_str()
        .filter(|repo| model_path(repo, 2))
}

pub(super) fn refresh(
    path: &Path, google_key_env: Option<&str>, use_pending: bool,
    includes: impl Fn(&str, &str) -> bool + Copy,
) -> (bool, Vec<String>) {
    let mut errors = Vec::new();
    let mut updated = false;
    let mut record = |source, result: SourceResult| match result {
        Ok(changed) => updated |= changed,
        Err(error) => {
            // A lookup can fail after pending results for other models were saved.
            updated = true;
            errors.push(format!("{source} — {error}"));
        }
    };

    record(
        MODELS_DEV,
        (|| {
            let cache = source_cache(path, MODELS_DEV, MODELS_DEV_SCOPE)?;
            if use_pending && !cache.pending.is_empty() && !cache.catalog.is_empty() {
                let catalog: Value = cached_catalog(&cache.catalog)?;
                return import_pending(path, MODELS_DEV, cache.pending, |provider, id| {
                    Ok(Some(registry_model_tags(&catalog, provider, id)))
                });
            }
            let catalog: Value = serde_json::from_str(&fetch_catalog(MODELS_DEV, None, &["type=all"])?)?;
            if !catalog.as_object().is_some_and(|providers| {
                providers
                    .values()
                    .any(|provider| provider["models"].is_object())
            }) {
                return Err("Missing Models.dev provider catalog".into());
            }
            save_snapshot(path, MODELS_DEV, MODELS_DEV_SCOPE, "", &catalog, includes, |provider, id| {
                Some(registry_model_tags(&catalog, provider, id))
            })
        })(),
    );

    let mut hub_ids = HubIds::new();
    record(
        OPENROUTER,
        (|| {
            let cache = source_cache(path, OPENROUTER, "")?;
            hub_ids = cached_catalog(&cache.details)?;
            if use_pending && !cache.pending.is_empty() {
                let catalog: CatalogTags = cached_catalog(&cache.catalog)?;
                let header = std::env::var("OPENROUTER_API_KEY")
                    .ok()
                    .filter(|key| !key.trim().is_empty() && !key.contains(['\r', '\n']))
                    .map(|key| format!("Authorization: Bearer {}", key.trim()));
                return import_pending(path, OPENROUTER, cache.pending, |provider, id| {
                    if provider != "openrouter" || !model_path(id, 2) {
                        return Ok(None);
                    }
                    if let Some(tags) = catalog.get(id) {
                        return Ok(Some(tags.clone()));
                    }
                    let url = format!("https://openrouter.ai/api/v1/model/{id}");
                    let Some(payload) = fetch_model(&url, header.as_deref(), &[])? else {
                        return Ok(None);
                    };
                    let model = &payload["data"];
                    if model["id"].as_str() != Some(id) {
                        return Ok(None);
                    }
                    if let Some(repo) = hub_id(model) {
                        hub_ids.insert(id.to_owned(), repo.to_owned());
                    }
                    Ok(Some(openrouter_tags(model)))
                });
            }
            let payload: Value = serde_json::from_str(&fetch(OPENROUTER)?)?;
            let entries = payload["data"]
                .as_array()
                .filter(|models| !models.is_empty())
                .ok_or("Missing OpenRouter model list")?;
            let models: BTreeMap<_, _> = entries
                .iter()
                .filter_map(|model| Some((model["id"].as_str()?, model)))
                .collect();
            hub_ids = models
                .iter()
                .filter_map(|(&id, model)| Some((id.to_owned(), hub_id(model)?.to_owned())))
                .collect();
            let tags: CatalogTags = models
                .into_iter()
                .map(|(id, model)| (id.to_owned(), openrouter_tags(model)))
                .collect();
            let details = serde_json::to_string(&hub_ids)?;
            save_snapshot(path, OPENROUTER, "", &details, &tags, includes, |provider, id| {
                (provider == "openrouter").then(|| tags.get(id).cloned().unwrap_or_default())
            })
        })(),
    );

    let key = google_key_env
        .into_iter()
        .chain(["GEMINI_API_KEY", "GOOGLE_API_KEY"])
        .find_map(configured_model_api_key);
    record(
        GOOGLE,
        (|| {
            let key = key
                .as_deref()
                .ok_or("Gemini API key is unavailable")?
                .trim();
            let scope =
                gtk4::glib::compute_checksum_for_string(gtk4::glib::ChecksumType::Sha256, key)
                    .ok_or("Could not identify Gemini cache scope")?;
            let cache = source_cache(path, GOOGLE, scope.as_str())?;
            let header = google_header(key)?;
            if use_pending && !cache.pending.is_empty() {
                let tags: CatalogTags = cached_catalog(&cache.catalog)?;
                return import_pending(path, GOOGLE, cache.pending, |provider, id| {
                    let id = gemini_id(id);
                    if !matches!(provider, "google-aistudio" | "gemini") || !model_path(id, 1) {
                        return Ok(None);
                    }
                    if let Some(tags) = tags.get(id) {
                        return Ok(Some(tags.clone()));
                    }
                    let url = format!("{GOOGLE}/{id}");
                    let Some(model) = fetch_model(&url, Some(&header), &[])? else {
                        return Ok(None);
                    };
                    Ok((model["name"].as_str().map(gemini_id) == Some(id))
                        .then(|| google_tags(&model)))
                });
            }
            let tags = google_models(&header)?;
            save_snapshot(path, GOOGLE, scope.as_str(), "", &tags, includes, |provider, id| {
                matches!(provider, "google-aistudio" | "gemini")
                    .then(|| tags.get(gemini_id(id)).cloned().unwrap_or_default())
            })
        })(),
    );

    record(
        HUGGING_FACE,
        (|| {
            let cache = source_cache(path, HUGGING_FACE, "")?;
            let repo = |provider: &str, id: &str| {
                if provider == "openrouter" {
                    hub_ids.get(id).map(String::as_str).unwrap_or(id).to_owned()
                } else {
                    id.to_owned()
                }
            };
            if use_pending && !cache.pending.is_empty() {
                let tags: CatalogTags = cached_catalog(&cache.catalog)?;
                return import_pending(path, HUGGING_FACE, cache.pending, |provider, id| {
                    let repo = repo(provider, id);
                    if let Some(tags) = tags.get(&repo) {
                        return Ok(Some(tags.clone()));
                    }
                    if !model_path(&repo, 2) || repo.contains(':') {
                        return Ok(None);
                    }
                    let url = format!("{HUGGING_FACE}/{repo}");
                    let Some(model) = fetch_model(&url, None, &["expand=pipeline_tag"])? else {
                        return Ok(None);
                    };
                    Ok((model["id"].as_str() == Some(repo.as_str()))
                        .then(|| hugging_face_tags(&model)))
                });
            }
            let tags = hugging_face_models()?;
            save_snapshot(path, HUGGING_FACE, "", "", &tags, includes, |provider, id| {
                tags.get(&repo(provider, id)).cloned()
            })
        })(),
    );

    (updated, errors)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn imports_specialized_catalog_capabilities() {
        let catalog = json!({
            "fireworks-ai": {"models": {"accounts/fireworks/models/glm-5p3": {
                "tool_call": true, "structured_output": true
            }}},
            "cloudflare-workers-ai": {"models": {"@cf/openai/gpt-oss-120b": {
                "tool_call": true
            }}},
            "groq": {"models": {"whisper-large-v3": {"type": "transcription"}}}
        });
        assert!(registry_model_tags(&catalog, "fireworks", "accounts/fireworks/models/glm-5p3")
            .contains("structured_output"));
        assert!(registry_model_tags(&catalog, "cloudflare", "@cf/openai/gpt-oss-120b")
            .contains("tool_calling"));
        assert!(registry_model_tags(&catalog, "groq", "whisper-large-v3")
            .contains("speech_recognition"));

        let embedding = json!({"architecture": {
            "input_modalities": ["text"], "output_modalities": ["embeddings"]
        }});
        assert!(openrouter_tags(&embedding).contains("embeddings"));
        let speech = json!({"architecture": {"output_modalities": ["speech"]}});
        assert!(openrouter_tags(&speech).contains("audio_output"));

        assert!(hugging_face_tags(&json!({"pipeline_tag": "image-to-image"})).contains("image_input"));
        assert!(hugging_face_tags(&json!({"pipeline_tag": "text-ranking"})).contains("rerank"));
        assert!(google_tags(&json!({"supportedGenerationMethods": ["asyncBatchEmbedContent"]}))
            .contains("embeddings"));
    }

    #[test]
    fn accepts_dotted_gemini_keys_and_rejects_header_controls() {
        assert_eq!(google_header("fixture.part_two-42").unwrap(), "x-goog-api-key: fixture.part_two-42");
        assert!(google_header("fixture\r\nX-Header: value").is_err());
    }
}
