#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Command {
    Plan,
    Run { name: Option<String> },
    Cancel,
    ShowDiff,
    Merge,
    MemorySearch { query: String },
    MemorySave { content: String },
    MemoryTools,
}

pub fn parse_command(input: &str) -> Option<Command> {
    let trimmed = input.trim();
    if !trimmed.starts_with('/') {
        return None;
    }
    let mut parts = trimmed.splitn(2, char::is_whitespace);
    let raw = parts.next().unwrap_or_default();
    let arg = parts.next().map(str::trim).filter(|s| !s.is_empty());
    let normalized = normalize_command_name(raw);
    match normalized.as_str() {
        "/plan" | "/suunnittele" => Some(Command::Plan),
        "/run" | "/toteuta" => Some(Command::Run {
            name: arg.map(slugify),
        }),
        "/cancel" | "/peru" => Some(Command::Cancel),
        "/show-diff" | "/diff" | "/nayta-diff" => Some(Command::ShowDiff),
        "/merge" | "/yhdista" => Some(Command::Merge),
        "/muisti" | "/memory" => parse_memory_command(arg),
        _ => None,
    }
}

fn parse_memory_command(arg: Option<&str>) -> Option<Command> {
    let arg = arg?;
    let mut parts = arg.splitn(2, char::is_whitespace);
    let sub = normalize_command_name(parts.next().unwrap_or_default());
    let rest = parts.next().map(str::trim).filter(|s| !s.is_empty());
    match sub.as_str() {
        "hae" | "haku" | "etsi" | "search" | "find" => rest.map(|q| Command::MemorySearch { query: q.to_string() }),
        "tallenna" | "save" | "add" => rest.map(|c| Command::MemorySave { content: c.to_string() }),
        "tyokalut" | "tools" | "list" => Some(Command::MemoryTools),
        _ => None,
    }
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
    fn parses_bilingual_commands() {
        assert_eq!(parse_command("/plan"), Some(Command::Plan));
        assert_eq!(parse_command("/suunnittele"), Some(Command::Plan));
        assert_eq!(parse_command("/run"), Some(Command::Run { name: None }));
        assert_eq!(parse_command("/toteuta oma nimi"), Some(Command::Run { name: Some("oma-nimi".into()) }));
        assert_eq!(parse_command("/cancel"), Some(Command::Cancel));
        assert_eq!(parse_command("/peru"), Some(Command::Cancel));
        assert_eq!(parse_command("/show-diff"), Some(Command::ShowDiff));
        assert_eq!(parse_command("/diff"), Some(Command::ShowDiff));
        assert_eq!(parse_command("/näytä-diff"), Some(Command::ShowDiff));
        assert_eq!(parse_command("/nayta-diff"), Some(Command::ShowDiff));
        assert_eq!(parse_command("/merge"), Some(Command::Merge));
        assert_eq!(parse_command("/yhdista"), Some(Command::Merge));
        assert_eq!(parse_command("/yhdistä"), Some(Command::Merge));
    }

    #[test]
    fn parses_memory_commands() {
        assert_eq!(parse_command("/muisti hae foo bar"), Some(Command::MemorySearch { query: "foo bar".into() }));
        assert_eq!(parse_command("/muisti tallenna hello"), Some(Command::MemorySave { content: "hello".into() }));
        assert_eq!(parse_command("/muisti työkalut"), Some(Command::MemoryTools));
        assert_eq!(parse_command("/memory tools"), Some(Command::MemoryTools));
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
