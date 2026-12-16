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

impl Template {
    pub const ALL: [Self; 6] = [
        Self::Http,
        Self::BodyCode,
        Self::HttpAndBodyCode,
        Self::MessageContains,
        Self::HttpStatusSet,
        Self::ProviderCodeSet,
    ];

    pub fn label(self) -> &'static str {
        match self {
            Self::Http => "HTTP status",
            Self::BodyCode => "Provider error code",
            Self::HttpAndBodyCode => "HTTP status and provider error code",
            Self::MessageContains => "Message contains",
            Self::HttpStatusSet => "HTTP status set",
            Self::ProviderCodeSet => "Provider code set",
        }
    }

    pub fn from_conditions(when: Option<&toml::Value>) -> Option<Self> {
        let mut keys: Vec<_> = when?.as_table()?.keys().map(String::as_str).collect();
        keys.sort_unstable();
        match keys.as_slice() {
            ["status"] => Some(Self::Http),
            ["body_code"] => Some(Self::BodyCode),
            ["body_code", "status"] => Some(Self::HttpAndBodyCode),
            ["text_contains"] | ["status", "text_contains"] => Some(Self::MessageContains),
            ["status_in"] => Some(Self::HttpStatusSet),
            ["body_code_in"] | ["body_code_in", "status"] => Some(Self::ProviderCodeSet),
            _ => None,
        }
    }

    fn has_status(self) -> bool {
        matches!(self, Self::Http | Self::HttpAndBodyCode) || self.optional_status()
    }

    fn has_body_code(self) -> bool {
        matches!(self, Self::BodyCode | Self::HttpAndBodyCode)
    }

    fn optional_status(self) -> bool {
        matches!(self, Self::MessageContains | Self::ProviderCodeSet)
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

            if self.template.has_status() {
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

            if self.template.has_body_code() {
                ui.label("Body code");
                ui.add(egui::TextEdit::singleline(&mut self.body_code).desired_width(155.0));
                ui.end_row();
            }

            match self.template {
                Template::MessageContains => {
                    ui.label("Message contains");
                    ui.add(
                        egui::TextEdit::singleline(&mut self.condition_values).desired_width(180.0),
                    );
                    ui.end_row();
                }
                Template::HttpStatusSet => {
                    ui.label("HTTP statuses");
                    ui.add(
                        egui::TextEdit::singleline(&mut self.condition_values)
                            .hint_text("500, 502, 503")
                            .desired_width(180.0),
                    );
                    ui.end_row();
                }
                Template::ProviderCodeSet => {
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
        if self.template.has_status()
            && (!self.template.optional_status() || self.custom_status || !self.status.is_empty())
        {
            let (minimum, message) =
                if self.template.has_body_code() || self.template.optional_status() {
                    (100, "Choose an HTTP status between 100 and 599")
                } else {
                    (400, "Choose an HTTP error status between 400 and 599")
                };
            let status = self
                .status
                .trim()
                .parse::<i64>()
                .ok()
                .filter(|n| (minimum..=599).contains(n))
                .ok_or(message)?;
            when.insert("status", Value::from(status));
        }
        if self.template.has_body_code() {
            let code = self.body_code.trim();
            if code.is_empty() {
                return Err("Enter a provider error code".into());
            }
            when.insert("body_code", Value::from(code));
        }
        match self.template {
            Template::MessageContains => {
                let text = self.condition_values.trim();
                if text.is_empty() {
                    return Err("Enter a message fragment".into());
                }
                when.insert("text_contains", Value::from(text));
            }
            Template::HttpStatusSet => {
                let mut statuses = Array::new();
                for item in self.condition_values.split(',') {
                    let status = item
                        .trim()
                        .parse::<i64>()
                        .ok()
                        .filter(|status| (400..=599).contains(status))
                        .ok_or("Enter comma-separated HTTP error statuses between 400 and 599")?;
                    statuses.push(status);
                }
                when.insert("status_in", Value::Array(statuses));
            }
            Template::ProviderCodeSet => {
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
mod tests {
    use super::*;

    #[test]
    fn adds_http_400_when_the_policy_table_is_missing() {
        let source = "schema_version = 1\nrule = []\n";
        let mut rule = DraftRule::new(Template::Http);
        rule.status = "400".into();
        rule.code = "INVALID_REQUEST".into();
        let (updated, _) = rule.insert(source).unwrap();
        let policy: toml::Value = updated.parse().unwrap();
        assert_eq!(policy["rule"][0]["when"]["status"].as_integer(), Some(400));
        assert_eq!(policy["rule"][0]["code"].as_str(), Some("INVALID_REQUEST"));
        assert!(policy["policy"]["INVALID_REQUEST"].is_table());

        let used = source.to_owned() + "[policy.INVALID_REQUEST]\n";
        let empty: toml::Value = remove_policy(&used, "INVALID_REQUEST")
            .unwrap()
            .parse()
            .unwrap();
        assert!(empty["policy"].as_table().unwrap().is_empty());
    }

    #[test]
    fn only_unused_classifications_can_be_removed() {
        assert!(remove_policy(crate::EXAMPLE, "UNKNOWN_ERROR").is_err());
        let source = remove_fallback(crate::EXAMPLE).unwrap();
        let updated: toml::Value = remove_policy(&source, "UNKNOWN_ERROR")
            .unwrap()
            .parse()
            .unwrap();
        assert!(updated["policy"].get("UNKNOWN_ERROR").is_none());
        assert!(updated["policy"].get("METHOD_NOT_ALLOWED").is_some());
    }

    #[test]
    fn saved_form_keeps_its_fields_and_updates_the_existing_rule() {
        let mut draft = DraftRule::new(Template::Http);
        draft.status = "500".into();
        draft.code = "UNKNOWN_ERROR".into();
        let (source, id) = draft.insert(crate::EXAMPLE).unwrap();
        let mut form = SavedForm::new(draft, &source, &id).unwrap();
        assert_eq!(form.draft.status, "500");
        assert_eq!(form.draft.code, "UNKNOWN_ERROR");

        form.draft.status = "503".into();
        let source = form.apply(&source).unwrap();
        form.mark_applied(&source).unwrap();
        form.draft.status = "504".into();
        let updated: toml::Value = form.apply(&source).unwrap().parse().unwrap();
        let rules = updated["rule"].as_array().unwrap();
        assert_eq!(rules.len(), 2);
        assert_eq!(rules[1]["id"].as_str(), Some(id.as_str()));
        assert_eq!(rules[1]["when"]["status"].as_integer(), Some(504));
    }

    #[test]
    fn editing_preserves_order_comments_and_untouched_conditions() {
        let source = r#"schema_version = 1

[[rule]]
id = "existing"
code = "AUTH_FAILED"
[rule.when]
# Keep this comment.
status = 401
body_code_in = ["bad_key", "revoked"]

[[rule]]
id = "second"
when = { status = 403 }
code = "AUTH_FAILED"

[policy.AUTH_FAILED]
"#;
        let mut edit = RuleEdit::open(source, "existing").unwrap();
        edit.fields.provider = "my-provider".into();
        edit.fields.code = "ACCESS_DENIED".into();
        let updated = edit.apply(source).unwrap();
        let parsed: toml::Value = updated.parse().unwrap();
        assert_eq!(parsed["rule"][0]["id"].as_str(), Some("existing"));
        assert_eq!(parsed["rule"][0]["provider"].as_str(), Some("my-provider"));
        assert_eq!(parsed["rule"][0]["code"].as_str(), Some("ACCESS_DENIED"));
        assert_eq!(parsed["rule"][1]["id"].as_str(), Some("second"));
        assert!(updated.contains("# Keep this comment."));
        assert!(parsed["policy"].get("ACCESS_DENIED").is_some());
        assert!(edit.apply(&updated).unwrap_err().contains("changed"));
    }

    #[test]
    fn editing_an_inline_rule_replaces_its_condition() {
        let source = r#"schema_version = 1
rule = [{ id = "existing", when = { status = 401 }, code = "AUTH_FAILED" }]
policy = { AUTH_FAILED = {} }
"#;
        let mut edit = RuleEdit::open(source, "existing").unwrap();
        edit.fields.condition = r#"{ status_in = [401, 403], text_contains = "invalid" }"#.into();
        let updated = edit.apply(source).unwrap();
        let parsed: toml::Value = updated.parse().unwrap();
        assert_eq!(
            parsed["rule"][0]["when"]["status_in"][1].as_integer(),
            Some(403)
        );
        assert_eq!(
            parsed["rule"][0]["when"]["text_contains"].as_str(),
            Some("invalid")
        );
    }

    #[test]
    fn new_templates_emit_supported_match_conditions() {
        for (template, input, status, expected) in [
            (
                Template::MessageContains,
                "endpoint is unavailable",
                "422",
                r#"{ status = 422, text_contains = "endpoint is unavailable" }"#,
            ),
            (
                Template::HttpStatusSet,
                "500, 502, 503",
                "",
                "{ status_in = [500, 502, 503] }",
            ),
            (
                Template::ProviderCodeSet,
                "insufficient_quota\ncredit_balance_exhausted",
                "",
                r#"{ body_code_in = ["insufficient_quota", "credit_balance_exhausted"] }"#,
            ),
        ] {
            let mut draft = DraftRule::new(template);
            draft.condition_values = input.into();
            draft.status = status.into();
            draft.code = "SERVICE_UNAVAILABLE".into();
            let (updated, _) = draft.insert(crate::EXAMPLE).unwrap();
            let value: toml::Value = updated.parse().unwrap();
            let reference: toml::Value = format!("when = {expected}").parse().unwrap();
            assert_eq!(
                value["rule"].as_array().unwrap().last().unwrap()["when"],
                reference["when"]
            );
        }
        let mut invalid = DraftRule::new(Template::HttpStatusSet);
        invalid.condition_values = "503, abc".into();
        assert!(
            invalid
                .insert(crate::EXAMPLE)
                .unwrap_err()
                .contains("comma-separated")
        );
    }

    #[test]
    fn inserts_specific_array_table_before_general_rule_with_comments_intact() {
        let source = r#"schema_version = 1

[[rule]]
id = "auth"
when = { status = 401 }
code = "AUTH_FAILED"

# Broad status match
[[rule]]
id = "generic-429"
code = "RATE_LIMIT_EXCEEDED"
[rule.when]
status = 429

[policy.AUTH_FAILED]
[policy.RATE_LIMIT_EXCEEDED]
"#;
        let mut draft = DraftRule::new(Template::HttpAndBodyCode);
        draft.status = "429".into();
        draft.body_code = "insufficient_quota".into();
        draft.provider = "my-provider".into();
        draft.code = "QUOTA_EXCEEDED".into();
        draft.before = Some((1, "generic-429".into()));
        let (updated, id) = draft.insert(source).unwrap();

        let value: toml::Value = updated.parse().unwrap();
        let rules = value["rule"].as_array().unwrap();
        assert_eq!(rules[0]["id"].as_str(), Some("auth"));
        assert_eq!(rules[1]["id"].as_str(), Some(id.as_str()));
        assert_eq!(rules[1]["provider"].as_str(), Some("my-provider"));
        assert_eq!(
            rules[1]["when"]["body_code"].as_str(),
            Some("insufficient_quota")
        );
        assert_eq!(rules[2]["id"].as_str(), Some("generic-429"));
        assert_eq!(rules[2]["when"]["status"].as_integer(), Some(429));
        assert_eq!(
            value["policy"]["QUOTA_EXCEEDED"]["cooldown"].as_str(),
            Some("max")
        );
        assert!(updated.contains("# Broad status match\n[[rule]]\nid = \"generic-429\""));
    }

    #[test]
    fn inserts_into_empty_inline_rule_array_and_keeps_custom_policy() {
        let source = "schema_version = 1\nrule = []\npolicy = { SERVICE_UNAVAILABLE = { cooldown = \"none\" } }\n";
        let mut draft = DraftRule::new(Template::Http);
        draft.status = "503".into();
        draft.code = "SERVICE_UNAVAILABLE".into();
        let (updated, _) = draft.insert(source).unwrap();
        let value: toml::Value = updated.parse().unwrap();
        assert_eq!(value["rule"][0]["when"]["status"].as_integer(), Some(503));
        assert_eq!(
            value["policy"]["SERVICE_UNAVAILABLE"]["cooldown"].as_str(),
            Some("none")
        );
    }

    #[test]
    fn requires_a_real_body_code_and_rejects_duplicate_ids() {
        let mut draft = DraftRule::new(Template::BodyCode);
        draft.code = "AUTH_FAILED".into();
        assert!(
            draft
                .insert(crate::EXAMPLE)
                .unwrap_err()
                .contains("provider error code")
        );
        draft.body_code = "invalid_api_key".into();
        draft.id = "http-method-not-allowed".into();
        assert!(
            draft
                .insert(crate::EXAMPLE)
                .unwrap_err()
                .contains("already exists")
        );
    }
}
