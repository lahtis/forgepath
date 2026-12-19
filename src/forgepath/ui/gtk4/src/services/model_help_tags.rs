use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

use rusqlite::{Connection, params};

use super::settings::UiSettings;

type ModelKey = (String, String);

pub struct ModelHelpTags {
    connection: Connection,
    tags: BTreeMap<ModelKey, BTreeSet<String>>,
    dirty: BTreeSet<ModelKey>,
}

impl ModelHelpTags {
    pub fn open(path: &Path, previous: &UiSettings) -> Result<Self, Box<dyn std::error::Error>> {
        if let Some(directory) = path.parent() {
            std::fs::create_dir_all(directory)?;
        }
        let mut connection = Connection::open(path)?;
        connection.execute_batch(
            "CREATE TABLE IF NOT EXISTS model_tags (
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                tag TEXT NOT NULL,
                PRIMARY KEY (provider, model, tag)
            );
            CREATE TABLE IF NOT EXISTS models (
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                provider_label TEXT NOT NULL,
                PRIMARY KEY (provider, model)
            );
            INSERT OR IGNORE INTO models (provider, model, provider_label)
            SELECT provider, model, provider FROM model_tags;",
        )?;
        let transaction = connection.transaction()?;
        let version: u32 = transaction.pragma_query_value(None, "user_version", |row| row.get(0))?;
        if version == 0 {
            {
                let mut insert = transaction.prepare("INSERT OR IGNORE INTO model_tags VALUES (?1, ?2, ?3)")?;
                for (provider, models) in &previous.cloud_model_tags {
                    for (model, tags) in models {
                        for tag in tags {
                            insert.execute(params![provider, model, tag])?;
                        }
                    }
                }
                for (provider, models) in &previous.cloud_model_role_tags {
                    for (model, roles) in models {
                        for role in roles {
                            let tag = format!("role:{}", role.label().to_ascii_lowercase());
                            insert.execute(params![provider, model, tag])?;
                        }
                    }
                }
            }
            transaction.pragma_update(None, "user_version", 1)?;
        }
        transaction.execute(
            "INSERT OR IGNORE INTO models (provider, model, provider_label)
             SELECT provider, model, provider FROM model_tags",
            [],
        )?;
        transaction.commit()?;
        let mut tags = BTreeMap::<ModelKey, BTreeSet<String>>::new();
        {
            let mut query = connection.prepare("SELECT provider, model, tag FROM model_tags")?;
            let records = query.query_map([], |row| Ok(((row.get(0)?, row.get(1)?), row.get(2)?)))?;
            for record in records {
                let (key, tag) = record?;
                tags.entry(key).or_default().insert(tag);
            }
        }
        Ok(Self { connection, tags, dirty: BTreeSet::new() })
    }

    pub fn remember_models(
        &mut self,
        catalog: &BTreeMap<String, (String, BTreeSet<String>)>,
    ) -> rusqlite::Result<()> {
        let transaction = self.connection.transaction()?;
        {
            let mut upsert = transaction.prepare(
                "INSERT INTO models (provider, model, provider_label) VALUES (?1, ?2, ?3)
                 ON CONFLICT (provider, model) DO UPDATE SET provider_label = excluded.provider_label
                 WHERE models.provider_label <> excluded.provider_label",
            )?;
            for (provider, (label, models)) in catalog {
                for model in models {
                    upsert.execute(params![provider, model, label])?;
                }
            }
        }
        transaction.commit()
    }

    pub fn models(&self) -> rusqlite::Result<BTreeMap<String, (String, BTreeSet<String>)>> {
        let mut query = self.connection.prepare(
            "SELECT provider, model, provider_label FROM models ORDER BY provider, model",
        )?;
        let rows = query.query_map([], |row| {
            Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?, row.get::<_, String>(2)?))
        })?;
        let mut providers = BTreeMap::<String, (String, BTreeSet<String>)>::new();
        for row in rows {
            let (provider, model, label) = row?;
            providers.entry(provider).or_insert_with(|| (label, BTreeSet::new())).1.insert(model);
        }
        Ok(providers)
    }

    pub fn matches_tag(&self, key: &ModelKey, matches: impl Fn(&str) -> bool) -> bool {
        self.tags.get(key).is_some_and(|tags| tags.iter().any(|tag| matches(tag)))
    }

    pub fn tags(&self, key: &ModelKey) -> BTreeSet<String> {
        self.tags.get(key).cloned().unwrap_or_default()
    }

    pub fn edit(&mut self, key: &ModelKey, edit: impl FnOnce(&mut BTreeSet<String>)) {
        edit(self.tags.entry(key.clone()).or_default());
        self.dirty.insert(key.clone());
    }

    pub fn save(&mut self) -> rusqlite::Result<()> {
        let transaction = self.connection.transaction()?;
        {
            let mut delete = transaction.prepare("DELETE FROM model_tags WHERE provider = ?1 AND model = ?2")?;
            let mut insert = transaction.prepare("INSERT INTO model_tags VALUES (?1, ?2, ?3)")?;
            for key in &self.dirty {
                delete.execute(params![key.0, key.1])?;
                for tag in &self.tags[key] {
                    insert.execute(params![key.0, key.1, tag])?;
                }
            }
        }
        transaction.commit()?;
        self.dirty.clear();
        Ok(())
    }
}
