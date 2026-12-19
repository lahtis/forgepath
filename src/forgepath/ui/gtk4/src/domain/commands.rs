#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Command {
    Plan,
    SavePlan,
    Run { name: Option<String> },
    Continue,
    Pause,
    Cancel,
    ShowDiff,
    ShowPlan { name: Option<String> },
    Merge,
    Clear,
    ScaffoldPreview,
    ScaffoldCreate,
    MemorySearch { query: String },
    MemorySave { content: String, title: Option<String>, tags: Vec<String> },
    MemoryRead { id: String },
    MemoryAsk { question: String },
    MemorySpaces,
    MemoryTools,
    MemoryHelp,
}

pub fn parse_command(input: &str) -> Option<Command> {
    let trimmed = input.trim();
    if !trimmed.starts_with('/') {
        return None;
    }
    if let Some(command) = trimmed.strip_prefix('/').map(str::trim_start) {
        if command.len() != trimmed.len() - 1 {
            return parse_command(&format!("/{command}"));
        }
    }
    let mut parts = trimmed.splitn(2, char::is_whitespace);
    let raw = parts.next().unwrap_or_default();
    let arg = parts.next().map(str::trim).filter(|s| !s.is_empty());
    let normalized = normalize_command_name(raw);
    match normalized.as_str() {
        "/save" | "/tallenna" if arg.is_some_and(|arg| {
            arg.eq_ignore_ascii_case("plan") || arg.eq_ignore_ascii_case("suunnitelma")
        }) => Some(Command::SavePlan),
        "/plan" | "/suunnittele" => Some(Command::Plan),
        "/run" | "/toteuta" => Some(Command::Run {
            name: arg.map(str::to_owned),
        }),
        "/continue" | "/jatka" => Some(Command::Continue),
        "/pause" | "/tauko" => Some(Command::Pause),
        "/cancel" | "/peru" => Some(Command::Cancel),
        "/show-diff" | "/diff" | "/nayta-diff" => Some(Command::ShowDiff),
        "/show" => Some(Command::ShowPlan { name: arg.map(str::to_owned) }),
        "/merge" | "/yhdista" => Some(Command::Merge),
        "/clear" | "/tyhjenna" | "/tyhjennä" => Some(Command::Clear),
        "/rakenne" | "/scaffold" => Some(parse_scaffold_command(arg)),
        "/muisti" | "/memory" => parse_memory_command(arg),
        _ => None,
    }
}

fn parse_scaffold_command(arg: Option<&str>) -> Command {
    let sub = arg.unwrap_or("").trim().to_lowercase();
    match sub.as_str() {
        "luo" | "create" | "apply" => Command::ScaffoldCreate,
        _ => Command::ScaffoldPreview,
    }
}

fn parse_memory_command(arg: Option<&str>) -> Option<Command> {
    let arg = arg?;
    let mut parts = arg.splitn(2, char::is_whitespace);
    let sub = normalize_command_name(parts.next().unwrap_or_default());
    let rest = parts.next().map(str::trim).filter(|s| !s.is_empty());
    match sub.as_str() {
        "hae" | "haku" | "etsi" | "search" | "find" => rest.map(|q| Command::MemorySearch { query: q.to_string() }),
        "tallenna" | "save" | "add" => rest.and_then(parse_memory_save),
        "lue" | "read" | "get" => rest.map(|id| Command::MemoryRead { id: id.to_string() }),
        "kysy" | "ask" => rest.map(|q| Command::MemoryAsk { question: q.to_string() }),
        "tilat" | "spaces" => Some(Command::MemorySpaces),
        "tyokalut" | "tools" | "list" => Some(Command::MemoryTools),
        "apua" | "ohje" | "help" => Some(Command::MemoryHelp),
        _ => None,
    }
}

fn parse_memory_save(input: &str) -> Option<Command> {
    let mut title: Option<String> = None;
    let mut tags: Vec<String> = Vec::new();
    let mut content_parts: Vec<String> = Vec::new();
    let tokens: Vec<&str> = input.split_whitespace().collect();
    let mut i = 0;
    while i < tokens.len() {
        match tokens[i] {
            "--title" | "--otsikko" => {
                i += 1;
                let mut value: Vec<String> = Vec::new();
                // collect until next flag or end; if quoted, handle simple quotes
                if i < tokens.len() {
                    let t = tokens[i];
                    if (t.starts_with('"') && !t.ends_with('"')) || (t.starts_with('\'') && !t.ends_with('\'')) {
                        let quote = t.chars().next().unwrap();
                        value.push(t.trim_start_matches(quote).to_string());
                        i += 1;
                        while i < tokens.len() {
                            let t = tokens[i];
                            value.push(t.trim_end_matches(quote).to_string());
                            let end = t.ends_with(quote);
                            i += 1;
                            if end { break; }
                        }
                    } else {
                        value.push(t.trim_matches('"').trim_matches('\'').to_string());
                        i += 1;
                    }
                }
                let v = value.join(" ").trim().to_string();
                if !v.is_empty() { title = Some(v); }
            }
            "--tag" | "--tags" | "--tagi" => {
                i += 1;
                if i < tokens.len() {
                    for tag in tokens[i].split(',') {
                        let tag = tag.trim().trim_start_matches('#');
                        if !tag.is_empty() { tags.push(tag.to_string()); }
                    }
                    i += 1;
                }
            }
            _ => {
                content_parts.push(tokens[i].to_string());
                i += 1;
            }
        }
    }
    let content = content_parts.join(" ").trim().to_string();
    if content.is_empty() { return None; }
    Some(Command::MemorySave { content, title, tags })
}

fn normalize_command_name(cmd: &str) -> String {
    cmd.trim().to_lowercase().replace('ä', "a").replace('ö', "o").replace('å', "a")
}

pub fn slugify(input: &str) -> String {
    let mut out = String::new();
    let mut prev_dash = false;
    for ch in input.chars().flat_map(|c| c.to_lowercase()) {
        let mapped = match ch {
            'ä' | 'å' => 'a',
            'ö' => 'o',
            'a'..='z' | '0'..='9' => ch,
            _ => '-',
        };
        if mapped == '-' {
            if !prev_dash && !out.is_empty() {
                out.push('-');
            }
            prev_dash = true;
        } else {
            out.push(mapped);
            prev_dash = false;
        }
    }
    while out.ends_with('-') {
        out.pop();
    }
    if out.is_empty() { "task".to_string() } else { out }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_continue() {
        assert_eq!(parse_command("/continue"), Some(Command::Continue));
        assert_eq!(parse_command("/jatka"), Some(Command::Continue));
    }

    #[test]
    fn parses_bilingual_commands() {
        assert_eq!(parse_command("/plan"), Some(Command::Plan));
        assert_eq!(parse_command("/save plan"), Some(Command::SavePlan));
        assert_eq!(parse_command("/tallenna suunnitelma"), Some(Command::SavePlan));
        assert_eq!(parse_command("/suunnittele"), Some(Command::Plan));
        assert_eq!(parse_command("/run"), Some(Command::Run { name: None }));
        assert_eq!(parse_command("/pause"), Some(Command::Pause));
        assert_eq!(parse_command("/tauko"), Some(Command::Pause));
        assert_eq!(parse_command("/toteuta oma nimi"), Some(Command::Run { name: Some("oma nimi".into()) }));
        assert_eq!(parse_command("/run plan-1.md"), Some(Command::Run { name: Some("plan-1.md".into()) }));
        assert_eq!(parse_command("/cancel"), Some(Command::Cancel));
        assert_eq!(parse_command("/peru"), Some(Command::Cancel));
        assert_eq!(parse_command("/show-diff"), Some(Command::ShowDiff));
        assert_eq!(parse_command("/diff"), Some(Command::ShowDiff));
        assert_eq!(parse_command("/näytä-diff"), Some(Command::ShowDiff));
        assert_eq!(parse_command("/nayta-diff"), Some(Command::ShowDiff));
        assert_eq!(parse_command("/merge"), Some(Command::Merge));
        assert_eq!(parse_command("/yhdista"), Some(Command::Merge));
        assert_eq!(parse_command("/yhdistä"), Some(Command::Merge));
        assert_eq!(parse_command("/clear"), Some(Command::Clear));
        assert_eq!(parse_command("/tyhjennä"), Some(Command::Clear));
    }

    #[test]
    fn parses_memory_commands() {
        assert_eq!(parse_command("/muisti hae foo bar"), Some(Command::MemorySearch { query: "foo bar".into() }));
        assert_eq!(parse_command("/muisti tallenna hello"), Some(Command::MemorySave { content: "hello".into(), title: None, tags: vec![] }));
        assert_eq!(parse_command("/muisti tallenna --title Hei --tag forgepath --tag gtk4 sisältö tähän"), Some(Command::MemorySave { content: "sisältö tähän".into(), title: Some("Hei".into()), tags: vec!["forgepath".into(), "gtk4".into()] }));
        assert_eq!(parse_command("/muisti lue add-123"), Some(Command::MemoryRead { id: "add-123".into() }));
        assert_eq!(parse_command("/muisti kysy mitä tiedät forgepathista"), Some(Command::MemoryAsk { question: "mitä tiedät forgepathista".into() }));
        assert_eq!(parse_command("/muisti tilat"), Some(Command::MemorySpaces));
        assert_eq!(parse_command("/muisti työkalut"), Some(Command::MemoryTools));
        assert_eq!(parse_command("/memory tools"), Some(Command::MemoryTools));
        assert_eq!(parse_command("/muisti apua"), Some(Command::MemoryHelp));
        assert_eq!(parse_command("/memory help"), Some(Command::MemoryHelp));
    }

    #[test]
    fn ignores_plain_text() {
        assert_eq!(parse_command("toteuta tämä"), None);
        assert_eq!(parse_command("hello"), None);
    }

    #[test]
    fn slugify_normalizes() {
        assert_eq!(slugify("MCP Adapter!!"), "mcp-adapter");
        assert_eq!(slugify("äiti öljy"), "aiti-oljy");
    }
}
