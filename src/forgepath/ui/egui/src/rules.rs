use eframe::egui;
use toml_edit::{
    Array, ArrayOfTables, DocumentMut, ImDocument, InlineTable, Item, Table, Value, value,
};

const REFERENCE: &str = include_str!("../../../data/error-rules/openai-compatible.toml");

const STATUSES: &[(i64, &str, &str)] = &[
    (400, "Bad request", "INVALID_REQUEST"),
    (401, "Unauthorized", "AUTH_FAILED"),
    (402, "Payment required", "QUOTA_EXCEEDED"),
    (403, "Forbidden", "ACCESS_DENIED"),
    (404, "Not found", "NOT_FOUND"),
    (405, "Method not allowed", "METHOD_NOT_ALLOWED"),
    (408, "Request timeout", "TIMEOUT"),
    (409, "Conflict", "ALREADY_EXISTS"),
    (413, "Request too long", "REQUEST_TOO_LONG"),
    (414, "URI too long", "TEXT_TOO_LONG"),
    (422, "Unprocessable content", "INVALID_REQUEST"),
    (429, "Too many requests", "RATE_LIMIT_EXCEEDED"),
    (500, "Internal server error", "SERVICE_UNAVAILABLE"),
    (502, "Bad gateway", "SERVICE_UNAVAILABLE"),
    (503, "Service unavailable", "SERVICE_UNAVAILABLE"),
    (504, "Gateway timeout", "SERVICE_UNAVAILABLE"),
];

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub enum Template {
    Http,
    BodyCode,
    HttpAndBodyCode,
    MessageContains,
    HttpStatusSet,
    ProviderCodeSet,
}

#[derive(serde::Deserialize)]
pub(crate) struct TemplateDefinition {
    id: String,
    pub(crate) label: String,
    pub(crate) description: String,
    fields: Vec<TemplateField>,
    when: std::collections::BTreeMap<String, String>,
}

#[derive(serde::Deserialize)]
struct TemplateField {
    key: String,
    required: bool,
    min: Option<i64>,
    max: Option<i64>,
}

#[derive(serde::Deserialize)]
struct TemplateCatalog {
    schema_version: u32,
    templates: Vec<TemplateDefinition>,
}

static CATALOG: std::sync::LazyLock<TemplateCatalog> = std::sync::LazyLock::new(|| {
    let catalog: TemplateCatalog =
        serde_json::from_str(include_str!("../../../data/error-rule-templates.json"))
            .expect("bundled rule template catalog must parse");
    assert_eq!(
        catalog.schema_version, 1,
        "unsupported rule template schema"
    );
    catalog
});

impl TemplateDefinition {
    fn field(&self, key: &str) -> Option<&TemplateField> {
        self.fields.iter().find(|field| field.key == key)
    }
}

impl Template {
    #[cfg(test)]
    pub const ALL: [Self; 6] = [
        Self::Http,
        Self::BodyCode,
        Self::HttpAndBodyCode,
        Self::MessageContains,
        Self::HttpStatusSet,
        Self::ProviderCodeSet,
    ];

    pub(crate) fn catalog() -> impl Iterator<Item = (Self, &'static TemplateDefinition)> {
        CATALOG.templates.iter().filter_map(|definition| {
            let template = match definition.id.as_str() {
                "http" => Self::Http,
                "body_code" => Self::BodyCode,
                "http_and_body_code" => Self::HttpAndBodyCode,
                "message_contains" => Self::MessageContains,
                "status_set" => Self::HttpStatusSet,
                "provider_code_set" => Self::ProviderCodeSet,
                _ => return None,
            };
            Some((template, definition))
        })
    }

    fn definition(self) -> &'static TemplateDefinition {
        Self::catalog()
            .find_map(|(template, definition)| (template == self).then_some(definition))
            .expect("editor template must exist in the bundled catalog")
    }

    pub fn label(self) -> &'static str {
        &self.definition().label
    }

    pub fn from_conditions(when: Option<&toml::Value>) -> Option<Self> {
        let when = when?.as_table()?;
        Self::catalog().find_map(|(template, definition)| {
            let known = when.keys().all(|key| definition.when.contains_key(key));
            let complete = definition.when.keys().all(|key| {
                when.contains_key(key) || definition.field(key).is_some_and(|field| !field.required)
            });
            (known && complete).then_some(template)
        })
    }

    fn has_field(self, key: &str) -> bool {
        self.definition().field(key).is_some()
    }

    fn optional_status(self) -> bool {
        self.definition()
            .field("status")
            .is_some_and(|field| !field.required)
    }
}

#[derive(Clone)]
pub struct DraftRule {
    pub template: Template,
    id: String,
    status: String,
    custom_status: bool,
    body_code: String,
    condition_values: String,
    provider: String,
    pub code: String,
    before: Option<(usize, String)>,
    pub error: String,
}

impl DraftRule {
    pub fn new(template: Template) -> Self {
        Self {
            template,
            id: String::new(),
            status: String::new(),
            custom_status: false,
            body_code: String::new(),
            condition_values: String::new(),
            provider: String::new(),
            code: String::new(),
            before: None,
            error: String::new(),
        }
    }

    #[cfg(all(test, unix))]
    pub(crate) fn for_http_test(status: i64, code: &str) -> Self {
        let mut draft = Self::new(Template::Http);
        draft.status = status.to_string();
        draft.code = code.into();
        draft
    }

    pub fn fields(
        &mut self,
        ui: &mut egui::Ui,
        codes: &[String],
        rules: &[String],
        saved_order: Option<usize>,
    ) {
        egui::Grid::new("rule-fields").show(ui, |ui| {
            ui.label("Rule ID");
            ui.add_enabled(
                saved_order.is_none(),
                egui::TextEdit::singleline(&mut self.id)
                    .hint_text("Automatic")
                    .desired_width(155.0),
            );
            ui.end_row();

            if self.template.has_field("status") {
                ui.label("HTTP status");
                let label = if self.custom_status {
                    "Custom".into()
                } else if self.status.is_empty() && self.template.optional_status() {
                    "Any status".into()
                } else {
                    STATUSES
                        .iter()
                        .find(|(status, _, _)| status.to_string() == self.status)
                        .map_or_else(
                            || "Choose status".into(),
                            |(status, name, _)| format!("{status} {name}"),
                        )
                };
                egui::ComboBox::from_id_salt("http-status")
                    .selected_text(label)
                    .show_ui(ui, |ui| {
                        if self.template.optional_status()
                            && ui
                                .selectable_label(
                                    !self.custom_status && self.status.is_empty(),
                                    "Any status",
                                )
                                .clicked()
                        {
                            self.custom_status = false;
                            self.status.clear();
                        }
                        for (status, name, code) in STATUSES {
                            if ui
                                .selectable_label(
                                    !self.custom_status && self.status == status.to_string(),
                                    format!("{status} {name}"),
                                )
                                .clicked()
                            {
                                self.custom_status = false;
                                self.status = status.to_string();
                                if matches!(self.template, Template::Http) || self.code.is_empty() {
                                    self.code = (*code).into();
                                }
                            }
                        }
                        if ui.selectable_label(self.custom_status, "Custom").clicked() {
                            self.custom_status = true;
                            self.status.clear();
                        }
                    });
                ui.end_row();
                if self.custom_status {
                    ui.label("Status number");
                    ui.add(egui::TextEdit::singleline(&mut self.status).desired_width(75.0));
                    ui.end_row();
                }
            }

            if self.template.has_field("body_code") {
                ui.label("Body code");
                ui.add(egui::TextEdit::singleline(&mut self.body_code).desired_width(155.0));
                ui.end_row();
            }

            for field in &self.template.definition().fields {
                match field.key.as_str() {
                    "text_contains" => {
                        ui.label("Message contains");
                        ui.add(
                            egui::TextEdit::singleline(&mut self.condition_values)
                                .desired_width(180.0),
                        );
                        ui.end_row();
                    }
                    "status_in" => {
                        ui.label("HTTP statuses");
                        ui.add(
                            egui::TextEdit::singleline(&mut self.condition_values)
                                .hint_text("500, 502, 503")
                                .desired_width(180.0),
                        );
                        ui.end_row();
                    }
                    "body_code_in" => {
                        ui.label("Provider codes");
                        ui.add(
                            egui::TextEdit::multiline(&mut self.condition_values)
                                .hint_text("One code per line")
                                .desired_rows(3)
                                .desired_width(180.0),
                        );
                        ui.end_row();
                    }
                    _ => {}
                }
            }

            ui.label("Provider ID");
            ui.add(
                egui::TextEdit::singleline(&mut self.provider)
                    .hint_text("Any provider")
                    .desired_width(155.0),
            );
            ui.end_row();

            ui.label("Classification");
            let label = if self.code.is_empty() {
                "Choose classification"
            } else {
                &self.code
            };
            egui::ComboBox::from_id_salt("classification")
                .selected_text(label)
                .show_ui(ui, |ui| {
                    for code in codes {
                        ui.selectable_value(&mut self.code, code.clone(), code);
                    }
                });
            ui.end_row();

            ui.label("Priority");
            if let Some(order) = saved_order {
                ui.label(format!("Rule {order}"));
            } else {
                let label = self.before.as_ref().map_or_else(
                    || "Last rule".into(),
                    |(i, id)| format!("Before {} · {id}", i + 1),
                );
                egui::ComboBox::from_id_salt("priority")
                    .selected_text(label)
                    .show_ui(ui, |ui| {
                        ui.selectable_value(&mut self.before, None, "Last rule");
                        for (i, id) in rules.iter().enumerate() {
                            ui.selectable_value(
                                &mut self.before,
                                Some((i, id.clone())),
                                format!("Before {} · {id}", i + 1),
                            );
                        }
                    });
            }
            ui.end_row();
        });
    }

    fn conditions(&self) -> Result<InlineTable, String> {
        let mut when = InlineTable::new();
        if let Some(field) = self.template.definition().field("status")
            && (field.required || self.custom_status || !self.status.is_empty())
        {
            // Keep the HTTP-only rule form restricted to error responses.
            let minimum = field
                .min
                .unwrap_or(100)
                .max(if self.template == Template::Http {
                    400
                } else {
                    100
                });
            let maximum = field.max.unwrap_or(599);
            let status = self
                .status
                .trim()
                .parse::<i64>()
                .ok()
                .filter(|n| (minimum..=maximum).contains(n))
                .ok_or_else(|| format!("Choose an HTTP status between {minimum} and {maximum}"))?;
            when.insert("status", Value::from(status));
        }
        if self.template.has_field("body_code") {
            let code = self.body_code.trim();
            if code.is_empty() {
                return Err("Enter a provider error code".into());
            }
            when.insert("body_code", Value::from(code));
        }
        for field in &self.template.definition().fields {
            match field.key.as_str() {
                "text_contains" => {
                    let text = self.condition_values.trim();
                    if text.is_empty() {
                        return Err("Enter a message fragment".into());
                    }
                    when.insert("text_contains", Value::from(text));
                }
                "status_in" => {
                    let mut statuses = Array::new();
                    for item in self.condition_values.split(',') {
                        let status = item
                            .trim()
                            .parse::<i64>()
                            .ok()
                            .filter(|status| (400..=599).contains(status))
                            .ok_or(
                                "Enter comma-separated HTTP error statuses between 400 and 599",
                            )?;
                        statuses.push(status);
                    }
                    when.insert("status_in", Value::Array(statuses));
                }
                "body_code_in" => {
                    let mut codes = Array::new();
                    for code in self
                        .condition_values
                        .lines()
                        .map(str::trim)
                        .filter(|code| !code.is_empty())
                    {
                        codes.push(code);
                    }
                    if codes.is_empty() {
                        return Err("Enter at least one provider error code".into());
                    }
                    when.insert("body_code_in", Value::Array(codes));
                }
                _ => {}
            }
        }
        Ok(when)
    }

    pub fn insert(&self, source: &str) -> Result<(String, String), String> {
        let parsed = ImDocument::parse(source).map_err(|error| error.to_string())?;
        if parsed.get("schema_version").and_then(Item::as_integer) != Some(1) {
            return Err("Expected an error policy with schema_version = 1".into());
        }
        let rules = parsed.get("rule").ok_or("Missing rule array")?;
        let ids = rule_ids(rules)?;
        let when = self.conditions()?;
        let code = self.code.trim();
        if code.is_empty() {
            return Err("Choose a classification".into());
        }
        let base_id = if let Some(status) = when.get("status").and_then(Value::as_integer) {
            format!("http-{status}")
        } else {
            match self.template {
                Template::MessageContains => "message-contains",
                Template::HttpStatusSet => "http-status-set",
                Template::ProviderCodeSet => "provider-code-set",
                _ => "provider-error",
            }
            .into()
        };
        let mut id = self.id.trim().to_owned();
        if id.is_empty() {
            id = base_id.clone();
            for suffix in 2.. {
                if !ids.contains(&Some(id.as_str())) {
                    break;
                }
                id = format!("{base_id}-{suffix}");
            }
        } else if ids.contains(&Some(id.as_str())) {
            return Err(format!("Rule ID {id:?} already exists"));
        }
        let index = match &self.before {
            Some((index, expected)) if ids.get(*index) == Some(&Some(expected.as_str())) => *index,
            Some(_) => return Err("The priority target changed. Choose the priority again".into()),
            None => ids.len(),
        };

        let mut table = Table::new();
        table.insert("id", value(id.as_str()));
        let provider = self.provider.trim();
        if !provider.is_empty() {
            table.insert("provider", value(provider));
        }
        table.insert("when", value(when));
        table.insert("code", value(code));

        let mut document = if let Some(array) = rules.as_array_of_tables() {
            let at = match array.get(index) {
                Some(target) => {
                    target
                        .decor()
                        .prefix()
                        .and_then(|prefix| prefix.span())
                        .or_else(|| target.span())
                        .ok_or("Could not locate the priority target")?
                        .start
                }
                None => source.len(),
            };
            let mut insertion = DocumentMut::new();
            let mut array = ArrayOfTables::new();
            array.push(table);
            insertion["rule"] = Item::ArrayOfTables(array);
            let mut updated = source.to_owned();
            let line_start = if at == source.len() {
                at
            } else {
                source[..at].rfind('\n').map_or(0, |i| i + 1)
            };
            updated.insert_str(line_start, &format!("\n{insertion}\n"));
            updated
                .parse::<DocumentMut>()
                .map_err(|error| error.to_string())?
        } else {
            let mut document = parsed.into_mut();
            document["rule"]
                .as_array_mut()
                .ok_or("Missing rule array")?
                .insert(index, table.into_inline_table());
            document
        };

        ensure_policy(&mut document, code)?;

        Ok((document.to_string(), id))
    }
}

pub struct SavedForm {
    pub draft: DraftRule,
    edit: RuleEdit,
}

impl SavedForm {
    pub fn new(mut draft: DraftRule, source: &str, id: &str) -> Result<Self, String> {
        draft.id = id.into();
        draft.error.clear();
        Ok(Self {
            draft,
            edit: RuleEdit::open(source, id)?,
        })
    }

    pub fn restore(template: Template, source: &str, rule: &toml::Value) -> Result<Self, String> {
        let id = rule
            .get("id")
            .and_then(toml::Value::as_str)
            .ok_or("Missing rule ID")?;
        let when = rule.get("when").ok_or("Missing rule conditions")?;
        let get_str = |key| {
            when.get(key)
                .and_then(toml::Value::as_str)
                .unwrap_or_default()
        };
        let mut draft = DraftRule::new(template);
        draft.provider = rule
            .get("provider")
            .and_then(toml::Value::as_str)
            .unwrap_or_default()
            .into();
        draft.code = rule
            .get("code")
            .and_then(toml::Value::as_str)
            .unwrap_or_default()
            .into();
        if let Some(status) = when.get("status").and_then(toml::Value::as_integer) {
            draft.status = status.to_string();
            draft.custom_status = !STATUSES.iter().any(|(known, _, _)| *known == status);
        }
        draft.body_code = get_str("body_code").into();
        draft.condition_values = match template {
            Template::MessageContains => get_str("text_contains").into(),
            Template::HttpStatusSet => when
                .get("status_in")
                .and_then(toml::Value::as_array)
                .into_iter()
                .flatten()
                .map(ToString::to_string)
                .collect::<Vec<_>>()
                .join(", "),
            Template::ProviderCodeSet => when
                .get("body_code_in")
                .and_then(toml::Value::as_array)
                .into_iter()
                .flatten()
                .filter_map(toml::Value::as_str)
                .collect::<Vec<_>>()
                .join("\n"),
            _ => String::new(),
        };
        let reconstructed = format!("when = {}", draft.conditions()?)
            .parse::<toml::Value>()
            .map_err(|error| error.to_string())?;
        if reconstructed.get("when") != Some(when) {
            return Err("The rule conditions no longer match the template".into());
        }
        Self::new(draft, source, id)
    }

    pub fn matches_rule(&self, edit: &RuleEdit) -> bool {
        self.edit.matches_rule(edit)
    }

    pub fn apply(&mut self, source: &str) -> Result<String, String> {
        self.edit.fields.provider = self.draft.provider.trim().into();
        self.edit.fields.condition = self.draft.conditions()?.to_string();
        self.edit.fields.code.clone_from(&self.draft.code);
        self.edit.apply(source)
    }

    pub fn mark_applied(&mut self, source: &str) -> Result<(), String> {
        self.edit = RuleEdit::open(source, &self.edit.id)?;
        self.draft.error.clear();
        Ok(())
    }
}

#[derive(PartialEq, Eq, Clone)]
struct RuleFields {
    provider: String,
    condition: String,
    code: String,
}

impl RuleFields {
    fn read(rule: &dyn toml_edit::TableLike) -> Result<Self, String> {
        let condition = rule
            .get("when")
            .cloned()
            .and_then(|item| item.into_value().ok())
            .ok_or("Rule must have a when table")?;
        if !condition.is_inline_table() {
            return Err("Rule must have a when table".into());
        }
        Ok(Self {
            provider: rule
                .get("provider")
                .and_then(Item::as_str)
                .unwrap_or_default()
                .into(),
            condition: condition.to_string().trim().into(),
            code: rule
                .get("code")
                .and_then(Item::as_str)
                .unwrap_or_default()
                .into(),
        })
    }
}

pub struct RuleEdit {
    pub id: String,
    original: RuleFields,
    fields: RuleFields,
    pub error: String,
}

impl RuleEdit {
    pub fn open(source: &str, id: &str) -> Result<Self, String> {
        let mut document = source
            .parse::<DocumentMut>()
            .map_err(|error| error.to_string())?;
        let original = RuleFields::read(editable_rule(&mut document, id)?)?;
        Ok(Self {
            id: id.into(),
            fields: original.clone(),
            original,
            error: String::new(),
        })
    }

    pub fn matches_rule(&self, other: &Self) -> bool {
        self.original == other.original
    }

    pub fn has_changes(&self) -> bool {
        self.fields != self.original
    }

    #[cfg(all(test, unix))]
    pub(crate) fn set_condition_for_test(&mut self, condition: &str) {
        self.fields.condition = condition.into();
    }

    pub fn fields(&mut self, ui: &mut egui::Ui, codes: &[String]) {
        ui.vertical(|ui| {
            ui.label("Provider ID");
            ui.add(
                egui::TextEdit::singleline(&mut self.fields.provider)
                    .hint_text("Any provider")
                    .desired_width(220.0),
            );
            ui.label("Match conditions (TOML)");
            ui.add(
                egui::TextEdit::multiline(&mut self.fields.condition)
                    .code_editor()
                    .desired_rows(3)
                    .desired_width(250.0),
            );
            egui::ComboBox::from_id_salt("edit-classification")
                .selected_text(&self.fields.code)
                .show_ui(ui, |ui| {
                    for code in codes {
                        ui.selectable_value(&mut self.fields.code, code.clone(), code);
                    }
                });
            if !self.error.is_empty() {
                ui.colored_label(ui.visuals().error_fg_color, &self.error);
            }
        });
    }

    pub fn apply(&self, source: &str) -> Result<String, String> {
        let mut document = source
            .parse::<DocumentMut>()
            .map_err(|error| error.to_string())?;
        let rule = editable_rule(&mut document, &self.id)?;
        if RuleFields::read(rule)? != self.original {
            return Err("The rule changed in Policy TOML. Cancel and reopen it".into());
        }
        let provider = self.fields.provider.trim();
        if provider != self.original.provider {
            if provider.is_empty() {
                rule.remove("provider");
            } else {
                rule.insert("provider", value(provider));
            }
        }
        if self.fields.condition != self.original.condition {
            let input = format!("when = {}", self.fields.condition.trim());
            let mut parsed = input
                .parse::<DocumentMut>()
                .map_err(|error| error.to_string())?;
            if parsed.as_table().len() != 1 {
                return Err("Enter a single TOML condition table".into());
            }
            let conditions = parsed
                .remove("when")
                .filter(|item| {
                    item.as_inline_table()
                        .is_some_and(|table| !table.is_empty())
                })
                .ok_or("Enter a non-empty TOML condition table")?;
            rule.insert("when", conditions);
        }
        if self.fields.code != self.original.code {
            rule.insert("code", value(self.fields.code.as_str()));
            ensure_policy(&mut document, &self.fields.code)?;
        }
        Ok(document.to_string())
    }
}

fn editable_rule<'a>(
    document: &'a mut DocumentMut,
    id: &str,
) -> Result<&'a mut dyn toml_edit::TableLike, String> {
    let rules = document.get_mut("rule").ok_or("Missing rule array")?;
    let index = rule_index(rules, id)?;
    match rules {
        Item::ArrayOfTables(array) => array
            .get_mut(index)
            .map(|table| table as &mut dyn toml_edit::TableLike),
        Item::Value(Value::Array(array)) => array
            .get_mut(index)
            .and_then(Value::as_inline_table_mut)
            .map(|table| table as &mut dyn toml_edit::TableLike),
        _ => None,
    }
    .ok_or_else(|| "Expected a rule table".into())
}

fn ensure_policy(document: &mut DocumentMut, code: &str) -> Result<(), String> {
    let policies = document
        .entry("policy")
        .or_insert(Item::Table(Table::new()))
        .as_table_like_mut()
        .ok_or("Expected policy to be a TOML table")?;
    if !policies.contains_key(code) {
        let reference = REFERENCE
            .parse::<DocumentMut>()
            .expect("bundled policy must parse");
        let policy = reference["policy"]
            .get(code)
            .ok_or("This classification has no policy")?
            .clone();
        policies.insert(code, policy);
    }
    Ok(())
}

#[cfg(test)]
pub fn remove_policy(source: &str, code: &str) -> Result<String, String> {
    let policy = source
        .parse::<toml::Value>()
        .map_err(|error| error.to_string())?;
    let referenced = policy
        .get("rule")
        .and_then(toml::Value::as_array)
        .into_iter()
        .flatten()
        .chain(policy.get("fallback"))
        .any(|rule| rule.get("code").and_then(toml::Value::as_str) == Some(code));
    if referenced {
        return Err(format!("{code} is still used by a rule or fallback"));
    }
    let mut document = source
        .parse::<DocumentMut>()
        .map_err(|error| error.to_string())?;
    let policies = document
        .get_mut("policy")
        .and_then(Item::as_table_like_mut)
        .ok_or("Missing policy table")?;
    policies.remove(code);
    if policies.is_empty() {
        document["policy"] = Item::Table(Table::new());
    }
    Ok(document.to_string())
}

pub fn remove_fallback(source: &str) -> Result<String, String> {
    let mut document = source
        .parse::<DocumentMut>()
        .map_err(|error| error.to_string())?;
    document.remove("fallback");
    Ok(document.to_string())
}

pub fn remove_rule(source: &str, id: &str) -> Result<String, String> {
    let mut document = source
        .parse::<DocumentMut>()
        .map_err(|error| error.to_string())?;
    let rules = document.get_mut("rule").ok_or("Missing rule array")?;
    let index = rule_index(rules, id)?;
    if let Some(array) = rules.as_array_of_tables_mut() {
        array.remove(index);
        if array.is_empty() {
            *rules = value(Array::new());
        }
    } else if let Some(array) = rules.as_array_mut() {
        array.remove(index);
    }
    Ok(document.to_string())
}

fn rule_index(rules: &Item, id: &str) -> Result<usize, String> {
    let ids = rule_ids(rules)?;
    let mut matches = ids
        .iter()
        .enumerate()
        .filter(|(_, rule_id)| **rule_id == Some(id));
    let (index, _) = matches
        .next()
        .ok_or("Rule no longer exists in the TOML draft")?;
    if matches.next().is_some() {
        return Err("The TOML draft contains duplicate rule IDs".into());
    }
    Ok(index)
}

fn rule_ids(rules: &Item) -> Result<Vec<Option<&str>>, String> {
    if let Some(array) = rules.as_array_of_tables() {
        Ok(array
            .iter()
            .map(|table| table.get("id").and_then(Item::as_str))
            .collect())
    } else if let Some(array) = rules.as_array() {
        Ok(array
            .iter()
            .map(|item| {
                item.as_inline_table()
                    .and_then(|table| table.get("id"))
                    .and_then(Value::as_str)
            })
            .collect())
    } else {
        Err("Expected a rule array".into())
    }
}

pub fn reference_codes() -> Vec<String> {
    let reference = REFERENCE
        .parse::<toml::Value>()
        .expect("bundled policy must parse");
    reference["policy"]
        .as_table()
        .expect("bundled policy table")
        .keys()
        .cloned()
        .collect()
}

#[cfg(test)]
#[path = "tests/rules.rs"]
mod tests;
