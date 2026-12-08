pub struct GraphicsCard {
    pub name: String,
    pub driver: String,
    pub memory_used: Option<u64>,
    pub memory_total: Option<u64>,
}

#[cfg(feature = "gui")]
pub async fn nvidia_cards() -> Vec<GraphicsCard> {
    use gtk4::gio::{Subprocess, SubprocessFlags};
    use std::ffi::OsStr;
    let args = [
        "nvidia-smi",
        "--query-gpu=name,driver_version,memory.used,memory.total",
        "--format=csv,noheader,nounits",
    ];
    let argv: Vec<_> = args.iter().map(OsStr::new).collect();
    let Ok(process) = Subprocess::newv(
        &argv,
        SubprocessFlags::STDOUT_PIPE | SubprocessFlags::STDERR_SILENCE,
    ) else {
        return Vec::new();
    };
    let Ok((stdout, _)) = process.communicate_utf8_future(None).await else {
        return Vec::new();
    };
    if !process.is_successful() {
        return Vec::new();
    }
    parse_cards(stdout.as_deref().unwrap_or_default())
}

fn parse_cards(output: &str) -> Vec<GraphicsCard> {
    output
        .lines()
        .filter_map(|line| {
            let mut fields = line.rsplitn(4, ',').map(str::trim);
            let memory_total = fields.next()?.parse().ok();
            let memory_used = fields.next()?.parse().ok();
            let driver = fields.next()?.into();
            let name = fields.next()?.into();
            Some(GraphicsCard {
                name,
                driver,
                memory_used,
                memory_total,
            })
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn parses_multiple_gpus_and_unavailable_memory_values() {
        let cards = parse_cards("NVIDIA GeForce, 580.01, 1024, 8192\nOther, 580.01, [N/A], 16384");
        assert_eq!(cards.len(), 2);
        assert_eq!(cards[0].memory_used, Some(1024));
        assert_eq!(cards[1].memory_used, None);
        assert_eq!(cards[1].memory_total, Some(16384));
    }
}
