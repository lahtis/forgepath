use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

use rusqlite::{Connection, params};

use super::{free_api_routes::{self, PriceCache, RefreshScope}, settings::UiSettings};

type ModelKey = (String, String);
type TagsByModel = BTreeMap<ModelKey, BTreeSet<String>>;
pub type ModelCatalog = BTreeMap<String, (String, BTreeSet<String>)>;

// Inheritance uses direct tags as donors, so inherited tags cannot keep each other alive.
fn sync_shared_tags(
    transaction: &rusqlite::Transaction<'_>,
    includes: impl Fn(&str, &str) -> bool,
) -> rusqlite::Result<()> {
    transaction.execute(
        "CREATE TEMP TABLE IF NOT EXISTS shared_tag_recipients (
             provider TEXT NOT NULL, model TEXT NOT NULL, PRIMARY KEY (provider, model)
         ) WITHOUT ROWID", [],
    )?;
    {
        let mut query = transaction.prepare("SELECT provider, model FROM models")?;
        let models = query.query_map([], |row| Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?)))?;
        let mut insert = transaction.prepare("INSERT INTO shared_tag_recipients VALUES (?1, ?2)")?;
        for entry in models {
            let (provider, model) = entry?;
            if includes(&provider, &model) {
                insert.execute(params![provider, model])?;
            }
        }
    }
    transaction.execute(
        "DELETE FROM automatic_model_tags WHERE source = 'same_model'
         AND (provider, model) IN (SELECT provider, model FROM shared_tag_recipients)", [],
    )?;
    // Materialize the normalized keys so SQLite can index the donor join by base model.
    transaction.execute(
        "WITH model_keys AS (
            SELECT provider, model,
                CASE WHEN provider IN ('google-aistudio', 'gemini') AND substr(model, 1, 7) = 'models/'
                     THEN substr(model, 8) ELSE model END AS identity
            FROM models
         ), model_groups AS MATERIALIZED (
            SELECT provider, model, identity,
                CASE WHEN lower(substr(identity, -5)) IN (':free', '-free')
                     THEN substr(identity, 1, length(identity) - 5) ELSE identity END AS base_id
            FROM model_keys
         ), direct_tags AS (
            SELECT provider, model, tag FROM model_tags
            UNION
            SELECT provider, model, tag FROM automatic_model_tags WHERE source NOT IN ('model_id', 'same_model')
         ), donors AS MATERIALIZED (
            SELECT model_groups.base_id, model_groups.identity, direct_tags.provider, direct_tags.tag
            FROM direct_tags JOIN model_groups USING (provider, model)
            WHERE direct_tags.tag NOT IN (
                'free', 'free_tier', 'paid', 'api_pricing', 'cheap', 'affordable', 'expensive',
                'lowest_cost', 'typical_cost', 'highest_cost', 'local', 'european'
            )
         )
         INSERT OR IGNORE INTO automatic_model_tags (provider, model, tag, source, checked_at)
         SELECT recipient.provider, recipient.model, donors.tag, 'same_model', CURRENT_TIMESTAMP
         FROM shared_tag_recipients JOIN model_groups AS recipient USING (provider, model)
         JOIN donors ON donors.base_id = recipient.base_id
             AND (donors.provider <> recipient.provider OR donors.identity <> recipient.identity)
         WHERE NOT EXISTS (
            SELECT 1 FROM direct_tags
            WHERE provider = recipient.provider AND model = recipient.model AND tag = donors.tag
         )",
        [],
    )?;
    transaction.execute("DELETE FROM shared_tag_recipients", [])?;
    Ok(())
}

pub struct ModelHelpTags {
    connection: Connection,
    tags: TagsByModel,
    automatic_tags: TagsByModel,
    dirty: BTreeSet<ModelKey>,
}

impl ModelHelpTags {
    pub fn open(path: &Path, previous: &UiSettings) -> Result<Self, Box<dyn std::error::Error>> {
        if let Some(directory) = path.parent() {
            std::fs::create_dir_all(directory)?;
        }
        let mut connection = Connection::open(path)?;
        connection.pragma_update(None, "foreign_keys", true)?;
        let transaction = connection.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        let version: u32 = transaction.pragma_query_value(None, "user_version", |row| row.get(0))?;
        if version > 6 {
            return Err(format!("Unsupported cloud model database version: {version}").into());
        }
        if version < 2 {
            transaction.execute_batch(
                "CREATE TABLE IF NOT EXISTS models (
                    provider TEXT NOT NULL, model TEXT NOT NULL, provider_label TEXT NOT NULL,
                    PRIMARY KEY (provider, model)
                );
                CREATE TABLE IF NOT EXISTS model_tags (
                    provider TEXT NOT NULL, model TEXT NOT NULL, tag TEXT NOT NULL,
                    PRIMARY KEY (provider, model, tag)
                );
                ALTER TABLE models RENAME TO previous_models;
                ALTER TABLE model_tags RENAME TO previous_model_tags;
                CREATE TABLE providers (
                    id TEXT NOT NULL PRIMARY KEY,
                    label TEXT NOT NULL
                );
                CREATE TABLE models (
                    provider TEXT NOT NULL REFERENCES providers(id) ON DELETE CASCADE,
                    model TEXT NOT NULL,
                    PRIMARY KEY (provider, model)
                );
                CREATE TABLE tags (
                    id TEXT NOT NULL PRIMARY KEY
                );
                CREATE TABLE model_tags (
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    tag TEXT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
                    PRIMARY KEY (provider, model, tag),
                    FOREIGN KEY (provider, model) REFERENCES models(provider, model) ON DELETE CASCADE
                );
                CREATE INDEX model_tags_by_tag ON model_tags(tag);",
            )?;
            if version == 0 {
                let mut insert = transaction.prepare(
                    "INSERT OR IGNORE INTO previous_model_tags VALUES (?1, ?2, ?3)",
                )?;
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
            transaction.execute_batch(
                "INSERT INTO providers (id, label)
                 SELECT provider, COALESCE(MAX(NULLIF(provider_label, provider)), provider)
                 FROM previous_models GROUP BY provider;
                 INSERT OR IGNORE INTO providers (id, label)
                 SELECT DISTINCT provider, provider FROM previous_model_tags;
                 INSERT INTO models (provider, model)
                 SELECT provider, model FROM previous_models
                 UNION SELECT provider, model FROM previous_model_tags;
                 INSERT INTO tags (id) SELECT DISTINCT tag FROM previous_model_tags;
                 INSERT INTO model_tags (provider, model, tag)
                 SELECT provider, model, tag FROM previous_model_tags;
                 DROP TABLE previous_model_tags;
                 DROP TABLE previous_models;",
            )?;
            transaction.pragma_update(None, "user_version", 2)?;
        }
        if version < 3 {
            transaction.execute_batch(
                "CREATE TABLE selected_models (
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    PRIMARY KEY (provider, model),
                    FOREIGN KEY (provider, model) REFERENCES models(provider, model) ON DELETE CASCADE
                );",
            )?;
            transaction.pragma_update(None, "user_version", 3)?;
        }
        if version < 4 {
            transaction.execute_batch(
                "CREATE TABLE automatic_model_tags (
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    tag TEXT NOT NULL REFERENCES tags(id),
                    source TEXT NOT NULL,
                    checked_at TEXT NOT NULL,
                    PRIMARY KEY (provider, model, tag, source),
                    FOREIGN KEY (provider, model) REFERENCES models(provider, model) ON DELETE CASCADE
                );
                CREATE INDEX automatic_model_tags_by_source ON automatic_model_tags(source);",
            )?;
            transaction.pragma_update(None, "user_version", 4)?;
        }
        if version < 5 {
            transaction.execute_batch(
                "CREATE TABLE model_tag_refresh (
                    source TEXT PRIMARY KEY NOT NULL,
                    scope TEXT NOT NULL,
                    checked_at INTEGER NOT NULL,
                    details TEXT NOT NULL
                );",
            )?;
            transaction.pragma_update(None, "user_version", 5)?;
        }
        if version < 6 {
            transaction.execute_batch(
                "ALTER TABLE model_tag_refresh ADD COLUMN catalog TEXT NOT NULL DEFAULT '';
                 CREATE TABLE model_tag_pending (
                    source TEXT NOT NULL REFERENCES model_tag_refresh(source) ON DELETE CASCADE,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    PRIMARY KEY (source, provider, model),
                    FOREIGN KEY (provider, model) REFERENCES models(provider, model) ON DELETE CASCADE
                );",
            )?;
            transaction.pragma_update(None, "user_version", 6)?;
        }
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
        let automatic_tags = Self::load_automatic_tags(&connection)?;
        Ok(Self {
            connection,
            automatic_tags,
            tags,
            dirty: BTreeSet::new(),
        })
    }

    fn remember_models(connection: &mut Connection, catalog: &ModelCatalog, includes: impl Fn(&str, &str) -> bool) -> rusqlite::Result<()> {
        let transaction = connection.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        {
            let mut upsert_provider = transaction.prepare(
                "INSERT INTO providers (id, label) VALUES (?1, ?2)
                 ON CONFLICT (id) DO UPDATE SET label = excluded.label
                 WHERE providers.label <> excluded.label",
            )?;
            let mut insert_model = transaction.prepare(
                "INSERT OR IGNORE INTO models (provider, model) VALUES (?1, ?2)",
            )?;
            let mut queue_tags = transaction.prepare(
                "INSERT OR IGNORE INTO model_tag_pending (source, provider, model)
                 SELECT source, ?1, ?2 FROM model_tag_refresh",
            )?;
            for (provider, (label, models)) in catalog {
                upsert_provider.execute(params![provider, label])?;
                for model in models {
                    if insert_model.execute(params![provider, model])? != 0 {
                        queue_tags.execute(params![provider, model])?;
                    }
                }
            }
            let mut query = transaction.prepare("SELECT provider, model FROM models")?;
            let models = query.query_map([], |row| {
                Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
            })?;
            transaction.execute("INSERT OR IGNORE INTO tags (id) VALUES ('free_tier')", [])?;
            let mut mark_free = transaction.prepare(
                "INSERT OR IGNORE INTO automatic_model_tags (provider, model, tag, source, checked_at)
                 VALUES (?1, ?2, 'free_tier', 'model_id', CURRENT_TIMESTAMP)",
            )?;
            for model in models {
                let (provider, model) = model?;
                if includes(&provider, &model) && free_api_routes::model_id_marks_free(&model) {
                    mark_free.execute(params![provider, model])?;
                }
            }
        }
        transaction.commit()
    }

    pub fn models(&self) -> rusqlite::Result<ModelCatalog> {
        let mut query = self.connection.prepare(
            "SELECT models.provider, models.model, providers.label FROM models
             JOIN providers ON providers.id = models.provider
             ORDER BY models.provider, models.model",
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

    fn load_automatic_tags(connection: &Connection) -> rusqlite::Result<TagsByModel> {
        let mut query = connection.prepare(
            "SELECT provider, model, tag FROM automatic_model_tags WHERE source <> 'model_id'",
        )?;
        let records = query.query_map([], |row| Ok(((row.get(0)?, row.get(1)?), row.get(2)?)))?;
        let mut tags = TagsByModel::new();
        for record in records {
            let (key, tag) = record?;
            tags.entry(key).or_default().insert(tag);
        }
        Ok(tags)
    }

    pub fn refresh_catalog(
        path: std::path::PathBuf,
        scope: RefreshScope,
        refresh_tags: bool,
        refresh_prices: bool,
        load_catalog: impl FnOnce() -> (ModelCatalog, Option<String>) + Send + 'static,
    ) -> std::sync::mpsc::Receiver<Vec<String>> {
        let (sender, receiver) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let errors = (|| -> Result<Vec<String>, Box<dyn std::error::Error>> {
                if scope.is_empty() {
                    return Ok(Vec::new());
                }
                // Hold the initial classification fixed across the price and tag stages.
                let prices = PriceCache::read(&path)?;
                let includes = |provider: &str, model: &str| scope.includes(&prices, provider, model);
                let mut errors = if refresh_prices {
                    free_api_routes::refresh_selected(&path, scope, &prices)
                } else {
                    Vec::new()
                };
                if refresh_tags {
                    let (mut catalog, google_key_env) = load_catalog();
                    catalog.retain(|provider, (_, models)| {
                        models.retain(|model| includes(provider, model));
                        !models.is_empty()
                    });
                    let mut connection = Connection::open(&path)?;
                    connection.pragma_update(None, "foreign_keys", true)?;
                    Self::remember_models(&mut connection, &catalog, includes)?;
                    let (_, tag_errors) = super::model_help_metadata::refresh(
                        // A scoped refresh covers existing models as well as newly queued ones.
                        &path, google_key_env.as_deref(), scope.is_all(), includes,
                    );
                    errors.extend(tag_errors);
                    let transaction = connection.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
                    sync_shared_tags(&transaction, includes)?;
                    transaction.commit()?;
                }
                Ok(errors)
            })().unwrap_or_else(|error| vec![error.to_string()]);
            let _ = sender.send(errors);
        });
        receiver
    }

    pub fn reload_automatic(&mut self) -> rusqlite::Result<()> {
        self.automatic_tags = Self::load_automatic_tags(&self.connection)?;
        Ok(())
    }

    pub fn automatic_tags(&self, key: &ModelKey) -> BTreeSet<String> {
        self.automatic_tags.get(key).cloned().unwrap_or_default()
    }

    pub fn display_tags(&self, key: &ModelKey) -> Vec<String> {
        let mut tags = self.tags(key);
        tags.extend(self.automatic_tags(key));
        // The pricing view supplies paid tags from the exact provider route.
        tags.remove("paid");
        tags.into_iter().collect()
    }

    pub fn matches_tag(&self, key: &ModelKey, mut matches: impl FnMut(&str) -> bool) -> bool {
        self.tags.get(key).into_iter().chain(self.automatic_tags.get(key))
            .flatten().any(|tag| tag != "paid" && matches(tag))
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
            let mut insert_tag = transaction.prepare("INSERT OR IGNORE INTO tags (id) VALUES (?1)")?;
            let mut insert = transaction.prepare("INSERT INTO model_tags (provider, model, tag) VALUES (?1, ?2, ?3)")?;
            for key in &self.dirty {
                delete.execute(params![key.0, key.1])?;
                for tag in &self.tags[key] {
                    insert_tag.execute([tag])?;
                    insert.execute(params![key.0, key.1, tag])?;
                }
            }
        }
        let automatic_tags = if self.dirty.is_empty() {
            None
        } else {
            sync_shared_tags(&transaction, |_, _| true)?;
            Some(Self::load_automatic_tags(&transaction)?)
        };
        transaction.commit()?;
        if let Some(automatic_tags) = automatic_tags {
            self.automatic_tags = automatic_tags;
        }
        self.dirty.clear();
        Ok(())
    }
}
