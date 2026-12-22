use crate::domain::graph::{Graph, Link, Node, Port, PortSide};

pub fn graph_from_toml(value: &toml::Value, base_dir: Option<&std::path::Path>) -> Graph {
    if value.get("rule").is_some() && value.get("policy").is_some() {
        return graph_from_error_rules(value);
    }
    graph_from_router(value, base_dir)
}

fn load_error_template(value: &toml::Value, base_dir: Option<&std::path::Path>) -> Option<toml::Value> {
    let reference = value
        .get("template_selection")
        .and_then(|v| v.as_table())
        .and_then(|t| t.get("error_template"))
        .and_then(|v| v.as_str())?
        .trim();
    if reference.is_empty() || reference.starts_with("builtin:") {
        return None;
    }
    let expanded = if let Some(rest) = reference.strip_prefix("~/") {
        std::path::PathBuf::from(std::env::var_os("HOME")?).join(rest)
    } else {
        std::path::PathBuf::from(reference)
    };
    let path = if expanded.is_absolute() {
        expanded
    } else {
        base_dir?.join(expanded)
    };
    let content = std::fs::read_to_string(path).ok()?;
    content.parse::<toml::Value>().ok()
}

fn graph_from_error_rules(value: &toml::Value) -> Graph {
    let mut nodes: Vec<Node> = Vec::new();
    let mut links: Vec<Link> = Vec::new();

    nodes.push(Node {
        id: "input".into(),
        title: "Incoming error".into(),
        x: 40.0, y: 40.0,
        ports: vec![Port { id: "input.out".into(), side: PortSide::Out, label: "match".into(), kind: "error".into() }],
    });

    let rules = value.get("rule").and_then(|v| v.as_array()).cloned().unwrap_or_default();
    let policies = value.get("policy").and_then(|v| v.as_table()).cloned().unwrap_or_default();

    // rule nodes
    let mut code_positions: std::collections::BTreeMap<String, String> = std::collections::BTreeMap::new();
    for (i, rule) in rules.iter().enumerate() {
        let id = rule.get("id").and_then(|v| v.as_str()).unwrap_or("rule");
        let code = rule.get("code").and_then(|v| v.as_str()).unwrap_or("UNKNOWN");
        let when = rule.get("when").cloned().unwrap_or(toml::Value::Table(Default::default()));
        let when_s = shorten(&when.to_string(), 42);
        let nid = format!("rule:{i}");
        nodes.push(Node {
            id: nid.clone(),
            title: format!("{id}\n{when_s}"),
            x: 300.0, y: 40.0 + (i as f64) * 95.0,
            ports: vec![
                Port { id: format!("{nid}.in"), side: PortSide::In, label: "in".into(), kind: "error".into() },
                Port { id: format!("{nid}.out"), side: PortSide::Out, label: code.into(), kind: "code".into() },
            ],
        });
        links.push(Link { id: format!("l:in:{i}"), from_port: "input.out".into(), to_port: format!("{nid}.in"), order: Some((i as u32) + 1) });

        let code_node_id = format!("code:{code}");
        if !code_positions.contains_key(code) {
            let policy = policies.get(code).and_then(|v| v.as_table());
            let cooldown = policy.and_then(|p| p.get("cooldown")).and_then(|v| v.as_str()).unwrap_or("-");
            let temp = policy.and_then(|p| p.get("temporary")).map(|v| v.to_string()).unwrap_or_else(|| "-".into());
            nodes.push(Node {
                id: code_node_id.clone(),
                title: format!("{code}\ncooldown={cooldown} temp={temp}"),
                x: 700.0, y: 40.0 + (code_positions.len() as f64) * 100.0,
                ports: vec![Port { id: format!("{code_node_id}.in"), side: PortSide::In, label: "code".into(), kind: "code".into() }],
            });
            code_positions.insert(code.to_string(), code_node_id.clone());
        }
        let to = code_positions.get(code).cloned().unwrap();
        links.push(Link { id: format!("l:rule:{i}"), from_port: format!("{nid}.out"), to_port: format!("{to}.in"), order: None });
    }

    Graph { nodes, links }
}

fn graph_from_router(value: &toml::Value, base_dir: Option<&std::path::Path>) -> Graph {
    let mut nodes: Vec<Node> = Vec::new();
    let mut links: Vec<Link> = Vec::new();

    let provider = value.get("provider").and_then(|v| v.as_table());
    let provider_id = provider
        .and_then(|p| p.get("id"))
        .and_then(|v| v.as_str())
        .unwrap_or("provider")
        .to_string();
    let provider_name = provider
        .and_then(|p| p.get("name"))
        .and_then(|v| v.as_str())
        .unwrap_or(&provider_id)
        .to_string();

    let mut provider_ports = vec![Port {
        id: format!("prov:{provider_id}.in"),
        side: PortSide::In,
        label: "input".into(),
        kind: "flow".into(),
    }];

    // tiers
    let mut tier_ids: Vec<String> = Vec::new();
    if let Some(tiers) = provider.and_then(|p| p.get("tiers")).and_then(|v| v.as_table()) {
        for k in tiers.keys() { tier_ids.push(k.clone()); }
    }
    if let Some(p) = provider {
        for k in p.keys() {
            if k.starts_with("tier") && k[4..].chars().all(|c| c.is_ascii_digit()) && !tier_ids.contains(k) {
                tier_ids.push(k.clone());
            }
        }
    }
    tier_ids.sort();
    tier_ids.dedup();

    for (i, tid) in tier_ids.iter().enumerate() {
        let port_id = format!("prov:{provider_id}.tier.{tid}");
        provider_ports.push(Port {
            id: port_id.clone(),
            side: PortSide::Out,
            label: tid.clone(),
            kind: "tier".into(),
        });
        let label = provider
            .and_then(|p| p.get("tiers"))
            .and_then(|v| v.as_table())
            .and_then(|t| t.get(tid))
            .and_then(|v| v.as_str())
            .unwrap_or("");
        let limits = provider
            .and_then(|p| p.get(tid))
            .and_then(|v| v.as_table())
            .and_then(|t| t.get("limits"))
            .and_then(|v| v.as_table());
        let mut parts: Vec<String> = Vec::new();
        if !label.is_empty() { parts.push(label.to_string()); }
        for k in ["rpm", "rpd", "tpm", "tpd"] {
            if let Some(v) = limits.and_then(|t| t.get(k)) {
                parts.push(format!("{k}={v}"));
            }
        }
        let title = if parts.is_empty() { tid.clone() } else { format!("{tid}\n{}", parts.join(" ")) };
        let tnode_id = format!("tier:{provider_id}:{tid}");
        nodes.push(Node {
            id: tnode_id.clone(),
            title,
            x: 360.0,
            y: 40.0 + (i as f64) * 110.0,
            ports: vec![Port {
                id: format!("tier:{provider_id}:{tid}.in"),
                side: PortSide::In,
                label: "limits".into(),
                kind: "tier".into(),
            }],
        });
        links.push(Link {
            id: format!("l:tier:{tid}"),
            from_port: port_id,
            to_port: format!("tier:{provider_id}:{tid}.in"),
            order: None,
        });
    }

    // errors mapping
    let inline_errors = value.get("errors").and_then(|v| v.as_table()).cloned();
    let template_value = if inline_errors.is_none() { load_error_template(value, base_dir) } else { None };
    let template_table = template_value.as_ref().and_then(|v| v.as_table());
    let errors = inline_errors.as_ref().or_else(|| template_table.and_then(|t| t.get("errors")).and_then(|v| v.as_table()));
    let rules = template_table.and_then(|t| t.get("rule")).and_then(|v| v.as_array());
    if errors.is_some() || rules.is_some() {
        provider_ports.push(Port {
            id: format!("prov:{provider_id}.errors"),
            side: PortSide::Out,
            label: "errors".into(),
            kind: "error".into(),
        });

        let mut err_ports: Vec<Port> = vec![Port {
            id: format!("errors:{provider_id}.in"),
            side: PortSide::In,
            label: "map".into(),
            kind: "error".into(),
        }];

        if let Some(errors) = errors {
            if let Some(codes) = errors.get("codes").and_then(|v| v.as_table()) {
                let mut i = 0usize;
                for (k, v) in codes.iter() {
                    let code = v.as_str().unwrap_or("");
                    let nid = format!("errcode:{provider_id}:{i}");
                    let out_port = format!("proverr:{provider_id}:{i}");
                    err_ports.push(Port { id: out_port.clone(), side: PortSide::Out, label: k.clone(), kind: "errcode".into() });
                    nodes.push(Node {
                        id: nid.clone(),
                        title: format!("{k} -> {code}"),
                        x: 700.0,
                        y: 40.0 + (i as f64) * 90.0,
                        ports: vec![Port { id: format!("{nid}.in"), side: PortSide::In, label: "code".into(), kind: "errcode".into() }],
                    });
                    links.push(Link { id: format!("l:err:{i}"), from_port: out_port, to_port: format!("{nid}.in"), order: None });
                    i += 1;
                }
            }

            // status_messages
            if let Some(sm) = errors.get("status_messages").and_then(|v| v.as_table()) {
                let mut i = 0usize;
                for (status, map) in sm.iter() {
                    if let Some(map) = map.as_table() {
                        for (text, code) in map.iter() {
                            let code = code.as_str().unwrap_or("");
                            let nid = format!("errmsg:{provider_id}:{i}");
                            let out_port = format!("provmsg:{provider_id}:{i}");
                            err_ports.push(Port { id: out_port.clone(), side: PortSide::Out, label: status.clone(), kind: "errmsg".into() });
                            nodes.push(Node {
                                id: nid.clone(),
                                title: format!("{status} \"{}\" -> {}", shorten(text, 24), code),
                                x: 700.0,
                                y: 320.0 + (i as f64) * 90.0,
                                ports: vec![Port { id: format!("{nid}.in"), side: PortSide::In, label: "msg".into(), kind: "errmsg".into() }],
                            });
                            links.push(Link { id: format!("l:msg:{i}"), from_port: out_port, to_port: format!("{nid}.in"), order: None });
                            i += 1;
                        }
                    }
                }
            }
        } else if let Some(rules) = rules {
            let mut i = 0usize;
            for rule in rules.iter().take(40) {
                let Some(rule) = rule.as_table() else { continue; };
                let id = rule.get("id").and_then(|v| v.as_str()).unwrap_or("rule");
                let code = rule.get("code").and_then(|v| v.as_str()).unwrap_or("UNKNOWN");
                let when = rule.get("when").and_then(|v| v.as_table());
                let status = when.and_then(|w| w.get("status")).map(|v| v.to_string()).unwrap_or_default();
                let mut label = status.clone();
                if label.is_empty() { label = "rule".into(); }
                let nid = format!("errrule:{provider_id}:{i}");
                let out_port = format!("provrule:{provider_id}:{i}");
                err_ports.push(Port { id: out_port.clone(), side: PortSide::Out, label, kind: "errcode".into() });
                let title = if status.is_empty() {
                    format!("{id} -> {code}")
                } else {
                    format!("{id}\n{status} -> {code}")
                };
                nodes.push(Node {
                    id: nid.clone(),
                    title,
                    x: 700.0,
                    y: 40.0 + (i as f64) * 90.0,
                    ports: vec![Port { id: format!("{nid}.in"), side: PortSide::In, label: "rule".into(), kind: "errcode".into() }],
                });
                links.push(Link { id: format!("l:errrule:{i}"), from_port: out_port, to_port: format!("{nid}.in"), order: None });
                i += 1;
            }
            if rules.len() > 40 {
                let nid = format!("errrule:{provider_id}:more");
                let out_port = format!("provrule:{provider_id}:more");
                err_ports.push(Port { id: out_port.clone(), side: PortSide::Out, label: "...".into(), kind: "errcode".into() });
                nodes.push(Node {
                    id: nid.clone(),
                    title: format!("+{} more rules", rules.len() - 40),
                    x: 700.0,
                    y: 40.0 + (40.0 * 90.0),
                    ports: vec![Port { id: format!("{nid}.in"), side: PortSide::In, label: "more".into(), kind: "errcode".into() }],
                });
                links.push(Link { id: "l:errrule:more".into(), from_port: out_port, to_port: format!("{nid}.in"), order: None });
            }
        }

        let err_title = if let Some(errors) = errors {
            format!("errors ({})", errors.get("extends").and_then(|v| v.as_str()).unwrap_or("custom"))
        } else {
            let kind = template_table.and_then(|t| t.get("kind")).and_then(|v| v.as_str()).unwrap_or("template");
            format!("errors ({kind})")
        };
        let err_node_y = 380.0;
        nodes.push(Node {
            id: format!("errors:{provider_id}"),
            title: err_title,
            x: 360.0,
            y: err_node_y,
            ports: err_ports,
        });
        links.push(Link {
            id: format!("l:prov:errors:{provider_id}"),
            from_port: format!("prov:{provider_id}.errors"),
            to_port: format!("errors:{provider_id}.in"),
            order: None,
        });
    }

    // routing
    if let Some(routing) = value.get("routing").and_then(|v| v.as_table()) {
        provider_ports.push(Port { id: format!("prov:{provider_id}.routing"), side: PortSide::Out, label: "routing".into(), kind: "routing".into() });
        let roles = routing.get("preferred_roles").and_then(|v| v.as_array()).map(|a| a.iter().filter_map(|v| v.as_str()).collect::<Vec<_>>().join(", ")).unwrap_or_default();
        let strategy = routing.get("strategy").and_then(|v| v.as_str()).unwrap_or("");
        let mut title = String::from("routing");
        if !roles.is_empty() { title.push_str(&format!("\nroles: {roles}")); }
        if !strategy.is_empty() { title.push_str(&format!("\nstrategy: {strategy}")); }
        nodes.push(Node {
            id: format!("routing:{provider_id}"),
            title,
            x: 40.0,
            y: 420.0,
            ports: vec![Port { id: format!("routing:{provider_id}.in"), side: PortSide::In, label: "policy".into(), kind: "routing".into() }],
        });
        links.push(Link {
            id: format!("l:routing:{provider_id}"),
            from_port: format!("prov:{provider_id}.routing"),
            to_port: format!("routing:{provider_id}.in"),
            order: None,
        });
    }

    nodes.insert(0, Node {
        id: format!("prov:{provider_id}"),
        title: provider_name,
        x: 40.0,
        y: 40.0,
        ports: provider_ports,
    });

    // de-overlap basic y for error nodes by reflowing nodes on right side
    let mut right_y = 40.0;
    for n in nodes.iter_mut() {
        if n.x >= 700.0 {
            n.y = right_y;
            right_y += 100.0;
        }
    }

    Graph { nodes, links }
}

pub fn apply_error_rules_graph(mut value: toml::Value, graph: &Graph) -> Result<toml::Value, String> {
    let root = value.as_table_mut().ok_or("root not table")?;
    let rules = root.get_mut("rule").and_then(|v| v.as_array_mut()).ok_or("rule array missing")?;

    // map code node id -> code name
    let mut code_name_by_node: std::collections::BTreeMap<String, String> = std::collections::BTreeMap::new();
    for n in &graph.nodes {
        if let Some(code) = n.id.strip_prefix("code:") {
            code_name_by_node.insert(n.id.clone(), code.to_string());
        }
    }

    // for each rule node, find outgoing link to a code node
    for (i, rule_val) in rules.iter_mut().enumerate() {
        let rule_node_id = format!("rule:{i}");
        if let Some(link) = graph.links.iter().find(|l| l.from_port == format!("{rule_node_id}.out")) {
            if let Some(code) = code_name_by_node.get(&link.to_port.replace(".in", "")) {
                if let Some(tbl) = rule_val.as_table_mut() {
                    tbl.insert("code".into(), toml::Value::String(code.clone()));
                }
            } else {
                // maybe linked directly to node id
                let to_node = link.to_port.trim_end_matches(".in").to_string();
                if let Some(code) = code_name_by_node.get(&to_node) {
                    if let Some(tbl) = rule_val.as_table_mut() {
                        tbl.insert("code".into(), toml::Value::String(code.clone()));
                    }
                }
            }
        }
    }
    Ok(value)
}

#[cfg(feature = "gui")]
#[derive(Debug, serde::Serialize, serde::Deserialize)]
pub struct SimInput {
    pub status: Option<i64>,
    pub provider: Option<String>,
    pub body_code: String,
    pub text: String,
}

#[cfg(feature = "gui")]
#[derive(Debug, serde::Serialize, serde::Deserialize)]
pub struct SimResult {
    pub rule_id: Option<String>,
    pub code: Option<String>,
    pub cooldown: Option<String>,
}

#[cfg(feature = "gui")]
pub async fn simulate_error_rules(value: &toml::Value, input: &SimInput) -> Result<SimResult, String> {
    #[derive(serde::Serialize)]
    struct Request<'a> {
        rules: &'a toml::Value,
        input: &'a SimInput,
    }

    crate::services::runner::forgepath_json("errors", "simulate", &Request { rules: value, input }).await
}

fn shorten(s: &str, max: usize) -> String {
    if s.chars().count() <= max { return s.to_string(); }
    let mut out: String = s.chars().take(max).collect();
    out.push('…');
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn maps_router_errors_and_tiers() {
        let toml: toml::Value = toml::from_str(r#"
schema_version = 1
[provider]
id = "groq"
name = "Groq"
[provider.tiers]
tier0 = "free"
[provider.tier0.limits]
rpm = 10
[errors.codes]
"429" = "RATE_LIMIT_EXCEEDED"
"#).unwrap();
        let g = graph_from_toml(&toml, None);
        assert!(g.nodes.iter().any(|n| n.id == "prov:groq"));
        assert!(g.nodes.iter().any(|n| n.id == "tier:groq:tier0"));
        assert!(g.nodes.iter().any(|n| n.title.contains("429")));
        assert!(!g.links.is_empty());
    }

    #[test]
    fn maps_error_rules() {
        let toml: toml::Value = toml::from_str(r#"
schema_version = 1
[[rule]]
id = "r1"
code = "X"
[rule.when]
status = 500
[policy.X]
cooldown = "transient"
"#).unwrap();
        let g = graph_from_toml(&toml, None);
        assert!(g.nodes.iter().any(|n| n.id == "input"));
        assert!(g.nodes.iter().any(|n| n.id.starts_with("rule:")));
        assert!(g.nodes.iter().any(|n| n.id == "code:X"));
    }

    #[test]
    fn applies_rule_code_change_from_graph() {
        let toml: toml::Value = toml::from_str(r#"
schema_version = 1
[[rule]]
id = "r1"
code = "A"
[rule.when]
status = 500
[[rule]]
id = "r2"
code = "B"
[rule.when]
status = 503
[policy.A]
cooldown = "transient"
[policy.B]
cooldown = "none"
"#).unwrap();
        let mut g = graph_from_toml(&toml, None);
        // reconnect rule 0 to code B
        g.links.retain(|l| l.from_port != "rule:0.out");
        g.links.push(Link { id: "x".into(), from_port: "rule:0.out".into(), to_port: "code:B.in".into(), order: None });
        let updated = apply_error_rules_graph(toml, &g).unwrap();
        let rules = updated.get("rule").unwrap().as_array().unwrap();
        assert_eq!(rules[0].get("code").unwrap().as_str().unwrap(), "B");
        assert_eq!(rules[1].get("code").unwrap().as_str().unwrap(), "B");
    }

    #[test]
    fn inspector_can_round_trip_rule_conditions() {
        let value: toml::Value = toml::from_str(
            r#"when = { status_in = [429, 503], body_code_in = ["daily", "busy"], text_contains = "limit" }"#,
        )
        .unwrap();
        let condition = value.get("when").unwrap();
        let edited: toml::Value = toml::from_str(&format!("when = {condition}")).unwrap();
        assert_eq!(edited.get("when"), Some(condition));
    }
}
