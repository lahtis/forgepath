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

#[derive(Clone, Copy)]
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

    pub fn fields(&mut self, ui: &mut egui::Ui, codes: &[String], rules: &[String]) {
        egui::Grid::new("rule-fields").show(ui, |ui| {
            ui.label("Rule ID");
            ui.add(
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
            ui.end_row();
        });
    }

    pub fn insert(&self, source: &str) -> Result<(String, String), String> {
        let parsed = ImDocument::parse(source).map_err(|error| error.to_string())?;
        if parsed.get("schema_version").and_then(Item::as_integer) != Some(1) {
            return Err("Expected an error policy with schema_version = 1".into());
        }
        let rules = parsed.get("rule").ok_or("Missing rule array")?;
        let ids = rule_ids(rules)?;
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

        let policies = document
            .get_mut("policy")
            .and_then(Item::as_table_like_mut)
            .ok_or("Missing policy table")?;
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

        Ok((document.to_string(), id))
    }
}

pub fn remove_rule(source: &str, id: &str) -> Result<String, String> {
    let mut document = source
        .parse::<DocumentMut>()
        .map_err(|error| error.to_string())?;
    let rules = document.get_mut("rule").ok_or("Missing rule array")?;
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
