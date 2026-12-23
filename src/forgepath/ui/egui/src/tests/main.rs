    use std::{collections::BTreeMap, ffi::OsString, fs};

    use super::*;
    use crate::{graph::PolicyNode, rules::{DraftRule, RuleEdit, SavedForm, Template}};

    const THREE_RULE_POLICY: &str = r#"schema_version = 1
rule = [{ id = "http-400", when = { status = 400 }, code = "UNKNOWN_ERROR" }, { id = "http-500", when = { status = 500 }, code = "UNKNOWN_ERROR" }, { id = "http-401", when = { status = 401 }, code = "MISSING_SESSION_ID" }]

[policy]
# Verify the UNKNOWN_ERROR cooldown policy against the implementation.
# An unknown error does not open the node circuit breaker.
[policy.UNKNOWN_ERROR]
temporary = false
node_breaker = false

[policy.MISSING_SESSION_ID]
temporary = false
cooldown = "none"
hint = "Tarkista OpenCode-istunnon vaatimukset."
"#;

    #[test]
    fn startup_loads_the_requested_policy_file_in_place() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("provider error rules.toml");
        fs::write(&path, THREE_RULE_POLICY).unwrap();

        let editor = startup_editor(Some(&path));
        assert_eq!(editor.loaded_path, path.to_string_lossy());
        assert_eq!(editor.draft, THREE_RULE_POLICY);
        assert_eq!(editor.saved_forms.len(), 3);
        assert_eq!(editor.layout_state.as_ref().unwrap().0, path.canonicalize().unwrap());
        assert_eq!(fs::read_to_string(path).unwrap(), THREE_RULE_POLICY);
    }

    #[test]
    fn template_test_policy_loads_one_editable_form_per_template() {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("template-test-policy.toml");
        let mut editor = Editor::new();
        editor.load_policy(&path).unwrap();
        let catalog: Vec<_> = Template::catalog().map(|(template, _)| template).collect();
        assert_eq!(catalog, Template::ALL);
        assert_eq!(editor.saved_forms.len(), catalog.len());
        for template in catalog {
            assert_eq!(
                editor
                    .saved_forms
                    .values()
                    .filter(|form| form.draft.template == template)
                    .count(),
                1
            );
        }
    }

    #[test]
    fn in_place_save_keeps_inline_rules_and_rejects_external_changes() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("policy.toml");
        let original = THREE_RULE_POLICY;
        fs::write(&path, original).unwrap();
        let edit = original.replace("status = 500", "status = 503");
        replace_open_policy(&path, original, &edit).unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), edit);
        let paste = original.replace("status = 500", "status = 502");
        assert!(
            replace_open_policy(&path, original, &paste)
                .unwrap_err()
                .contains("changed on disk")
        );
        assert_eq!(fs::read_to_string(&path).unwrap(), edit);
    }

    #[cfg(unix)]
    #[test]
    #[ignore = "requires Python 3 for the real ForgePath export validator"]
    fn policy_forms_remain_editable_after_export_and_in_place_save() {
        use std::os::unix::fs::PermissionsExt;

        fn labels(shape: &egui::Shape, label: &str, points: &mut Vec<egui::Pos2>) {
            match shape {
                egui::Shape::Text(text) if text.galley.text() == label => {
                    points.push(text.visual_bounding_rect().center());
                }
                egui::Shape::Vec(shapes) => {
                    for shape in shapes {
                        labels(shape, label, points);
                    }
                }
                _ => {}
            }
        }

        fn frame(
            editor: &mut Editor,
            ctx: &egui::Context,
            events: Vec<egui::Event>,
            label: &str,
        ) -> Vec<egui::Pos2> {
            let input = egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    egui::vec2(1920.0, 1200.0),
                )),
                events,
                ..Default::default()
            };
            let mut output = ctx.run_ui(input, |ui| {
                egui::CentralPanel::default().show(ui, |ui| editor.policy_graph(ui));
            });
            output.textures_delta.clear();
            let mut points = Vec::new();
            for shape in &output.shapes {
                labels(&shape.shape, label, &mut points);
            }
            points
        }

        let directory = tempfile::tempdir().unwrap();
        let executable = directory.path().join("forgepath");
        let python_src = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../..")
            .canonicalize()
            .unwrap();
        fs::write(&executable, format!(
            "#!/usr/bin/env python3\nimport sys\nsys.path.insert(0, {})\nfrom forgepath.cli.main import main\nraise SystemExit(main())\n",
            serde_json::to_string(&python_src).unwrap()
        )).unwrap();
        fs::set_permissions(&executable, fs::Permissions::from_mode(0o700)).unwrap();

        let ctx = egui::Context::default();
        let mut editor = Editor::new();
        editor.new_policy();
        graph::insert_network(&mut editor.graph, egui::pos2(-720.0, -250.0));
        for (status, code, point) in [
            (400, "INVALID_REQUEST", egui::pos2(-350.0, -270.0)),
            (503, "SERVICE_UNAVAILABLE", egui::pos2(-350.0, -35.0)),
        ] {
            graph::insert_draft(
                &mut editor.graph,
                point,
                DraftRule::for_http_test(status, code),
            );
        }

        frame(&mut editor, &ctx, vec![], "Add rule");
        for expected_count in [2, 1] {
            let mut buttons = frame(&mut editor, &ctx, vec![], "Add rule");
            buttons.sort_by(|first, second| first.y.total_cmp(&second.y));
            assert_eq!(buttons.len(), expected_count);
            let pos = buttons[0];
            for pressed in [true, false] {
                frame(
                    &mut editor,
                    &ctx,
                    vec![
                        egui::Event::PointerMoved(pos),
                        egui::Event::PointerButton {
                            pos,
                            button: egui::PointerButton::Primary,
                            pressed,
                            modifiers: egui::Modifiers::NONE,
                        },
                    ],
                    "Add rule",
                );
            }
        }
        let visible = frame(&mut editor, &ctx, vec![], "Apply");
        assert_eq!(visible.len(), 2);
        let before: BTreeMap<_, _> = editor
            .graph
            .nodes_pos()
            .filter_map(|(pos, node)| {
                if let PolicyNode::Rule { id, .. } = node {
                    Some((id.clone(), pos))
                } else {
                    None
                }
            })
            .collect();

        let path = directory.path().join("two-rules.toml");
        editor.program = executable.into();
        editor.export_path = path.to_string_lossy().into_owned();
        editor.export().unwrap();
        let mut reopened = Editor::new();
        reopened.load_policy(&path).unwrap();
        let reopened_ctx = egui::Context::default();
        assert_eq!(
            frame(&mut reopened, &reopened_ctx, vec![], "Apply").len(),
            2
        );
        assert!(frame(&mut reopened, &reopened_ctx, vec![], "Close form").is_empty());
        for (pos, node) in reopened.graph.nodes_pos() {
            if let PolicyNode::Rule { id, .. } = node {
                assert_eq!(Some(&pos), before.get(id));
                assert!(reopened.saved_forms.contains_key(id));
            }
        }
        let rules: toml::Value = reopened.draft.parse().unwrap();
        assert_eq!(rules["rule"].as_array().unwrap().len(), 2);
        assert_eq!(rules["rule"][0]["when"]["status"].as_integer(), Some(400));
        assert_eq!(rules["rule"][1]["when"]["status"].as_integer(), Some(503));

        reopened.program = editor.program;
        reopened.draft = reopened.draft.replace("status = 503", "status = 502");
        reopened.save_open_policy().unwrap();
        let mut saved_again = Editor::new();
        saved_again.load_policy(&path).unwrap();
        let parsed: toml::Value = saved_again.draft.parse().unwrap();
        assert_eq!(parsed["rule"][1]["when"]["status"].as_integer(), Some(502));
        for (pos, node) in saved_again.graph.nodes_pos() {
            if let PolicyNode::Rule { id, .. } = node {
                assert_eq!(Some(&pos), before.get(id));
            }
        }

        let three_path = directory.path().join("three-rules.toml");
        fs::write(&three_path, THREE_RULE_POLICY).unwrap();
        let mut three = Editor::new();
        three.program = reopened.program;
        three.load_policy(&three_path).unwrap();
        let positions = BTreeMap::from([
            ("http-400", egui::pos2(-352.0, -320.0)),
            ("http-500", egui::pos2(-352.0, -128.0)),
            ("http-401", egui::pos2(-352.0, 64.0)),
        ]);
        for node in three.graph.nodes_info_mut() {
            if let PolicyNode::Rule { id, .. } = &node.value {
                node.pos = positions[id.as_str()];
            }
        }
        // Change just the 500 rule by the same edit path used by its form.
        let mut edit = RuleEdit::open(&three.draft, "http-500").unwrap();
        edit.set_condition_for_test("{ status = 503 }");
        three.draft = edit.apply(&three.draft).unwrap();
        let save_ctx = egui::Context::default();
        let mut save_button = egui::Rect::NOTHING;
        for pressed in [None, Some(true), Some(false)] {
            let events = pressed.map_or_else(Vec::new, |pressed| {
                let pos = save_button.center();
                vec![
                    egui::Event::PointerMoved(pos),
                    egui::Event::PointerButton {
                        pos,
                        button: egui::PointerButton::Primary,
                        pressed,
                        modifiers: egui::Modifiers::NONE,
                    },
                ]
            });
            let mut output = save_ctx.run_ui(
                egui::RawInput {
                    events,
                    ..Default::default()
                },
                |ui| {
                    save_button = three.save_policy_control(ui).rect;
                },
            );
            output.textures_delta.clear();
        }
        assert_eq!(three.message, "Policy saved");
        let text = fs::read_to_string(&three_path).unwrap();
        assert!(text.contains("rule = ["));
        assert!(text.contains("# An unknown error does not open the node circuit breaker."));
        let mut three_reopened = Editor::new();
        three_reopened.load_policy(&three_path).unwrap();
        assert_eq!(three_reopened.saved_forms.len(), 3);
        for (pos, node) in three_reopened.graph.nodes_pos() {
            if let PolicyNode::Rule { id, .. } = node {
                assert_eq!(pos, positions[id.as_str()]);
            }
        }
        let graph_ctx = egui::Context::default();
        assert_eq!(
            frame(&mut three_reopened, &graph_ctx, vec![], "Apply").len(),
            3
        );
        let parsed: toml::Value = three_reopened.draft.parse().unwrap();
        let old: toml::Value = THREE_RULE_POLICY.parse().unwrap();
        assert_eq!(parsed["policy"], old["policy"]);
        assert_eq!(parsed["rule"][0], old["rule"][0]);
        assert_eq!(parsed["rule"][2], old["rule"][2]);
        assert_eq!(parsed["rule"][1]["when"]["status"].as_integer(), Some(503));

        let template_path = directory.path().join("template-test-policy.toml");
        fs::write(&template_path, include_str!("../../template-test-policy.toml")).unwrap();
        let mut simulator = Editor::new();
        simulator.program = three.program;
        simulator.load_policy(&template_path).unwrap();
        let templates: toml::Value = simulator.draft.parse().unwrap();
        let rules = templates["rule"].as_array().unwrap();
        for (index, rule) in rules.iter().enumerate() {
            let rule_id = rule["id"].as_str().unwrap();
            let _code = rule["code"].as_str().unwrap();
            let y = -620.0 + index as f32 * 225.0;
            for node in simulator.graph.nodes_info_mut() {
                match &node.value {
                    PolicyNode::Rule { id, .. } if id == rule_id => {
                        node.pos = egui::pos2(-560.0, y)
                    }
                    PolicyNode::PolicyTable { .. } => node.pos = egui::pos2(100.0, -620.0),
                    PolicyNode::Input => node.pos = egui::pos2(-970.0, -620.0),
                    _ => {}
                }
            }
        }

        fn has_ball(shape: &egui::Shape) -> bool {
            match shape {
                egui::Shape::Circle(circle) => {
                    circle.radius == 6.0 && circle.stroke.color == egui::Color32::BLACK
                }
                egui::Shape::Vec(shapes) => shapes.iter().any(has_ball),
                _ => false,
            }
        }

        fn simulation_frame(
            editor: &mut Editor,
            ctx: &egui::Context,
            events: Vec<egui::Event>,
        ) -> (Option<egui::Pos2>, Vec<egui::Pos2>, bool) {
            let input = egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    egui::vec2(3000.0, 3200.0),
                )),
                events,
                ..Default::default()
            };
            let mut output = ctx.run_ui(input, |ui| {
                editor.receive_result();
                egui::Panel::top("test-simulation").show(ui, |ui| editor.simulator(ui));
                egui::Panel::left("test-cases")
                    .default_size(385.0)
                    .show(ui, |ui| editor.test_cases(ui));
                egui::CentralPanel::default().show(ui, |ui| editor.policy_graph(ui));
                editor.advance_tests(ui.ctx());
            });
            output.textures_delta.clear();
            let mut buttons = Vec::new();
            let mut forms = Vec::new();
            for shape in &output.shapes {
                labels(&shape.shape, "Run all 6 tests", &mut buttons);
                labels(&shape.shape, "Apply", &mut forms);
            }
            forms.sort_by(|left, right| left.y.total_cmp(&right.y));
            (
                buttons.first().copied(),
                forms,
                output.shapes.iter().any(|entry| has_ball(&entry.shape)),
            )
        }

        let original_expected = simulator.catalog.group[0].cases[1].expected.clone();
        for fail_one in [false, true] {
            simulator.history.clear();
            simulator.active = None;
            simulator.catalog.group[0].cases[1].expected = if fail_one {
                "INTENTIONAL_TEST_MISMATCH".into()
            } else {
                original_expected.clone()
            };
            let ctx = egui::Context::default();
            simulation_frame(&mut simulator, &ctx, vec![]);
            let (button, baseline, _) = simulation_frame(&mut simulator, &ctx, vec![]);
            assert_eq!(baseline.len(), 6);
            let pos = button.expect("batch button");
            for pressed in [true, false] {
                simulation_frame(
                    &mut simulator,
                    &ctx,
                    vec![
                        egui::Event::PointerMoved(pos),
                        egui::Event::PointerButton {
                            pos,
                            button: egui::PointerButton::Primary,
                            pressed,
                            modifiers: egui::Modifiers::NONE,
                        },
                    ],
                );
            }
            let deadline = std::time::Instant::now() + std::time::Duration::from_secs(30);
            for (index, rule) in rules.iter().enumerate() {
                let drawn = loop {
                    assert!(std::time::Instant::now() < deadline, "batch timed out");
                    std::thread::sleep(std::time::Duration::from_millis(15));
                    let (_, after, drawn) = simulation_frame(&mut simulator, &ctx, vec![]);
                    assert_eq!(after, baseline, "rule forms shifted during the batch");
                    if simulator.history.len() > index {
                        break drawn;
                    }
                };
                assert!(drawn, "route ball was not painted for {}", rule["id"]);
                assert_eq!(simulator.history.len(), index + 1);
                let outcome = simulator.history[index].outcome.as_ref().unwrap();
                assert_eq!(outcome.rule_id.as_deref(), rule["id"].as_str());
                assert_eq!(outcome.code.as_deref(), rule["code"].as_str());
                let route = animation::Route::from_outcome(&simulator.graph, outcome).unwrap();
                let [
                    animation::Port::Out(_),
                    animation::Port::In(input),
                    animation::Port::Out(output),
                    animation::Port::In(_),
                ] = route.ports()
                else {
                    panic!("expected Network → rule → classification")
                };
                assert_eq!(input.node, output.node);
                assert!(
                    matches!(&simulator.graph[input.node], PolicyNode::Rule { id, .. } if Some(id.as_str()) == rule["id"].as_str())
                );
            }
            while simulator.test_run.is_some() {
                assert!(
                    std::time::Instant::now() < deadline,
                    "final route timed out"
                );
                std::thread::sleep(std::time::Duration::from_millis(15));
                let (_, after, drawn) = simulation_frame(&mut simulator, &ctx, vec![]);
                assert!(drawn);
                assert_eq!(after, baseline);
            }
            assert_eq!(simulator.history.len(), 6);
            let output = ctx.run_ui(egui::RawInput::default(), |ui| simulator.test_cases(ui));
            let mut passed_labels = Vec::new();
            let mut failed_labels = Vec::new();
            for shape in &output.shapes {
                labels(&shape.shape, "Passed", &mut passed_labels);
                labels(&shape.shape, "Failed", &mut failed_labels);
            }
            assert_eq!(passed_labels.len(), if fail_one { 5 } else { 6 });
            assert_eq!(failed_labels.len(), usize::from(fail_one));
            if fail_one {
                assert!(
                    matches!(&simulator.test_results[1], TestResult::Failed { expected, actual }
                    if expected == "INTENTIONAL_TEST_MISMATCH" && actual == "MISSING_SESSION_ID")
                );
                let mut expected_labels = Vec::new();
                let mut actual_labels = Vec::new();
                for shape in &output.shapes {
                    labels(
                        &shape.shape,
                        "Expected: INTENTIONAL_TEST_MISMATCH",
                        &mut expected_labels,
                    );
                    labels(
                        &shape.shape,
                        "Actual: MISSING_SESSION_ID",
                        &mut actual_labels,
                    );
                }
                assert_eq!(expected_labels.len(), 1);
                assert_eq!(actual_labels.len(), 1);
                assert!(
                    simulator.test_results[2..]
                        .iter()
                        .all(|result| *result == TestResult::Passed)
                );
            }
            assert_eq!(
                simulator.message,
                if fail_one {
                    "Finished 6 tests · 5 matched the expected result"
                } else {
                    "Finished 6 tests · 6 matched the expected result"
                }
            );
        }
    }

    #[test]
    fn loaded_rules_have_editable_forms_without_layout_metadata() {
        let directory = tempfile::tempdir().unwrap();
        let policy = directory.path().join("policy.toml");
        let text = EXAMPLE.replace("status = 405", "status = 405, status_in = [405, 409]");
        fs::write(&policy, text).unwrap();
        let mut editor = Editor::new();
        editor.load_policy(&policy).unwrap();
        assert!(editor.rule_edits.contains_key("http-method-not-allowed"));
    }

    #[test]
    fn new_policy_has_no_network_or_rules_and_accepts_a_network_template() {
        let mut editor = Editor::new();
        editor.loaded_path = "old.toml".into();
        editor.new_policy();
        assert!(editor.loaded_path.is_empty());
        assert_eq!(editor.graph.nodes().count(), 0);
        let policy: toml::Value = editor.draft.parse().unwrap();
        assert!(policy["rule"].as_array().unwrap().is_empty());
        assert!(policy["policy"].as_table().unwrap().is_empty());
        assert!(editor.tab == PolicyTab::RuleTemplates);
        assert!(editor.template_hint().unwrap().contains("add Network"));

        editor.add_template = Some(PaletteItem::Network);
        let mut output =
            egui::Context::default().run_ui(Default::default(), |ui| editor.policy_graph(ui));
        output.textures_delta.clear();
        assert_eq!(editor.graph.nodes().count(), 1);
        assert!(graph::network_node(&editor.graph).is_some());
        assert_eq!(editor.draft, EMPTY_POLICY);
        assert!(
            editor
                .template_hint()
                .unwrap()
                .contains("400 → INVALID_REQUEST")
        );
        graph::insert_draft(
            &mut editor.graph,
            egui::pos2(300.0, 100.0),
            DraftRule::new(Template::Http),
        );
        assert!(editor.template_hint().unwrap().contains("Add rule"));
    }

    #[test]
    fn network_can_be_removed_reopened_and_added_from_the_palette() {
        let directory = tempfile::tempdir().unwrap();
        let policy = directory.path().join("policy.toml");
        fs::write(&policy, EXAMPLE).unwrap();
        let mut editor = Editor::new();
        editor.load_policy(&policy).unwrap();
        editor.delete_rule(graph::network_node(&editor.graph).unwrap());
        editor.save_layout();
        assert_eq!(editor.draft, EXAMPLE);

        let mut reopened = Editor::new();
        reopened.load_policy(&policy).unwrap();
        assert!(graph::network_node(&reopened.graph).is_none());
        let parsed = EXAMPLE.parse().unwrap();
        let rebuilt = graph::rebuild(&parsed, &reopened.graph);
        assert!(graph::network_node(&rebuilt).is_none());

        reopened.add_template = Some(PaletteItem::Network);
        let mut output =
            egui::Context::default().run_ui(Default::default(), |ui| reopened.policy_graph(ui));
        output.textures_delta.clear();
        let source = graph::network_node(&reopened.graph).unwrap();
        let outgoing = reopened.graph.out_pin(egui_snarl::OutPinId {
            node: source,
            output: 0,
        });
        assert_eq!(outgoing.remotes.len(), 2);
        assert_eq!(reopened.draft, EXAMPLE);
    }

    #[test]
    fn reopening_a_policy_restores_positions_and_open_template_forms() {
        let directory = tempfile::tempdir().unwrap();
        let policy = directory.path().join("policy.toml");
        fs::write(&policy, EXAMPLE).unwrap();
        let id = "http-method-not-allowed";
        let mut editor = Editor::new();
        editor.load_policy(&policy).unwrap();
        let point = layout::snap(egui::pos2(483.0, 269.0));
        let rule_node = editor
            .graph
            .nodes_info_mut()
            .find(|node| {
                matches!(
                    &node.value, PolicyNode::Rule { id: rule_id, .. } if rule_id == id
                )
            })
            .unwrap();
        rule_node.pos = point;
        let document: toml::Value = EXAMPLE.parse().unwrap();
        editor.saved_forms.insert(
            id.into(),
            SavedForm::restore(Template::Http, EXAMPLE, &document["rule"][0]).unwrap(),
        );
        editor.save_layout();

        let mut reopened = Editor::new();
        reopened.load_policy(&policy).unwrap();
        assert!(reopened.graph.nodes_pos().any(|(pos, node)| {
            pos == point && matches!(node, PolicyNode::Rule { id: rule_id, .. } if rule_id == id)
        }));
        assert!(reopened.saved_forms.contains_key(id));

        assert_eq!(fs::read_to_string(policy).unwrap(), EXAMPLE);
    }

    #[test]
    fn an_open_dropdown_blocks_mouse_wheel_zoom() {
        for popup_open in [false, true] {
            let ctx = egui::Context::default();
            let canvas = egui::Rect::from_min_size(egui::Pos2::ZERO, egui::vec2(640.0, 480.0));
            let input = egui::RawInput {
                screen_rect: Some(canvas),
                events: vec![
                    egui::Event::PointerMoved(canvas.center()),
                    egui::Event::MouseWheel {
                        unit: egui::MouseWheelUnit::Point,
                        delta: egui::vec2(0.0, 120.0),
                        phase: egui::TouchPhase::Move,
                        modifiers: egui::Modifiers::NONE,
                    },
                ],
                ..Default::default()
            };
            let mut output = ctx.run_ui(input, |_| {
                if popup_open {
                    egui::Popup::open_id(&ctx, egui::Id::new("test-dropdown"));
                }
                assert_eq!(wheel_zoom(&ctx, canvas).is_none(), popup_open);
            });
            output.textures_delta.clear();
        }
    }

    #[test]
    fn deleting_fallback_preserves_the_unknown_error_policy() {
        let mut editor = Editor::new();
        let fallback = editor
            .graph
            .node_ids()
            .find_map(|(id, entry)| matches!(entry, PolicyNode::Fallback).then_some(id))
            .unwrap();
        editor.delete_rule(fallback);
        let draft: toml::Value = editor.draft.parse().unwrap();
        assert!(draft.get("fallback").is_none());
        assert!(draft["policy"].get("UNKNOWN_ERROR").is_some());
        assert!(
            !editor
                .graph
                .nodes()
                .any(|node| matches!(node, PolicyNode::Fallback))
        );
    }

    #[test]
    fn delete_key_removes_the_selected_rule_from_toml_and_graph() {
        let ctx = egui::Context::default();
        let mut editor = Editor::new();
        editor.selected_rule = editor.graph.node_ids().find_map(|(node, entry)| {
            matches!(entry, PolicyNode::Rule { id, .. } if id == "http-method-not-allowed")
                .then_some(node)
        });
        let input = egui::RawInput {
            events: vec![egui::Event::Key {
                key: egui::Key::Delete,
                physical_key: None,
                pressed: true,
                repeat: false,
                modifiers: egui::Modifiers::NONE,
            }],
            ..Default::default()
        };
        let mut output = ctx.run_ui(input, |ui| editor.policy_graph(ui));
        output.textures_delta.clear();
        assert!(!editor.draft.contains("http-method-not-allowed"));
        assert!(!editor.graph.nodes().any(
            |entry| matches!(entry, PolicyNode::Rule { id, .. } if id == "http-method-not-allowed")
        ));
        assert!(editor.draft.contains("[policy.METHOD_NOT_ALLOWED]"));
    }

    #[test]
    fn clicking_add_creates_the_selected_template_in_the_policy_graph() {
        let ctx = egui::Context::default();
        let mut editor = Editor::new();
        let mut button = egui::Rect::NOTHING;
        let screen_rect = Some(egui::Rect::from_min_size(
            egui::Pos2::ZERO,
            egui::vec2(900.0, 600.0),
        ));
        for pressed in [None, Some(true), Some(false)] {
            let events = pressed.map_or_else(Vec::new, |pressed| {
                let pos = button.center();
                vec![
                    egui::Event::PointerMoved(pos),
                    egui::Event::PointerButton {
                        pos,
                        button: egui::PointerButton::Primary,
                        pressed,
                        modifiers: egui::Modifiers::NONE,
                    },
                ]
            });
            let mut output = ctx.run_ui(
                egui::RawInput {
                    screen_rect,
                    events,
                    ..Default::default()
                },
                |ui| {
                    egui::Panel::left("test-templates").show(ui, |ui| {
                        button = editor
                            .template_row(ui, Template::MessageContains.into())
                            .rect;
                    });
                    egui::CentralPanel::default().show(ui, |ui| editor.policy_graph(ui));
                },
            );
            output.textures_delta.clear();
        }
        assert!(editor.graph.nodes().any(|node| matches!(
            node, PolicyNode::Draft(draft) if matches!(draft.template, Template::MessageContains)
        )));
    }

    #[test]
    fn dropping_a_template_on_the_canvas_adds_a_draft_node() {
        let ctx = egui::Context::default();
        let mut editor = Editor::new();
        let original = editor.draft.clone();
        let point = egui::pos2(450.0, 300.0);
        let screen_rect = Some(egui::Rect::from_min_size(
            egui::Pos2::ZERO,
            egui::vec2(900.0, 600.0),
        ));
        for pressed in [true, false] {
            let input = egui::RawInput {
                screen_rect,
                events: vec![egui::Event::PointerButton {
                    pos: point,
                    button: egui::PointerButton::Primary,
                    pressed,
                    modifiers: egui::Modifiers::NONE,
                }],
                ..Default::default()
            };
            let mut output = ctx.run_ui(input, |ui| {
                if pressed {
                    egui::DragAndDrop::set_payload(&ctx, PaletteItem::Rule(Template::Http));
                }
                editor.policy_graph(ui);
            });
            output.textures_delta.clear();
        }
        assert_eq!(
            editor
                .graph
                .nodes()
                .filter(|node| matches!(node, PolicyNode::Draft(_)))
                .count(),
            1
        );
        let draft_id = editor
            .graph
            .node_ids()
            .find_map(|(id, node)| matches!(node, PolicyNode::Draft(_)).then_some(id))
            .unwrap();
        let input = editor.graph.in_pin(egui_snarl::InPinId {
            node: draft_id,
            input: 0,
        });
        assert_eq!(input.remotes.len(), 1);
        assert!(matches!(
            editor.graph[input.remotes[0].node],
            PolicyNode::Input
        ));
        assert_eq!(editor.draft, original);
    }

    #[test]
    fn successful_response_without_error_fields_skips_policy_evaluation() {
        let case = Case {
            status: "200".into(),
            provider: "openrouter".into(),
            ..Case::default()
        };
        let outcome = evaluate(&OsString::new(), &EXAMPLE.parse().unwrap(), &case).unwrap();
        assert_eq!(outcome.summary(), "HTTP 200 → Success");
        assert!(outcome.code.is_none());
        assert!(outcome.cooldown.is_none());
    }

