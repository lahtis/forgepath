use std::ffi::OsString;
use std::io::Write;
use std::process::{Command, Stdio};

use serde::{Deserialize, Serialize};

use crate::rules::Template;


#[derive(Clone, Default, Deserialize)]
#[serde(default)]
pub(crate) struct Case {
    pub(crate) status: String,
    pub(crate) provider: String,
    pub(crate) body_code: String,
    pub(crate) text: String,
}

#[derive(Deserialize)]
pub(crate) struct TestCatalog {
    pub(crate) group: Vec<TestGroup>,
}

#[derive(Deserialize)]
pub(crate) struct TestGroup {
    pub(crate) title: String,
    pub(crate) reference: String,
    pub(crate) description: Option<String>,
    pub(crate) cases: Vec<TestCase>,
}

#[derive(Deserialize)]
pub(crate) struct TestCase {
    pub(crate) name: String,
    pub(crate) expected: String,
    pub(crate) source: Option<String>,
    #[serde(flatten)]
    pub(crate) input: Case,
}

#[derive(Default, PartialEq)]
pub(crate) enum PolicyTab {
    #[default]
    Toml,
    TestCases,
    Providers,
    Packages,
    Archive,
    RuleTemplates,
}

#[derive(Deserialize)]
pub(crate) struct Outcome {
    #[serde(skip)]
    pub(crate) success_status: Option<u16>,
    pub(crate) rule_id: Option<String>,
    pub(crate) code: Option<String>,
    pub(crate) cooldown: Option<String>,
}

impl Outcome {
    pub(crate) fn summary(&self) -> String {
        if let Some(status) = self.success_status {
            return format!("HTTP {status} → Success");
        }
        match &self.code {
            Some(code) => format!(
                "{} → {} · Cooldown: {}",
                self.rule_id.as_deref().unwrap_or("Fallback"),
                code,
                self.cooldown.as_deref().unwrap_or("—"),
            ),
            None => "No matching rule".into(),
        }
    }
}

#[derive(Serialize)]
pub(crate) struct Input<'a> {
    pub(crate) status: Option<u16>,
    pub(crate) provider: Option<&'a str>,
    pub(crate) body_code: &'a str,
    pub(crate) text: &'a str,
}

#[derive(Serialize)]
pub(crate) struct Request<'a> {
    pub(crate) rules: &'a toml::Value,
    pub(crate) input: Input<'a>,
}

pub(crate) fn simulation_input(case: &Case) -> Result<Input<'_>, String> {
    let status = match case.status.trim() {
        "" => None,
        value => Some(
            value
                .parse::<u16>()
                .ok()
                .filter(|n| (100..=599).contains(n))
                .ok_or("HTTP status must be between 100 and 599")?,
        ),
    };
    let provider = case.provider.trim();
    Ok(Input {
        status,
        provider: (!provider.is_empty()).then_some(provider),
        body_code: case.body_code.trim(),
        text: &case.text,
    })
}

pub(crate) fn evaluate(program: &OsString, rules: &toml::Value, case: &Case) -> Result<Outcome, String> {
    let input = simulation_input(case)?;
    if let Some(status @ 200..=299) = input.status
        && case.body_code.trim().is_empty()
        && case.text.trim().is_empty()
    {
        return Ok(Outcome {
            success_status: Some(status),
            rule_id: None,
            code: None,
            cooldown: None,
        });
    }
    let request = serde_json::to_vec(&Request { rules, input })
    .map_err(|error| error.to_string())?;
    let mut child = Command::new(program)
        .args(["errors", "simulate"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("Could not start ForgePath: {error}"))?;
    let sent = child.stdin.take().expect("piped stdin").write_all(&request);
    let output = child
        .wait_with_output()
        .map_err(|error| error.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_owned());
    }
    sent.map_err(|error| error.to_string())?;
    serde_json::from_slice(&output.stdout).map_err(|error| error.to_string())
}

pub(crate) struct Run {
    pub(crate) case: Case,
    pub(crate) outcome: Result<Outcome, String>,
}

impl Run {
    pub(crate) fn result_text(&self) -> String {
        match &self.outcome {
            Ok(outcome) => outcome.summary(),
            Err(error) => format!("Simulation error: {error}"),
        }
    }

    pub(crate) fn clipboard_text(&self) -> String {
        format!(
            "HTTP status: {:?}\nProvider: {:?}\nBody code: {:?}\nMessage: {:?}\nResult: {}",
            self.case.status,
            self.case.provider,
            self.case.body_code,
            self.case.text,
            self.result_text(),
        )
    }
}

#[derive(Clone, Copy)]
pub(crate) enum PaletteItem {
    Rule(Template),
    Network,
    ListBuilder,
    ListFilter,
}

impl From<Template> for PaletteItem {
    fn from(template: Template) -> Self {
        Self::Rule(template)
    }
}

impl PaletteItem {
    pub(crate) fn label(&self) -> &'static str {
        match self {
            Self::Rule(template) => template.label(),
            Self::Network => "Network",
            Self::ListBuilder => "List builder",
            Self::ListFilter => "Checked items",
        }
    }
}

pub(crate) const TEMPLATE_POLICY: &str = "template-test-policy.toml";

pub(crate) struct TestRun {
    pub(crate) draft: String,
    pub(crate) started: usize,
}

#[derive(PartialEq)]
pub(crate) enum TestResult {
    Passed,
    Failed { expected: String, actual: String },
    Error,
}

impl TestResult {
    pub(crate) fn label(&self) -> &'static str {
        match self {
            Self::Passed => "Passed",
            Self::Failed { .. } => "Failed",
            Self::Error => "Simulation error",
        }
    }
}

