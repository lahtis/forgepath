pub struct GraphicsCard {
    pub name: String,
    pub driver: String,
    pub memory_used: Option<u64>,
    pub memory_total: Option<u64>,
}

#[cfg(feature = "gui")]
pub async fn graphics_cards() -> Vec<GraphicsCard> {
    let mut cards = nvidia_cards().await;
    let amd = amd_cards().await;
    for card in amd {
        if !cards.iter().any(|c| c.name == card.name && c.driver == card.driver) {
            cards.push(card);
        }
    }
    if cards.is_empty() {
        cards = lspci_cards().await;
    }
    cards
}

#[cfg(feature = "gui")]
async fn nvidia_cards() -> Vec<GraphicsCard> {
    let output = run_command(&[
        "nvidia-smi",
        "--query-gpu=name,driver_version,memory.used,memory.total",
        "--format=csv,noheader,nounits",
    ])
    .await;
    output.map(|o| parse_nvidia_cards(&o)).unwrap_or_default()
}

#[cfg(feature = "gui")]
async fn amd_cards() -> Vec<GraphicsCard> {
    // Best-effort ROCm detection. Output formats vary by rocm-smi version; parse what we can.
    let Some(out) = run_command(&["rocm-smi", "--showproductname", "--showdriverversion"]).await else {
        return Vec::new();
    };
    parse_rocm_cards(&out)
}

#[cfg(feature = "gui")]
async fn lspci_cards() -> Vec<GraphicsCard> {
    // Name-only fallback for NVIDIA/AMD/Intel/other display controllers.
    let Some(out) = run_command(&["lspci", "-mm"]).await else {
        return Vec::new();
    };
    parse_lspci_cards(&out)
}

#[cfg(feature = "gui")]
async fn run_command(argv: &[&str]) -> Option<String> {
    use gtk4::gio::{Subprocess, SubprocessFlags};
    use std::ffi::OsStr;
    let argv: Vec<_> = argv.iter().map(OsStr::new).collect();
    let process = Subprocess::newv(&argv, SubprocessFlags::STDOUT_PIPE | SubprocessFlags::STDERR_SILENCE).ok()?;
    let (stdout, _) = process.communicate_utf8_future(None).await.ok()?;
    if !process.is_successful() {
        return None;
    }
    Some(stdout.as_deref().unwrap_or_default().to_string())
}

fn parse_nvidia_cards(output: &str) -> Vec<GraphicsCard> {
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

fn parse_rocm_cards(output: &str) -> Vec<GraphicsCard> {
    // Typical lines include:
    // "GPU[0]          : Card Series: ..." / "Card Model: ..." / "Card SKU: ..."
    // "Driver version: ..."
    let mut name: Option<String> = None;
    let mut driver = String::new();
    for line in output.lines() {
        let line = line.trim();
        let lower = line.to_lowercase();
        let value_after = |key: &str| -> Option<String> {
            let idx = lower.find(key)?;
            let rest = &line[idx + key.len()..];
            let rest = rest.trim_start_matches(|c: char| c == ':' || c.is_whitespace());
            let v = rest.trim();
            if v.is_empty() || v.eq_ignore_ascii_case("n/a") { None } else { Some(v.to_string()) }
        };
        if lower.contains("card series") || lower.contains("market name") {
            if let Some(v) = value_after("card series").or_else(|| value_after("market name")) {
                name = Some(v);
            }
        } else if lower.contains("card model") && name.is_none() {
            if let Some(v) = value_after("card model") {
                // Keep as fallback; prefer series/market name.
                name = Some(v);
            }
        } else if lower.contains("driver version") {
            if let Some(v) = value_after("driver version") {
                driver = v;
            }
        }
    }
    // Some rocm-smi versions print "GPU[0] : <name>" style; try a fallback.
    if name.is_none() {
        for line in output.lines() {
            let lower = line.to_lowercase();
            if lower.contains("gpu") && line.contains(':') {
                if let Some(v) = line.splitn(2, ':').nth(1) {
                    let v = v.trim();
                    if !v.is_empty() && !v.eq_ignore_ascii_case("n/a") && !lower.contains("driver") {
                        name = Some(v.to_string());
                        break;
                    }
                }
            }
        }
    }
    match name {
        Some(name) => vec![GraphicsCard { name, driver, memory_used: None, memory_total: None }],
        None => Vec::new(),
    }
}

fn parse_lspci_cards(output: &str) -> Vec<GraphicsCard> {
    let mut cards = Vec::new();
    for line in output.lines() {
        // -mm format: slot "class" "vendor" "device" "rev" ...
        let lower = line.to_lowercase();
        let is_gpu = ["vga compatible controller", "3d controller", "display controller"]
            .iter()
            .any(|k| lower.contains(k));
        if !is_gpu { continue; }
        // Extract quoted fields.
        let mut fields = Vec::new();
        let mut cur = String::new();
        let mut in_quote = false;
        for ch in line.chars() {
            match ch {
                '"' => {
                    if in_quote { fields.push(cur.clone()); cur.clear(); in_quote = false; }
                    else { in_quote = true; }
                }
                _ if in_quote => cur.push(ch),
                _ => {}
            }
        }
        // fields: class, vendor, device, ...
        if fields.len() >= 3 {
            let vendor = fields[1].trim();
            let device = fields[2].trim();
            let name = format!("{vendor} {device}").trim().to_string();
            if !name.is_empty() {
                cards.push(GraphicsCard { name, driver: String::new(), memory_used: None, memory_total: None });
            }
        } else {
            // Fallback: plain lspci line.
            if let Some((_, rest)) = line.splitn(2, ": ").nth(0).zip(line.splitn(2, ": ").nth(1)) {
                let name = rest.trim().to_string();
                if !name.is_empty() {
                    cards.push(GraphicsCard { name, driver: String::new(), memory_used: None, memory_total: None });
                }
            }
        }
    }
    cards
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_multiple_nvidia_gpus_and_unavailable_memory_values() {
        let cards = parse_nvidia_cards("NVIDIA GeForce, 580.01, 1024, 8192\nOther, 580.01, [N/A], 16384");
        assert_eq!(cards.len(), 2);
        assert_eq!(cards[0].memory_used, Some(1024));
        assert_eq!(cards[1].memory_used, None);
        assert_eq!(cards[1].memory_total, Some(16384));
    }

    #[test]
    fn parses_rocm_product_name_and_driver() {
        let out = "GPU[0]\t\t: Card model: 0x74a1\nGPU[0]\t\t: Card series: AMD Radeon RX 7900 XT\nGPU[0]\t\t: Driver version: 6.3.6\n";
        let cards = parse_rocm_cards(out);
        assert_eq!(cards.len(), 1);
        assert_eq!(cards[0].name, "AMD Radeon RX 7900 XT");
        assert_eq!(cards[0].driver, "6.3.6");
        assert!(cards[0].memory_total.is_none());
    }

    #[test]
    fn parses_lspci_mm_display_controllers() {
        let out = "00:02.0 \"VGA compatible controller\" \"Intel Corporation\" \"TigerLake-LP GT2 [Iris Xe Graphics]\" -r01 \"Dell\" \"Device 0a42\"\n00:1f.3 \"Audio device\" \"Intel Corporation\" \"Tiger Lake-LP Smart Sound\" -r01 \"Dell\" \"Device 0a42\"\n";
        let cards = parse_lspci_cards(out);
        assert_eq!(cards.len(), 1);
        assert_eq!(cards[0].name, "Intel Corporation TigerLake-LP GT2 [Iris Xe Graphics]");
        assert!(cards[0].memory_total.is_none());
    }
}
