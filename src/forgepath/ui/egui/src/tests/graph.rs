    use super::*;

    #[test]
    fn saved_http_rule_uses_the_same_title_as_its_template() {
        let policy: toml::Value = r#"
            [[rule]]
            id = "http-500"
            when = { status = 500 }
            code = "UNKNOWN_ERROR"
            [policy.UNKNOWN_ERROR]
        "#
        .parse()
        .unwrap();
        let graph = build(&policy);
        assert!(graph.nodes().any(|node| matches!(
            node, PolicyNode::Rule { id, label, order: Some(1), .. }
                if id == "http-500" && label == Template::Http.label()
        )));
    }

    #[test]
    fn rebuild_preserves_list_nodes_and_connections() {
        let policy: toml::Value = "fallback = { code = \"UNKNOWN_ERROR\" }\n[policy.UNKNOWN_ERROR]\n"
            .parse()
            .unwrap();
        let mut graph = build(&policy);
        let builder = graph.insert_node(
            egui::pos2(10.0, 10.0),
            PolicyNode::ListBuilder {
                input_text: String::new(),
                items: vec![ListItem {
                    text: "a".into(),
                    checked: true,
                }],
            },
        );
        let filter = graph.insert_node(egui::pos2(20.0, 10.0), PolicyNode::ListFilter);
        graph.connect(
            OutPinId {
                node: builder,
                output: 0,
            },
            InPinId {
                node: filter,
                input: 0,
            },
        );
        let rebuilt = rebuild(&policy, &graph);
        let (new_builder, items) = rebuilt
            .node_ids()
            .find_map(|(id, node)| match node {
                PolicyNode::ListBuilder { items, .. } => Some((id, items.clone())),
                _ => None,
            })
            .unwrap();
        let new_filter = rebuilt
            .node_ids()
            .find_map(|(id, node)| matches!(node, PolicyNode::ListFilter).then_some(id))
            .unwrap();
        assert_eq!(items.len(), 1);
        assert!(items[0].checked);
        assert!(
            rebuilt
                .out_pin(OutPinId {
                    node: new_builder,
                    output: 0,
                })
                .remotes
                .contains(&InPinId {
                    node: new_filter,
                    input: 0,
                })
        );
    }

