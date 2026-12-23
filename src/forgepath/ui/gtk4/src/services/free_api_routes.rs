use std::{collections::BTreeMap, path::Path, process::Command, sync::mpsc::Sender};

use rusqlite::{Connection, OptionalExtension, params};
use serde::Deserialize;

const SOURCES: [(&str, &str, &str); 3] = [
    ("OpenRouter", "https://openrouter.ai/api/v1/models", "https://openrouter.ai/docs/api_reference/limits"),
    ("Groq", "https://console.groq.com/docs/rate-limits.md", "https://console.groq.com/docs/rate-limits"),
    ("Google AI Studio", "https://aistudio.google.com/docs/pricing.md", "https://aistudio.google.com/docs/pricing"),
];

#[derive(Default)]
pub struct Snapshot {
    pub checked_at: String,
    pub model_checked_at: BTreeMap<String, String>,
    pub models: BTreeMap<String, FreeRoute>,
}

pub struct FreeRoute {
    pub name: String,
    pub limits: String,
}

const OPENROUTER_LIMITS: &str = "https://openrouter.ai/docs/api_reference/limits.md";
const GROQ_PRICING: &str = "https://console.groq.com/docs/models.md";

#[derive(Default)]
pub struct PaidSnapshot {
    pub checked_at: String,
    pub model_checked_at: BTreeMap<String, String>,
    pub models: BTreeMap<String, TokenPrice>,
    pub previous: BTreeMap<String, (String, String)>,
}

pub struct TokenPrice {
    pub name: String,
    pub input: String,
    pub output: String,
}

pub struct PriceObservation {
    pub checked_at: String,
    pub input: String,
    pub output: String,
    pub input_change: Option<String>,
    pub output_change: Option<String>,
}

pub fn price_history(path: &Path, provider: &str, model: &str) -> rusqlite::Result<Vec<PriceObservation>> {
    let cache = Connection::open_with_flags(path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let mut query = cache.prepare(
        "SELECT history.checked_at, history.input_usd_per_million, history.output_usd_per_million,
                changes.input_change, changes.output_change
         FROM paid_api_price_history AS history
         LEFT JOIN paid_api_price_changes AS changes ON changes.history_id = history.id
         WHERE history.provider = ?1 AND history.model = ?2 ORDER BY history.id",
    )?;
    let records = query.query_map(params![provider, model], |row| {
        Ok(PriceObservation {
            checked_at: row.get(0)?, input: row.get(1)?, output: row.get(2)?,
            input_change: row.get(3)?, output_change: row.get(4)?,
        })
    })?;
    records.collect()
}

pub fn display_token_price(price: &str) -> String {
    let cleaned = price.split(" · ").filter_map(google_token_amount).map(|amount| {
        let amount = amount.trim().trim_end_matches(|c: char| {
            c.is_whitespace() || matches!(c, ',' | '*' | '.' | '\\')
        });
        let amount = amount.replace(" / ", "/");
        for (marker, comparison) in [(" through ", "≤"), (" starting ", "≥")] {
            if let Some((price, date)) = amount.split_once(marker) {
                if let Some(date) = iso_price_date(date) {
                    if let Some(price) = price.strip_suffix(')') {
                        return format!("{price}; {comparison} {date})");
                    }
                    return format!("{price} ({comparison} {date})");
                }
            }
        }
        amount
    }).collect::<Vec<_>>().join(" · ");
    if cleaned.is_empty() { price.trim().to_owned() } else { cleaned }
}

#[derive(Default)]
pub struct EffectiveTokenPrice {
    pub current: Vec<String>,
    pub future: Vec<String>,
    pub dates: std::collections::BTreeSet<String>,
    pub terms: Vec<String>,
}

pub fn current_price_date() -> String {
    gtk4::glib::DateTime::now_utc().ok()
        .and_then(|time| time.format("%Y-%m-%d").ok())
        .map_or_else(String::new, |time| time.to_string())
}

pub fn effective_token_price(price: &str, date: &str) -> EffectiveTokenPrice {
    let mut result = EffectiveTokenPrice::default();
    let display = display_token_price(price);
    for line in display.split(" · ") {
        let amount = line.split_whitespace().next().unwrap_or_default();
        if dollar_amount(amount).is_none() {
            continue;
        }
        let terms = line[amount.len()..].trim();
        if let Some((_, end)) = terms.split_once("≤ ") {
            let end = end.trim_end_matches(')').trim();
            if !date.is_empty() && date > end {
                continue;
            }
        }
        if let Some((_, start)) = terms.split_once("≥ ") {
            let start = start.trim_end_matches(')').trim();
            if date.is_empty() || date < start {
                if !result.future.iter().any(|entry| entry == amount) {
                    result.future.push(amount.into());
                }
                result.dates.insert(start.into());
                if !terms.is_empty() {
                    result.terms.push(format!("{amount} {terms}"));
                }
                continue;
            }
        }
        if !result.current.iter().any(|entry| entry == amount) {
            result.current.push(amount.into());
        }
        if !terms.is_empty() {
            result.terms.push(format!("{amount} {terms}"));
        }
    }
    result
}

pub fn price_delta(previous: &str, current: &str) -> String {
    fn parse(price: &str) -> Option<(f64, &str)> {
        let amount = price.split_whitespace().next()?;
        Some((dollar_amount(amount)?, price[amount.len()..].trim()))
    }

    let previous = display_token_price(previous);
    let current = display_token_price(current);
    if previous == current {
        return if previous.is_empty() { "—" } else { "→ 0%" }.into();
    }
    let before: Vec<_> = previous.split(" · ").map(parse).collect();
    let after: Vec<_> = current.split(" · ").map(parse).collect();
    if before.len() != after.len() {
        return "↔ —".into();
    }
    let mut changes = Vec::new();
    for (before, after) in before.into_iter().zip(after) {
        let (Some((before, old_condition)), Some((after, new_condition))) = (before, after) else {
            return "↔ —".into();
        };
        if old_condition != new_condition {
            return "↔ —".into();
        }
        let change = if before == after {
            "→ 0%".into()
        } else if before == 0.0 {
            "↑ —".into()
        } else {
            let arrow = if after > before { '↑' } else { '↓' };
            let percent = (after / before - 1.0) * 100.0;
            format!("{arrow} {percent:+.2}%")
        };
        if !changes.contains(&change) {
            changes.push(change);
        }
    }
    changes.join(" · ")
}

fn iso_price_date(date: &str) -> Option<String> {
    let (month_day, year) = date.split_once(',')?;
    let (month, day) = month_day.split_once(' ')?;
    let month = ["January", "February", "March", "April", "May", "June", "July", "August",
        "September", "October", "November", "December"].iter().position(|name| *name == month)? + 1;
    let day: u32 = day.trim().parse().ok()?;
    let year: u32 = year.trim().parse().ok()?;
    Some(format!("{year:04}-{month:02}-{day:02}"))
}

pub enum Update {
    Cached(BTreeMap<String, Snapshot>),
    CachedPaid(BTreeMap<String, PaidSnapshot>),
    Fetching(&'static str),
    Updated(&'static str, Snapshot),
    UpdatedPaid(&'static str, PaidSnapshot),
    FailedPaid(&'static str, String),
    Failed(&'static str, String),
    CacheError(String),
}

#[derive(Clone, Copy)]
pub struct RefreshScope {
    pub free: bool,
    pub paid: bool,
    pub unknown: bool,
}

impl RefreshScope {
    pub const ALL: Self = Self { free: true, paid: true, unknown: true };

    pub fn is_empty(self) -> bool {
        !self.free && !self.paid && !self.unknown
    }

    pub fn is_all(self) -> bool {
        self.free && self.paid && self.unknown
    }

    pub fn includes(self, cache: &PriceCache, provider: &str, model: &str) -> bool {
        let (free, paid) = cache.model(provider, model);
        if free || model_id_marks_free(model) {
            self.free
        } else if paid.is_some() {
            self.paid
        } else {
            self.unknown
        }
    }
}

pub fn refresh(path: &Path, updates: Sender<Update>) {
    refresh_from(path, updates, RefreshScope::ALL, &PriceCache::default(), fetch);
}

pub fn refresh_selected(path: &Path, scope: RefreshScope, prices: &PriceCache) -> Vec<String> {
    let (sender, receiver) = std::sync::mpsc::channel();
    refresh_from(path, sender, scope, prices, fetch);
    receiver.into_iter().filter_map(|update| match update {
        Update::Failed(provider, error) | Update::FailedPaid(provider, error) => {
            Some(format!("{provider} — {error}"))
        }
        Update::CacheError(error) => Some(error),
        _ => None,
    }).collect()
}

fn refresh_from(
    path: &Path, updates: Sender<Update>, scope: RefreshScope,
    prices: &PriceCache, fetch: impl Fn(&str) -> Result<String, String>,
) {
    if scope.is_empty() {
        return;
    }
    let cache = open_cache(path);
    send_cached(&cache, &updates);
    for (provider, url, _) in SOURCES {
        let id = match provider {
            "OpenRouter" => "openrouter",
            "Groq" => "groq",
            _ => "gemini",
        };
        let includes = |model: &str| scope.includes(prices, id, model);
        if updates.send(Update::Fetching(provider)).is_err() {
            return;
        }
        let body = fetch(url);
        let groq_catalog = (provider == "Groq").then(|| fetch(GROQ_PRICING));
        let result = body.as_ref().map_err(Clone::clone).and_then(|body| match provider {
            "OpenRouter" => {
                let limits = fetch(OPENROUTER_LIMITS).ok()
                    .and_then(|document| openrouter_free_limits(&document));
                openrouter_models(body, limits.as_deref())
            }
            "Groq" => {
                let names = groq_catalog.as_ref().and_then(|catalog| catalog.as_ref().ok())
                    .map_or_else(BTreeMap::new, |catalog| {
                        groq_model_rows(catalog).map(|(id, name, _)| (id, name)).collect()
                    });
                groq_models(body, &names)
            }
            _ => google_models(body),
        });
        match result {
            Ok(mut models) if !models.is_empty() => {
                models.retain(|model, _| includes(model));
                let checked_at = checked_at();
                let snapshot = Snapshot {
                    model_checked_at: models.keys().map(|model| (model.clone(), checked_at.clone())).collect(),
                    checked_at,
                    models,
                };
                if let Ok(cache) = &cache {
                    if let Err(error) = write_cache(cache, provider, &snapshot, scope.is_all(), includes) {
                        let _ = updates.send(Update::CacheError(error.to_string()));
                    }
                }
                let _ = updates.send(Update::Updated(provider, snapshot));
            }
            Ok(_) => { let _ = updates.send(Update::Failed(provider, "No free routes recognized in the source".into())); }
            Err(error) => { let _ = updates.send(Update::Failed(provider, error)); }
        }
        let paid = if let Some(catalog) = groq_catalog {
            catalog.map(|body| groq_paid(&body))
        } else if provider == "OpenRouter" {
            body.and_then(|body| openrouter_paid(&body))
        } else {
            body.map(|body| google_paid(&body))
        };
        match paid {
            Ok(mut models) if !models.is_empty() => {
                models.retain(|model, _| includes(model));
                let checked_at = checked_at();
                let mut snapshot = PaidSnapshot {
                    model_checked_at: models.keys().map(|model| (model.clone(), checked_at.clone())).collect(),
                    checked_at,
                    models,
                    ..Default::default()
                };
                if let Ok(cache) = &cache {
                    match write_paid_cache(cache, provider, &snapshot, scope.is_all(), includes)
                        .and_then(|()| previous_paid_prices(cache, provider))
                    {
                        Ok(previous) => snapshot.previous = previous,
                        Err(error) => { let _ = updates.send(Update::CacheError(error.to_string())); }
                    }
                }
                let _ = updates.send(Update::UpdatedPaid(provider, snapshot));
            }
            Ok(_) => { let _ = updates.send(Update::FailedPaid(provider, "No token prices recognized in the source".into())); }
            Err(error) => { let _ = updates.send(Update::FailedPaid(provider, error)); }
        }
    }
}

pub fn load_cached(path: &Path, updates: Sender<Update>) {
    send_cached(&open_cache(path), &updates);
}

fn send_cached(cache: &Result<Connection, String>, updates: &Sender<Update>) {
    match cache {
        Ok(cache) => {
            match read_cache(cache) {
                Ok(cached) => { let _ = updates.send(Update::Cached(cached)); }
                Err(error) => { let _ = updates.send(Update::CacheError(error.to_string())); }
            }
            match read_paid_cache(cache) {
                Ok(cached) => { let _ = updates.send(Update::CachedPaid(cached)); }
                Err(error) => { let _ = updates.send(Update::CacheError(error.to_string())); }
            }
        }
        Err(error) => { let _ = updates.send(Update::CacheError(error.clone())); }
    }
}

fn checked_at() -> String {
    gtk4::glib::DateTime::now_utc().ok()
        .and_then(|time| time.format("%Y-%m-%d %H:%M UTC").ok())
        .map_or_else(String::new, |time| time.to_string())
}

pub fn paid_sources() -> impl Iterator<Item = (&'static str, &'static str)> {
    [
        ("OpenRouter", "https://openrouter.ai/api/v1/models"),
        ("Groq", "https://console.groq.com/docs/models"),
        ("Google AI Studio", "https://aistudio.google.com/docs/pricing"),
    ].into_iter()
}

pub fn sources() -> impl Iterator<Item = (&'static str, &'static str)> {
    SOURCES.into_iter().map(|(name, _, reference)| (name, reference))
}

pub(super) fn fetch(url: &str) -> Result<String, String> {
    fetch_catalog(url, None, &[])
}

pub(super) fn fetch_catalog(url: &str, header: Option<&str>, query: &[&str]) -> Result<String, String> {
    fetch_optional_catalog(url, header, query)?.ok_or_else(|| "HTTP 404".to_owned())
}

pub(super) fn fetch_optional_catalog(
    url: &str,
    header: Option<&str>,
    query: &[&str],
) -> Result<Option<String>, String> {
    use std::{io::Write, process::Stdio};

    let mut command = Command::new("curl");
    command.args(["--disable", "--fail", "--silent", "--show-error", "--proto", "=https",
        "--connect-timeout", "6", "--max-time", "18", "--max-filesize", "8388608",
        "--write-out", "%{http_code}"]);
    if !query.is_empty() {
        command.arg("--get");
        for parameter in query {
            command.args(["--data-urlencode", parameter]);
        }
    }
    if header.is_some() {
        command.args(["--header", "@-"]).stdin(Stdio::piped());
    }
    let mut child = command.args(["--", url]).stdout(Stdio::piped()).stderr(Stdio::piped())
        .spawn().map_err(|error| error.to_string())?;
    if let Some(header) = header {
        let mut stdin = child.stdin.take().expect("curl header stdin is piped");
        let _ = writeln!(stdin, "{header}");
    }
    let mut output = child.wait_with_output().map_err(|error| error.to_string())?;
    if output.stdout.ends_with(b"404") {
        return Ok(None);
    }
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_owned());
    }
    let body_len = output.stdout.len().checked_sub(3)
        .ok_or_else(|| "Missing HTTP response status".to_owned())?;
    output.stdout.truncate(body_len);
    String::from_utf8(output.stdout).map(Some).map_err(|error| error.to_string())
}

#[derive(Deserialize)]
struct RouterCatalog {
    data: Vec<RouterModel>,
}

#[derive(Deserialize)]
struct RouterModel {
    id: String,
    #[serde(default)]
    name: String,
    #[serde(default)]
    pricing: BTreeMap<String, serde_json::Value>,
}

fn markdown_cells(line: &str) -> impl Iterator<Item = &str> {
    line.trim().trim_matches('|').split('|').map(str::trim)
}

fn openrouter_free_limits(body: &str) -> Option<String> {
    let mut lines = body.lines().skip_while(|line| {
        !markdown_cells(line).eq(["Credits purchased (all time)", "Requests per minute", "Requests per day"])
    });
    lines.next()?;
    let limits: Vec<_> = lines.take_while(|line| line.trim_start().starts_with('|')).filter_map(|line| {
        let cells: Vec<_> = markdown_cells(line).collect();
        let [_, rpm, rpd] = cells.as_slice() else { return None };
        Some((rpm.parse::<u32>().ok()?, rpd.parse::<u32>().ok()?))
    }).collect();
    let rpm = limits.first()?.0;
    if limits.iter().any(|(value, _)| *value != rpm) {
        return None;
    }
    let daily = limits.iter().map(|(_, rpd)| *rpd).collect::<std::collections::BTreeSet<_>>();
    let daily = daily.into_iter().map(|rpd| rpd.to_string()).collect::<Vec<_>>().join("/");
    Some(format!("{rpm} RPM · {daily} RPD"))
}

fn router_price(value: &serde_json::Value) -> Option<f64> {
    value.as_f64().or_else(|| value.as_str()?.parse().ok())
        .filter(|number| number.is_finite() && *number >= 0.0)
}

fn openrouter_models(body: &str, free_variant_limits: Option<&str>) -> Result<BTreeMap<String, FreeRoute>, String> {
    let catalog: RouterCatalog = serde_json::from_str(body).map_err(|error| error.to_string())?;
    let zero = |value: &serde_json::Value| router_price(value) == Some(0.0);
    Ok(catalog.data.into_iter().filter(|model| {
        model.pricing.get("prompt").is_some_and(zero)
            && model.pricing.get("completion").is_some_and(zero)
            && model.pricing.values().filter(|value| !value.is_null()).all(zero)
    }).map(|model| {
        let limits = if model.id.ends_with(":free") { free_variant_limits.unwrap_or_default() } else { "" };
        let name = if model.name.is_empty() { model.id.clone() } else { model.name };
        (model.id, FreeRoute { name, limits: limits.into() })
    }).collect())
}

fn openrouter_paid(body: &str) -> Result<BTreeMap<String, TokenPrice>, String> {
    let catalog: RouterCatalog = serde_json::from_str(body).map_err(|error| error.to_string())?;
    Ok(catalog.data.into_iter().filter_map(|model| {
        if !model.pricing.values().filter_map(router_price).any(|price| price > 0.0) {
            return None;
        }
        let price = |key| {
            model.pricing.get(key).and_then(router_price)
                .map(|value| value * 1_000_000.0).filter(|value| value.is_finite())
                .map(format_usd).unwrap_or_default()
        };
        let (input, output) = (price("prompt"), price("completion"));
        let name = if model.name.is_empty() { model.id.clone() } else { model.name };
        Some((model.id, TokenPrice { name, input, output }))
    }).collect())
}

fn dollar_amount(value: &str) -> Option<f64> {
    value.strip_prefix('$')?.parse::<f64>().ok()
        .filter(|value| value.is_finite() && *value >= 0.0)
}

fn format_usd(value: f64) -> String {
    if value > 0.0 && value < 0.00000001 {
        return format!("${value:e}");
    }
    let decimal = format!("{value:.8}");
    format!("${}", decimal.trim_end_matches('0').trim_end_matches('.'))
}

fn groq_model_rows(body: &str) -> impl Iterator<Item = (&str, &str, &str)> {
    let mut in_price_table = false;
    body.lines().filter_map(move |line| {
        let line = line.trim();
        if !line.starts_with('|') {
            in_price_table = false;
            return None;
        }
        if line.contains("PRICE PER 1M TOKENS") {
            in_price_table = true;
            return None;
        }
        if !in_price_table {
            return None;
        }
        let cells: Vec<_> = line.strip_prefix('|')?.split('|').map(str::trim).collect();
        let [model, _, price, ..] = cells.as_slice() else { return None };
        let (label, model_link) = model.rsplit_once("](/docs/model/")?;
        let (id, _) = model_link.split_once(')')?;
        let name = label.rsplit_once(')').map_or(id, |(_, name)| name).trim();
        Some((id, name, *price))
    })
}

fn groq_paid(body: &str) -> BTreeMap<String, TokenPrice> {
    groq_model_rows(body).filter_map(|(id, name, price)| {
        let (input, output) = price.split_once(" input")?;
        let output = output.trim().strip_suffix(" output")?.trim();
        Some((id.into(), TokenPrice {
            name: name.into(),
            input: format_usd(dollar_amount(input)?),
            output: format_usd(dollar_amount(output)?),
        }))
    }).collect()
}

fn google_paid(body: &str) -> BTreeMap<String, TokenPrice> {
    let mut result = BTreeMap::new();
    for (title, section) in google_sections(body) {
        let models = google_model_ids(section);
        let Some((_, rest)) = section.split_once("<table>") else { continue };
        let Some((first_table, _)) = rest.split_once("</table>") else { continue };
        for model in &models {
            let dedicated = section.split("</table>").skip(1).find_map(|block| {
                let (heading, table) = block.split_once("<table>")?;
                let heading = heading.trim();
                heading.lines().next().filter(|line| {
                    let line = line.trim_start_matches('#').trim();
                    line == *model || line.strip_prefix('`').and_then(|line| line.strip_suffix('`')) == Some(*model)
                })?;
                Some(table)
            });
            let price = |direction| {
                dedicated.and_then(|table| google_paid_price(table, direction, model, true))
                    .or_else(|| google_paid_price(first_table, direction, model, false))
            };
            let input = price("Input");
            let output = price("Output");
            if input.is_none() && output.is_none() {
                continue;
            }
            let name = if models.len() == 1 { title } else { model };
            result.insert((*model).into(), TokenPrice {
                name: name.into(), input: input.unwrap_or_default(), output: output.unwrap_or_default(),
            });
        }
    }
    result
}

fn google_sections(body: &str) -> impl Iterator<Item = (&str, &str)> {
    body.split("\n## ").skip(1).filter_map(|section| {
        let title = section.lines().next()?.split(" {#").next()?.trim();
        Some((title, section))
    })
}

fn google_model_ids(section: &str) -> Vec<&str> {
    let before_table = section.split_once("<table>").map_or(section, |(before, _)| before);
    before_table.split("[`").skip(1).filter_map(|entry| {
        let (id, _) = entry.split_once("`](/docs/models/")?;
        (!id.is_empty() && id.bytes().all(|byte| {
            byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'.' | b'_')
        })).then_some(id)
    }).collect()
}

fn google_cells(mut row: &str) -> impl Iterator<Item = &str> {
    std::iter::from_fn(move || {
        let (start, tag) = ["<td>", "<th>"].into_iter()
            .filter_map(|tag| row.find(tag).map(|start| (start, tag)))
            .min_by_key(|(start, _)| *start)?;
        let close = if tag == "<td>" { "</td>" } else { "</th>" };
        let (text, rest) = row[start + tag.len()..].split_once(close)?;
        row = rest;
        Some(text.trim())
    })
}

fn google_token_amount(line: &str) -> Option<String> {
    let line = line.trim().trim_end_matches([',', '*']);
    if !line.starts_with('$') {
        return None;
    }
    let (price, alternate) = line.split_once(" or $").map_or((line, None), |(price, rest)| {
        (price, Some(rest))
    });
    let lower = price.to_ascii_lowercase();
    if lower.contains("/min") || lower.contains("/sec")
        || lower.split_once(" per ").is_some_and(|(_, unit)| !unit.contains("token"))
    {
        return None;
    }
    if let Some(alternate) = alternate {
        if let Some((_, modality)) = alternate.split_once(" (") {
            return Some(format!("{price} ({modality}"));
        }
    }
    Some(price.to_owned())
}

fn google_paid_price(table: &str, kind: &str, model: &str, dedicated: bool) -> Option<String> {
    if !table.contains("Paid Tier, per 1M tokens in USD") {
        return None;
    }
    let direction = format!("{kind} price");
    let mut shared = None;
    for row in table.split("<tr>") {
        let cells: Vec<_> = google_cells(row).collect();
        let [label, _, paid, ..] = cells.as_slice() else { continue };
        if !label.starts_with(&direction) {
            continue;
        }
        let amounts: Vec<_> = paid.lines().filter_map(google_token_amount).collect();
        if amounts.is_empty() {
            continue;
        }
        let names_model = |text: &str| text.split(|character: char| {
            !character.is_ascii_alphanumeric() && !matches!(character, '-' | '.' | '_')
        }).any(|word| word == model);
        let explicit: Vec<_> = amounts.iter().map(String::as_str).filter(|line| names_model(line)).collect();
        if !explicit.is_empty() {
            return Some(explicit.join(" · "));
        }
        if dedicated || names_model(label) {
            return Some(amounts.join(" · "));
        }
        // The first listed price is the default when the source has no model-specific price.
        if shared.is_none() {
            let common: Vec<_> = amounts.iter().filter(|line| {
                !line.contains("gemini-") && !line.contains("gemma-")
            }).cloned().collect();
            if !common.is_empty() {
                shared = Some(common.join(" · "));
            }
        }
    }
    shared
}

fn groq_models(body: &str, names: &BTreeMap<&str, &str>) -> Result<BTreeMap<String, FreeRoute>, String> {
    // The published Markdown exposes the same default free-plan table as the docs page.
    let mut lines = body.lines();
    if lines.find(|line| markdown_cells(line).take(5).eq(["MODEL ID", "RPM", "RPD", "TPM", "TPD"])).is_none() {
        return Err("Groq rate-limit table is missing".into());
    }
    let rows = lines.map(str::trim).skip_while(|line| line.is_empty()).take_while(|line| line.starts_with('|'));
    Ok(rows.filter_map(|line| {
        let cells: Vec<_> = markdown_cells(line).collect();
        let [model, rpm, ..] = cells.as_slice() else { return None };
        if !model.bytes().any(|byte| byte.is_ascii_alphabetic()) || rpm.parse::<u32>().is_err() {
            return None;
        }
        let limits = cells.iter().skip(1).zip(["RPM", "RPD", "TPM", "TPD", "ASH", "ASD"])
            .filter(|(value, _)| value.bytes().any(|byte| byte.is_ascii_digit()))
            .map(|(value, unit)| format!("{value} {unit}"))
            .collect::<Vec<_>>().join(" · ");
        let name = names.get(model).copied().unwrap_or(model).to_owned();
        Some((model.to_string(), FreeRoute { name, limits }))
    }).collect())
}

fn google_models(body: &str) -> Result<BTreeMap<String, FreeRoute>, String> {
    let mut models = BTreeMap::new();
    for (title, section) in google_sections(body) {
        let Some((_, table)) = section.split_once("<table>") else { continue };
        let Some((table, _)) = table.split_once("</table>") else { continue };
        if !table.contains("Free Tier") {
            continue;
        }
        let free = |kind: &str| table.split("<tr>").any(|row| {
            let mut cells = google_cells(row);
            cells.next().is_some_and(|label| label.starts_with(kind))
                && cells.next() == Some("Free of charge")
        });
        if free("Input price") && free("Output price") {
            let ids = google_model_ids(section);
            for id in &ids {
                let name = if ids.len() == 1 { title } else { id };
                models.insert((*id).into(), FreeRoute { name: name.into(), limits: String::new() });
            }
        }
    }
    Ok(models)
}

#[derive(Default)]
pub struct PriceCache {
    free: BTreeMap<String, Snapshot>,
    paid: BTreeMap<String, PaidSnapshot>,
}

impl PriceCache {
    pub fn read(path: &Path) -> Result<Self, String> {
        let connection = Connection::open_with_flags(path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
            .map_err(|error| error.to_string())?;
        let read = || -> rusqlite::Result<Self> {
            let has_table = |name| connection.query_row(
                "SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = ?1)",
                [name],
                |row| row.get::<_, bool>(0),
            );
            let free = if has_table("free_api_routes")? { read_cache(&connection)? } else { BTreeMap::new() };
            let paid = if has_table("paid_api_routes")? { read_paid_cache(&connection)? } else { BTreeMap::new() };
            Ok(Self { free, paid })
        };
        read().map_err(|error| error.to_string())
    }

    pub fn paid_prices(&self) -> impl Iterator<Item = &TokenPrice> {
        self.paid.values().flat_map(|snapshot| snapshot.models.values())
    }

    pub fn model(&self, provider: &str, model: &str) -> (bool, Option<&TokenPrice>) {
        let provider = match provider {
            "gemini" | "google-aistudio" => "Google AI Studio",
            "groq" => "Groq",
            "openrouter" => "OpenRouter",
            _ => return (false, None),
        };
        let model = if provider == "Google AI Studio" {
            model.strip_prefix("models/").unwrap_or(model)
        } else {
            model
        };
        let free = self.free.get(provider).is_some_and(|snapshot| snapshot.models.contains_key(model));
        let paid = self.paid.get(provider).and_then(|snapshot| snapshot.models.get(model));
        (free, paid)
    }
}

pub fn model_id_marks_free(model: &str) -> bool {
    model.trim_end()
        .rsplit([':', '-', '_', '.', '/', ' '])
        .next()
        .is_some_and(|suffix| suffix.eq_ignore_ascii_case("free"))
}

fn open_cache(path: &Path) -> Result<Connection, String> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(|error| error.to_string())?;
    }
    let mut connection = Connection::open(path).map_err(|error| error.to_string())?;
    let tx = connection.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)
        .map_err(|error| error.to_string())?;
    tx.execute_batch(
        "CREATE TABLE IF NOT EXISTS free_api_routes (
            provider TEXT NOT NULL, model TEXT NOT NULL, limits TEXT NOT NULL,
            checked_at TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (provider, model)
        );
        CREATE TABLE IF NOT EXISTS paid_api_routes (
            provider TEXT NOT NULL, model TEXT NOT NULL, name TEXT NOT NULL,
            input_usd_per_million TEXT NOT NULL, output_usd_per_million TEXT NOT NULL,
            checked_at TEXT NOT NULL, PRIMARY KEY (provider, model)
        );
        CREATE TABLE IF NOT EXISTS api_route_price_tags (
            provider TEXT NOT NULL, model TEXT NOT NULL, tag TEXT NOT NULL,
            PRIMARY KEY (provider, model, tag)
        );
        INSERT OR IGNORE INTO api_route_price_tags
            SELECT provider, model, 'free_tier' FROM free_api_routes;
        INSERT OR IGNORE INTO api_route_price_tags
            SELECT provider, model, 'paid' FROM paid_api_routes;
        CREATE TABLE IF NOT EXISTS paid_api_price_history (
            id INTEGER PRIMARY KEY,
            provider TEXT NOT NULL, model TEXT NOT NULL,
            input_usd_per_million TEXT NOT NULL, output_usd_per_million TEXT NOT NULL,
            checked_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS paid_api_price_history_model
            ON paid_api_price_history (provider, model, id);
        CREATE TABLE IF NOT EXISTS paid_api_price_changes (
            history_id INTEGER PRIMARY KEY,
            input_change TEXT NOT NULL, output_change TEXT NOT NULL,
            FOREIGN KEY (history_id) REFERENCES paid_api_price_history(id) ON DELETE CASCADE
        );",
    ).map_err(|error| error.to_string())?;
    let has_name: bool = tx.query_row(
        "SELECT EXISTS(SELECT 1 FROM pragma_table_info('free_api_routes') WHERE name = 'name')",
        [], |row| row.get(0),
    ).map_err(|error| error.to_string())?;
    if !has_name {
        tx.execute("ALTER TABLE free_api_routes ADD COLUMN name TEXT NOT NULL DEFAULT ''", [])
            .map_err(|error| error.to_string())?;
    }
    tx.commit().map_err(|error| error.to_string())?;
    Ok(connection)
}

fn read_cache(cache: &Connection) -> rusqlite::Result<BTreeMap<String, Snapshot>> {
    let has_name: bool = cache.query_row(
        "SELECT EXISTS(SELECT 1 FROM pragma_table_info('free_api_routes') WHERE name = 'name')",
        [], |row| row.get(0),
    )?;
    let sql = if has_name {
        "SELECT provider, model, limits, checked_at, name FROM free_api_routes ORDER BY model"
    } else {
        "SELECT provider, model, limits, checked_at, '' FROM free_api_routes ORDER BY model"
    };
    let mut query = cache.prepare(sql)?;
    let records = query.query_map([], |row| {
        Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?, row.get::<_, String>(2)?, row.get::<_, String>(3)?, row.get::<_, String>(4)?))
    })?;
    let mut cached = BTreeMap::<String, Snapshot>::new();
    for record in records {
        let (provider, model, limits, checked_at, name) = record?;
        let snapshot = cached.entry(provider).or_default();
        if checked_at > snapshot.checked_at {
            snapshot.checked_at.clone_from(&checked_at);
        }
        snapshot.model_checked_at.insert(model.clone(), checked_at);
        snapshot.models.insert(model, FreeRoute { name, limits });
    }
    Ok(cached)
}

fn selected_cached_models(
    tx: &rusqlite::Transaction<'_>, provider: &str, table: &str, full: bool,
    includes: impl Fn(&str) -> bool,
) -> rusqlite::Result<Option<Vec<String>>> {
    if full {
        return Ok(None);
    }
    let mut query = tx.prepare(&format!("SELECT model FROM {table} WHERE provider = ?1"))?;
    let models = query.query_map([provider], |row| row.get::<_, String>(0))?;
    models.filter(|model| model.as_ref().map_or(true, |model| includes(model)))
        .collect::<rusqlite::Result<_>>().map(Some)
}

fn clear_selected_routes(
    tx: &rusqlite::Transaction<'_>, provider: &str, table: &str, models: Option<&[String]>,
) -> rusqlite::Result<()> {
    if let Some(models) = models {
        let mut delete = tx.prepare(&format!("DELETE FROM {table} WHERE provider = ?1 AND model = ?2"))?;
        for model in models {
            delete.execute(params![provider, model])?;
        }
    } else {
        tx.execute(&format!("DELETE FROM {table} WHERE provider = ?1"), [provider])?;
    }
    Ok(())
}

fn write_cache(
    cache: &Connection, provider: &str, snapshot: &Snapshot, full: bool, includes: impl Fn(&str) -> bool,
) -> rusqlite::Result<()> {
    let tx = cache.unchecked_transaction()?;
    let selected = selected_cached_models(&tx, provider, "free_api_routes", full, includes)?;
    clear_selected_routes(&tx, provider, "free_api_routes", selected.as_deref())?;
    {
        let mut insert = tx.prepare(
            "INSERT INTO free_api_routes (provider, model, limits, checked_at, name) VALUES (?1, ?2, ?3, ?4, ?5)",
        )?;
        for (model, route) in &snapshot.models {
            insert.execute(params![provider, model, route.limits, snapshot.checked_at, route.name])?;
        }
    }
    tx.execute(
        "DELETE FROM api_route_price_tags WHERE provider = ?1 AND tag = 'free_tier'", [provider],
    )?;
    tx.execute(
        "INSERT INTO api_route_price_tags
         SELECT provider, model, 'free_tier' FROM free_api_routes WHERE provider = ?1", [provider],
    )?;
    tx.commit()
}

fn read_paid_cache(cache: &Connection) -> rusqlite::Result<BTreeMap<String, PaidSnapshot>> {
    let mut query = cache.prepare(
        "SELECT provider, model, name, input_usd_per_million, output_usd_per_million, checked_at
         FROM paid_api_routes ORDER BY model",
    )?;
    let records = query.query_map([], |row| {
        Ok((
            row.get::<_, String>(0)?, row.get::<_, String>(1)?,
            TokenPrice { name: row.get(2)?, input: row.get(3)?, output: row.get(4)? },
            row.get::<_, String>(5)?,
        ))
    })?;
    let mut cached = BTreeMap::<String, PaidSnapshot>::new();
    for record in records {
        let (provider, model, price, checked_at) = record?;
        let snapshot = cached.entry(provider).or_default();
        if checked_at > snapshot.checked_at {
            snapshot.checked_at.clone_from(&checked_at);
        }
        snapshot.model_checked_at.insert(model.clone(), checked_at);
        snapshot.models.insert(model, price);
    }
    for (provider, snapshot) in &mut cached {
        snapshot.previous = previous_paid_prices(cache, provider)?;
    }
    Ok(cached)
}

fn previous_paid_prices(cache: &Connection, provider: &str) -> rusqlite::Result<BTreeMap<String, (String, String)>> {
    let mut query = cache.prepare(
        "SELECT route.model, history.input_usd_per_million, history.output_usd_per_million,
                route.input_usd_per_million, route.output_usd_per_million
         FROM paid_api_routes AS route
         JOIN paid_api_price_history AS history
           ON history.provider = route.provider AND history.model = route.model
         WHERE route.provider = ?1
           AND (history.input_usd_per_million <> route.input_usd_per_million
                OR history.output_usd_per_million <> route.output_usd_per_million)
         ORDER BY route.model, history.id DESC",
    )?;
    let records = query.query_map([provider], |row| {
        Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?, row.get::<_, String>(2)?,
            row.get::<_, String>(3)?, row.get::<_, String>(4)?))
    })?;
    let mut previous = BTreeMap::new();
    for record in records {
        let (model, old_input, old_output, input, output) = record?;
        if !previous.contains_key(&model)
            && (display_token_price(&old_input) != display_token_price(&input)
                || display_token_price(&old_output) != display_token_price(&output))
        {
            previous.insert(model, (old_input, old_output));
        }
    }
    Ok(previous)
}

fn write_paid_cache(
    cache: &Connection, provider: &str, snapshot: &PaidSnapshot, full: bool, includes: impl Fn(&str) -> bool,
) -> rusqlite::Result<()> {
    let tx = cache.unchecked_transaction()?;
    let selected = selected_cached_models(&tx, provider, "paid_api_routes", full, includes)?;
    // Preserve previous prices for rows that predate the history table.
    {
        let mut seed_history = tx.prepare(
            "INSERT INTO paid_api_price_history (provider, model, input_usd_per_million, output_usd_per_million, checked_at)
             SELECT route.provider, route.model, route.input_usd_per_million, route.output_usd_per_million, route.checked_at
             FROM paid_api_routes AS route WHERE route.provider = ?1 AND (?2 IS NULL OR route.model = ?2)
               AND NOT EXISTS (
                   SELECT 1 FROM paid_api_price_history AS history
                   WHERE history.provider = route.provider AND history.model = route.model
               )",
        )?;
        if let Some(models) = &selected {
            for model in models {
                seed_history.execute(params![provider, model])?;
            }
        } else {
            seed_history.execute(params![provider, Option::<&str>::None])?;
        }
    }
    clear_selected_routes(&tx, provider, "paid_api_routes", selected.as_deref())?;
    {
        let mut insert = tx.prepare("INSERT INTO paid_api_routes VALUES (?1, ?2, ?3, ?4, ?5, ?6)")?;
        let mut history = tx.prepare(
            "INSERT INTO paid_api_price_history (provider, model, input_usd_per_million, output_usd_per_million, checked_at)
             SELECT ?1, ?2, ?3, ?4, ?5
             WHERE NOT EXISTS (
                 SELECT 1 FROM paid_api_price_history AS latest
                 WHERE latest.id = (
                     SELECT MAX(id) FROM paid_api_price_history WHERE provider = ?1 AND model = ?2
                 ) AND latest.input_usd_per_million = ?3 AND latest.output_usd_per_million = ?4
             )",
        )?;
        let mut previous = tx.prepare(
            "SELECT input_usd_per_million, output_usd_per_million FROM paid_api_price_history
             WHERE provider = ?1 AND model = ?2 ORDER BY id DESC LIMIT 1 OFFSET 1",
        )?;
        let mut change = tx.prepare("INSERT INTO paid_api_price_changes VALUES (?1, ?2, ?3)")?;
        for (model, price) in &snapshot.models {
            if history.execute(params![provider, model, price.input, price.output, snapshot.checked_at])? != 0 {
                let id = tx.last_insert_rowid();
                let previous_prices = previous.query_row(params![provider, model], |row| {
                    Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
                }).optional()?;
                if let Some((old_input, old_output)) = previous_prices {
                    change.execute(params![id, price_delta(&old_input, &price.input), price_delta(&old_output, &price.output)])?;
                }
            }
            insert.execute(params![provider, model, price.name, price.input, price.output, snapshot.checked_at])?;
        }
    }
    tx.execute(
        "DELETE FROM api_route_price_tags WHERE provider = ?1 AND tag = 'paid'", [provider],
    )?;
    tx.execute(
        "INSERT INTO api_route_price_tags
         SELECT provider, model, 'paid' FROM paid_api_routes WHERE provider = ?1", [provider],
    )?;
    tx.commit()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn refresh_retains_separate_routes_partial_prices_and_cached_history() {
        let dir = tempfile::tempdir().unwrap();
        let db = dir.path().join("prices.sqlite");
        let run = |prompt: &str| {
            let (send, receive) = std::sync::mpsc::channel();
            refresh_from(&db, send, RefreshScope::ALL, &PriceCache::default(), |url| {
                if url == SOURCES[0].1 {
                    Ok(format!(r#"{{"data":[
                        {{"id":"org/model:free","pricing":{{"prompt":"0","completion":0}}}},
                        {{"id":"org/model","pricing":{{"prompt":"{prompt}"}}}},
                        {{"id":"org/zero","pricing":{{"prompt":0,"completion":0}}}}
                    ]}}"#))
                } else if url == OPENROUTER_LIMITS {
                    Ok("| Credits purchased (all time) | Requests per minute | Requests per day |\n| - | - | - |\n| Lower tier | 20 | 50 |\n| Higher tier | 20 | 1000 |\n".into())
                } else {
                    Err("fixture unavailable".into())
                }
            });
            assert!(receive.into_iter().any(|update| matches!(update, Update::UpdatedPaid("OpenRouter", _))));
        };

        run("0.000001");
        run("0.000002");
        run("0.000002");
        let (send, receive) = std::sync::mpsc::channel();
        refresh_from(&db, send, RefreshScope::ALL, &PriceCache::default(), |_| Err("fixture unavailable".into()));
        assert!(receive.into_iter().any(|update| matches!(update, Update::FailedPaid("OpenRouter", _))));
        let cache = open_cache(&db).unwrap();
        let free = read_cache(&cache).unwrap();
        let paid = read_paid_cache(&cache).unwrap();
        assert_eq!(free["OpenRouter"].models["org/model:free"].limits, "20 RPM · 50/1000 RPD");
        assert!(free["OpenRouter"].models["org/zero"].limits.is_empty());
        assert_eq!(paid["OpenRouter"].models["org/model"].input, "$2");
        assert!(paid["OpenRouter"].models["org/model"].output.is_empty());
        assert!(!paid["OpenRouter"].checked_at.is_empty());
        let history = price_history(&db, "OpenRouter", "org/model").unwrap();
        assert_eq!(history.len(), 2);
    }

    #[test]
    fn groq_accepts_a_blank_line_between_the_exported_header_and_rows() {
        let doc = "| MODEL ID | RPM | RPD | TPM | TPD | ASH | ASD |\n\n| org/model | 10 | 100 | 8K | 200K | - | - |\n";
        let models = groq_models(doc, &BTreeMap::new()).unwrap();
        assert_eq!(models["org/model"].limits, "10 RPM · 100 RPD · 8K TPM · 200K TPD");
    }

    #[test]
    #[ignore = "requires the three public pricing sources or downloaded copies"]
    fn refresh_recognizes_prices_and_free_routes_from_all_public_sources() {
        let dir = tempfile::tempdir().unwrap();
        let db = dir.path().join("prices.sqlite");
        let (send, receive) = std::sync::mpsc::channel();
        let samples = std::env::var_os("FORGEPATH_PRICE_FIXTURES").map(std::path::PathBuf::from);
        refresh_from(&db, send, RefreshScope::ALL, &PriceCache::default(), |url| {
            let Some(samples) = &samples else { return fetch(url); };
            let name = match url {
                OPENROUTER_LIMITS => "openrouter-limits.md",
                GROQ_PRICING => "groq-prices.md",
                url if url == SOURCES[0].1 => "openrouter.json",
                url if url == SOURCES[1].1 => "groq-limits.md",
                url if url == SOURCES[2].1 => "google-prices.md",
                _ => panic!("Unrecognized pricing source"),
            };
            std::fs::read_to_string(samples.join(name)).map_err(|error| error.to_string())
        });
        let mut free = std::collections::BTreeSet::new();
        let mut paid = std::collections::BTreeSet::new();
        for update in receive {
            match update {
                Update::Updated(provider, snapshot) => {
                    assert!(!snapshot.checked_at.is_empty());
                    assert!(!snapshot.models.is_empty());
                    eprintln!("{provider}: {} free routes", snapshot.models.len());
                    free.insert(provider);
                }
                Update::UpdatedPaid(provider, snapshot) => {
                    assert!(snapshot.models.values().any(|price| !price.input.is_empty() && !price.output.is_empty()));
                    eprintln!("{provider}: {} paid routes", snapshot.models.len());
                    paid.insert(provider);
                }
                Update::Failed(provider, error) | Update::FailedPaid(provider, error) => panic!("{provider}: {error}"),
                Update::CacheError(error) => panic!("{error}"),
                _ => {}
            }
        }
        let providers = SOURCES.map(|(provider, _, _)| provider).into_iter().collect();
        assert_eq!(free, providers);
        assert_eq!(paid, providers);
    }
}
