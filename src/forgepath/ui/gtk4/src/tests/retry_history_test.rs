use super::*;
use crate::services::projects::{self, ProjectEntry};
use gtk4::glib;
use std::time::Duration;

fn find<T: IsA<gtk4::Widget> + glib::types::StaticType + Clone + 'static>(
    widget: &gtk4::Widget,
    predicate: &impl Fn(&T) -> bool,
) -> Option<T> {
    if let Some(item) = widget.downcast_ref::<T>() {
        if predicate(item) {
            return Some(item.clone());
        }
    }
    let mut child = widget.first_child();
    while let Some(item) = child {
        if let Some(found) = find(&item, predicate) {
            return Some(found);
        }
        child = item.next_sibling();
    }
    None
}

#[test]
#[ignore = "requires a GTK display and isolated process environment"]
fn retry_history_runs_open_task_end_to_end() {
    use serde_json::json;
    use std::fs;
    adw::init().unwrap();
    use std::os::unix::fs::PermissionsExt;
    let temporary = tempfile::tempdir().unwrap();
    let dir = temporary.path();
    std::env::set_var("XDG_CONFIG_HOME", dir.join("config"));
    std::env::set_var("XDG_CACHE_HOME", dir.join("cache"));
    std::env::set_var("FORGEPATH_FIXTURE_DIR", dir);
    let executable = dir.join("fixture-cli");
    fs::write(&executable, r#"#!/bin/sh
set -eu
printf '%s\n' "$1" >> "$FORGEPATH_FIXTURE_DIR/calls"
if [ ! -f "$FORGEPATH_FIXTURE_DIR/can-succeed" ]; then
    printf '%s\n' '{"type":"error","message":"Offline fixture rejected the patch"}'
    exit 4
fi
printf '%s\n' '{"type":"patch","message":"Applied","data":"local fixture diff"}' '{"type":"success","message":"Task complete"}'
"#).unwrap();
    fs::set_permissions(&executable, fs::Permissions::from_mode(0o700)).unwrap();
    let project = dir.join("project");
    let plans = project.join("docs/plans");
    fs::create_dir_all(&plans).unwrap();
    let plan = plans.join("plan-2.md");
    fs::write(&plan, "## Tasks\n- [x] Already done\n- [ ] Resume here\n").unwrap();
    projects::add_recent_project(
        &projects::default_state_file().unwrap(),
        ProjectEntry {
            path: project.to_str().unwrap().into(),
            name: "project".into(),
            last_opened: None,
        },
        5,
    )
    .unwrap();
    let settings = crate::services::settings::default_settings_file().unwrap();
    fs::create_dir_all(settings.parent().unwrap()).unwrap();
    fs::write(
        settings,
        format!(
            "language = \"fi\"\nforgepath_bin = {:?}\nmax_context_files = 12\n",
            dir.join("fixture-cli").to_str().unwrap()
        ),
    )
    .unwrap();

    let history_dir = dirs::cache_dir()
        .unwrap()
        .join("forgepath/ui/gtk4/plan-runs");
    fs::create_dir_all(&history_dir).unwrap();
    let database = dir.join("state.sqlite");
    let writer = rusqlite::Connection::open(&database).unwrap();
    writer
        .execute_batch(
            "CREATE TABLE quota_cooldowns (scope TEXT PRIMARY KEY, expires REAL NOT NULL);",
        )
        .unwrap();
    let now = || glib::real_time() as f64 / 1_000_000.0;
    let active_until = now() + 120.0;
    let set_cooldown = |expires| {
        writer
            .execute(
                "INSERT INTO quota_cooldowns (scope, expires) VALUES ('fixture-pool', ?1)
             ON CONFLICT(scope) DO UPDATE SET expires = excluded.expires",
                [expires],
            )
            .unwrap();
    };
    set_cooldown(active_until);
    let prior = [
        json!({"event":"run_started","data":{"project":project,"plan":"plan-2.md","run_id":"old-fixture"}}),
        json!({"task":1,"event":"task_started","data":{"text":"Resume here"}}),
        json!({"task":1,"event":"model","data":{"model":"backup","status":"rate_limit","quota_reason":"shared_quota_cooldown","cooldown_until":active_until,"cooldown_db":database,"cooldown_scope":"fixture-pool","wait_seconds":28}}),
        json!({"task":1,"event":"routing_stopped","data":null}),
    ];
    fs::write(
        history_dir.join("old.jsonl"),
        prior.map(|row| row.to_string()).join("\n"),
    )
    .unwrap();

    let app = adw::Application::builder()
        .application_id("io.forgepath.OfflineRetryTest")
        .flags(gtk4::gio::ApplicationFlags::NON_UNIQUE)
        .build();
    app.register(None::<&gtk4::gio::Cancellable>).unwrap();
    build_ui(&app);
    let main = app.active_window().unwrap();
    let row = find::<gtk4::ListBoxRow>(main.upcast_ref(), &|row| {
        row.widget_name() == project.to_str().unwrap()
    })
    .unwrap();
    let list = row.parent().unwrap().downcast::<gtk4::ListBox>().unwrap();
    list.emit_by_name::<()>("row-activated", &[&row]);

    let history = || {
        main.activate_action("win.plan-history", None).unwrap();
        gtk4::Window::list_toplevels()
            .into_iter()
            .filter_map(|widget| widget.downcast::<gtk4::Window>().ok())
            .find(|window| window.is_mapped() && window.title().as_deref() == Some("Ajohistoria"))
            .unwrap()
    };
    let retry_button = |window: &gtk4::Window| {
        let old = find::<gtk4::Expander>(window.upcast_ref(), &|expander| {
            expander.label().is_some_and(|s| s.contains("old-fixture"))
        })
        .unwrap();
        old.set_expanded(true);
        let retry = find::<gtk4::Button>(old.upcast_ref(), &|b| {
            b.label().as_deref() == Some("Kokeile uudelleen")
        })
        .unwrap();
        retry
    };

    let context = glib::MainContext::default();
    let wait_for_button = |button: &gtk4::Button, sensitive| {
        let start = std::time::Instant::now();
        while button.is_sensitive() != sensitive {
            while context.pending() {
                context.iteration(false);
            }
            assert!(
                start.elapsed().as_secs() < 5,
                "retry sensitivity did not become {sensitive}"
            );
            std::thread::sleep(Duration::from_millis(20));
        }
    };
    let window = history();
    let button = retry_button(&window);
    assert!(!button.is_sensitive());
    set_cooldown(now() - 1.0);
    wait_for_button(&button, true);
    writer
        .execute(
            "DELETE FROM quota_cooldowns WHERE scope = 'fixture-pool'",
            [],
        )
        .unwrap();
    set_cooldown(now() + 120.0);
    wait_for_button(&button, false);
    assert!(window.is_mapped());
    assert!(find::<gtk4::Label>(window.upcast_ref(), &|label| {
        label.is_mapped() && label.text().contains("Ohitushetkellä 28 s")
    })
    .is_some());
    set_cooldown(now() - 1.0);
    wait_for_button(&button, true);
    let wait = |expected: &str| {
        let start = std::time::Instant::now();
        loop {
            while context.pending() {
                context.iteration(false);
            }
            let recorded = fs::read_dir(&history_dir).unwrap().flatten().any(|entry| {
                fs::read_to_string(entry.path()).is_ok_and(|text| text.contains(expected))
            });
            if recorded && start.elapsed().as_millis() >= 250 {
                break;
            }
            assert!(
                start.elapsed().as_secs() < 8,
                "run did not record {expected}"
            );
            std::thread::sleep(Duration::from_millis(20));
        }
    };
    button.emit_clicked();
    wait("cli_finished");
    assert_eq!(
        fs::read_to_string(&plan).unwrap(),
        "## Tasks\n- [x] Already done\n- [ ] Resume here\n"
    );
    let failed = history();
    let run = find::<gtk4::Expander>(failed.upcast_ref(), &|row| {
        row.label()
            .is_some_and(|s| s.starts_with("plan-2.md · run-"))
    })
    .unwrap();
    run.set_expanded(true);
    assert!(
        find::<gtk4::Label>(run.upcast_ref(), &|label| label.is_mapped()
            && label.text().contains("Offline fixture rejected the patch"))
        .is_some()
    );
    failed.close();

    fs::write(dir.join("can-succeed"), "").unwrap();
    let retry_window = history();
    let retry = retry_button(&retry_window);
    wait_for_button(&retry, true);
    retry.emit_clicked();
    wait("task_completed");
    assert_eq!(
        fs::read_to_string(dir.join("calls")).unwrap(),
        "Implement this project task: Resume here\nImplement this project task: Resume here\n"
    );
    assert_eq!(
        fs::read_to_string(plan).unwrap(),
        "## Tasks\n- [x] Already done\n- [x] Resume here\n"
    );
    let after = history();
    let completed = fs::read_dir(&history_dir)
        .unwrap()
        .flatten()
        .find(|entry| {
            fs::read_to_string(entry.path()).is_ok_and(|text| text.contains("task_completed"))
        })
        .unwrap()
        .path();
    let title = format!(
        "plan-2.md · {}",
        completed.file_stem().unwrap().to_string_lossy()
    );
    let new = find::<gtk4::Expander>(after.upcast_ref(), &|row| {
        row.label().as_deref() == Some(title.as_str())
    })
    .unwrap();
    new.set_expanded(true);
    assert!(
        find::<gtk4::Label>(new.upcast_ref(), &|label| label.is_mapped()
            && label.text().contains("Resume here\nValmis"))
        .is_some()
    );
    println!("Retry invoked only Resume here; plan checked, new history row is Valmis");
    after.close();
    main.close();
}

#[test]
#[ignore = "requires a GTK display and isolated process environment"]
fn chat_run_commands_offline() {
    use std::fs;
    adw::init().unwrap();
    use std::os::unix::fs::PermissionsExt;
    let temporary = tempfile::tempdir().unwrap();
    let dir = temporary.path();
    std::env::set_var("XDG_CONFIG_HOME", dir.join("config"));
    std::env::set_var("XDG_CACHE_HOME", dir.join("cache"));
    std::env::set_var("XDG_DATA_HOME", dir.join("data"));
    std::env::set_var("FORGEPATH_FIXTURE_DIR", dir);
    let python_source = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..");
    std::env::set_var("PYTHONPATH", python_source);
    std::env::remove_var("FORGEPATH_TRACE_FILE");
    fs::write(
        dir.join("route.py"),
        r#"
import sys
import urllib.error
from forgepath.core.config import AgentConfig
from forgepath.core import router
from pathlib import Path

config = AgentConfig.load(sys.argv[1], read_dotenv=False)
config.load_dotenv = False
config.state_db_path = str(Path(__file__).with_name("rpm.sqlite"))
calls = []

def transport(ep, **kwargs):
    calls.append(ep.name)
    if ep.name == "groq":
        raise urllib.error.HTTPError(ep.base_url, 503, "Offline Groq unavailable", {}, None)
    if ep.name != "second":
        raise AssertionError(f"Unexpected endpoint {ep.name}")
    return "offline success"

router.post_chat_completion = transport
response = router.ModelRouter.from_config(config).complete("planner", "System", "Task")
assert calls == ["groq", "second"], calls
assert response.provider_used == "second", response
"#,
    )
    .unwrap();
    let executable = dir.join("fixture-cli");
    fs::write(&executable, r#"#!/bin/sh
set -eu
if [ "$1" = errors ] && [ "$2" = simulate ]; then
    cat >/dev/null
    printf '%s\n' '{"rule_id":"offline-rule","code":"OFFLINE","cooldown":"none"}'
    exit 0
fi
printf '%s\n' "$1" >> "$FORGEPATH_FIXTURE_DIR/calls"
while [ "$#" -gt 0 ]; do
    if [ "$1" = "--config" ]; then
        cp "$2" "$FORGEPATH_FIXTURE_DIR/runner-config.toml"
        break
    fi
    shift
done
if [ ! -f "$FORGEPATH_FIXTURE_DIR/can-succeed" ]; then
    printf '%s\n' '{"type":"error","message":"Offline fixture rejected the patch"}'
    exit 4
fi
python3 "$FORGEPATH_FIXTURE_DIR/route.py" "$FORGEPATH_FIXTURE_DIR/runner-config.toml"
printf '%s\n' \
    '{"event":"model_call_started","role":"planner","provider":"fixture","model":"large","meta":{"context_window":16384,"response_reserve":512,"estimated_input_tokens":5800,"trimmed_context":{}}}' \
    '{"role":"planner","provider":"fixture","model":"large","outcome":"failover","meta":{"context_window":16384,"response_reserve":512,"estimated_input_tokens":5800,"trimmed_context":{}}}' \
    '{"event":"model_call_started","role":"planner","provider":"fixture","model":"small","meta":{"context_window":4096,"response_reserve":512,"estimated_input_tokens":3400,"trimmed_context":{"repo_map":84}}}' \
    '{"role":"planner","provider":"fixture","model":"small","outcome":"success","meta":{"context_window":4096,"response_reserve":512,"estimated_input_tokens":3400,"trimmed_context":{"repo_map":84}}}' \
    '{"event":"model_call_started","role":"coder","provider":"fixture","model":"large","meta":{"context_window":16384,"response_reserve":1536,"estimated_input_tokens":9400,"trimmed_context":{}}}' \
    '{"role":"coder","provider":"fixture","model":"large","outcome":"failover","meta":{"context_window":16384,"response_reserve":1536,"estimated_input_tokens":9400,"trimmed_context":{}}}' \
    '{"event":"model_call_started","role":"coder","provider":"fixture","model":"small","meta":{"context_window":4096,"response_reserve":1536,"estimated_input_tokens":2500,"trimmed_context":{"repo_map":84,"repo_evidence":12,"file_context":33}}}' \
    '{"role":"coder","provider":"fixture","model":"small","outcome":"success","meta":{"context_window":4096,"response_reserve":1536,"estimated_input_tokens":2500,"trimmed_context":{"repo_map":84,"repo_evidence":12,"file_context":33}}}'  >&2
printf '%s\n' '{"type":"patch","message":"Applied","data":"local fixture diff"}' '{"type":"success","message":"Task complete"}'
"#).unwrap();
    fs::set_permissions(&executable, fs::Permissions::from_mode(0o700)).unwrap();
    let project = dir.join("project");
    let plans = project.join("docs/plans");
    fs::create_dir_all(&plans).unwrap();
    let plan = plans.join("plan-1.md");
    fs::write(&plan, "## Tasks\n- [x] Already done\n- [ ] Resume here\n").unwrap();
    projects::add_recent_project(
        &projects::default_state_file().unwrap(),
        ProjectEntry {
            path: project.to_str().unwrap().into(),
            name: "project".into(),
            last_opened: None,
        },
        5,
    )
    .unwrap();
    let core_config = dir.join("base.toml");
    let base_config = "[agent]\nplanner_repo_map_chars = 12000\n\n[providers.fixture]\nmodel = \"large\"\nmodels = [\"small\"]\nbase_url = \"https://fixture.invalid/v1\"\n\n[providers.fixture.model_context_windows]\nlarge = 16384\n\n[providers.local-fixture]\nmodel = \"local-model\"\nbase_url = \"http://127.0.0.1:11434/v1\"\n";
    let base_config = format!(
        r#"{base_config}
[providers.groq]
base_url = "https://groq.invalid/v1"
model = "groq-model"
[roles]
planner = ["groq"]
coder = ["fixture"]
"#
    );
    fs::write(&core_config, &base_config).unwrap();
    let mut project_settings =
        crate::services::project_settings::load_project_settings(project.to_str().unwrap());
    project_settings.name = "project".into();
    project_settings.path = project.to_str().unwrap().into();
    project_settings.core_config_path = core_config.to_str().unwrap().into();
    crate::services::project_settings::save_project_settings(&project_settings).unwrap();
    let settings = crate::services::settings::default_settings_file().unwrap();
    fs::create_dir_all(settings.parent().unwrap()).unwrap();
    fs::write(
        settings,
        format!(
            "language = \"fi\"\nforgepath_bin = {:?}\nmax_context_files = 12\n",
            dir.join("fixture-cli").to_str().unwrap()
        ),
    )
    .unwrap();

    let history_dir = dirs::cache_dir()
        .unwrap()
        .join("forgepath/ui/gtk4/plan-runs");
    fs::create_dir_all(&history_dir).unwrap();
    let app = adw::Application::builder()
        .application_id("io.forgepath.OfflineChatRunTest")
        .flags(gtk4::gio::ApplicationFlags::NON_UNIQUE)
        .build();
    app.register(None::<&gtk4::gio::Cancellable>).unwrap();
    build_ui(&app);
    let main = app.active_window().unwrap();
    let row = find::<gtk4::ListBoxRow>(main.upcast_ref(), &|row| {
        row.widget_name() == project.to_str().unwrap()
    })
    .unwrap();
    let list = row.parent().unwrap().downcast::<gtk4::ListBox>().unwrap();
    list.emit_by_name::<()>("row-activated", &[&row]);

    main.activate_action("win.node-pool", None).unwrap();
    let pool_window = gtk4::Window::list_toplevels()
        .into_iter()
        .filter_map(|widget| widget.downcast::<gtk4::Window>().ok())
        .find(|window| window.title().as_deref() == Some("Solmupooli (Nodes)"))
        .unwrap();
    let picker = find::<gtk4::ComboBoxText>(pool_window.upcast_ref(), &|item| {
        item.widget_name() == "node-picker"
    })
    .unwrap();
    let field = |key| {
        find::<gtk4::Entry>(pool_window.upcast_ref(), &|item| item.widget_name() == key).unwrap()
    };
    assert!(picker.active_id().is_none());
    field("new-id").set_text("second");
    find::<gtk4::Button>(pool_window.upcast_ref(), &|button| {
        button.label().as_deref() == Some("Lisää solmu")
    })
    .unwrap()
    .emit_clicked();
    field("endpoint").set_text("http://127.0.0.1:11436/v1");
    field("models").set_text("small, large");
    field("max_concurrent").set_text("2");
    field("rpm_limit").set_text("1");
    assert!(
        find::<gtk4::Label>(pool_window.upcast_ref(), &|label| label.text()
            == "local · slow")
        .is_some()
    );
    find::<gtk4::Expander>(pool_window.upcast_ref(), &|item| {
        item.label().as_deref() == Some("Solmupoolin yhteiset rajat")
    })
    .unwrap()
    .set_expanded(true);
    field("failure_threshold").set_text("3");
    find::<gtk4::Button>(pool_window.upcast_ref(), &|button| {
        button.label().as_deref() == Some("Tallenna")
    })
    .unwrap()
    .emit_clicked();
    let base_config = fs::read_to_string(&core_config).unwrap();
    assert!(base_config.contains("[pool]\nfailure_threshold = 3"));
    assert_eq!(picker.active_id().as_deref(), Some("second"));
    find::<gtk4::Button>(pool_window.upcast_ref(), &|button| {
        button.label().as_deref() == Some("Liitä projektiin")
    })
    .unwrap()
    .emit_clicked();
    assert_eq!(
        crate::services::project_settings::load_project_settings(project.to_str().unwrap())
            .node_pool_selection,
        Some(vec!["second".into()]),
    );
    pool_window.close();

    let open_roles = || {
        main.activate_action("win.project-settings", None).unwrap();
        let tabs = find::<gtk4::Stack>(main.upcast_ref(), &|stack| {
            stack.child_by_name("roles").is_some()
        })
        .unwrap();
        tabs.set_visible_child_name("roles");
        tabs
    };
    let save_project = || {
        find::<gtk4::Button>(main.upcast_ref(), &|button| {
            button.is_mapped() && button.label().as_deref() == Some("Tallenna")
        })
        .unwrap()
        .emit_clicked();
    };
    let tabs = open_roles();
    let role = find::<gtk4::ComboBoxText>(tabs.upcast_ref(), &|item| {
        item.widget_name() == "pool-role-second"
    })
    .unwrap();
    assert!(role.set_active_id(Some("planner")));
    let priority = find::<gtk4::ComboBoxText>(tabs.upcast_ref(), &|item| {
        item.widget_name() == "pool-priority-second"
    })
    .unwrap();
    assert_eq!(priority.active_id().as_deref(), Some("primary"));
    assert!(priority.set_active_id(Some("fallback")));
    save_project();

    let context = glib::MainContext::default();
    main.activate_action("win.program-settings", None).unwrap();
    while context.pending() {
        context.iteration(false);
    }
    let ai_settings = find::<gtk4::Expander>(main.upcast_ref(), &|expander| {
        expander.label().as_deref() == Some("AI-perusasetukset")
    })
    .unwrap();
    ai_settings.set_expanded(true);
    let set_mode = |key: &str, value| {
        let picker = find::<gtk4::ComboBoxText>(ai_settings.upcast_ref(), &|combo| {
            combo.widget_name() == format!("{key}-mode")
        })
        .unwrap();
        assert!(picker.set_active_id(Some(value)));
    };
    set_mode("ui-settings-planner-response", "manual");
    set_mode("ui-settings-coder-response", "manual");
    for (key, value) in [
        ("ui-settings-planner-map-limit", "3000"),
        ("ui-settings-coder-map-limit", "1200"),
        ("ui-settings-planner-response", "512"),
        ("ui-settings-coder-response", "1536"),
    ] {
        find::<gtk4::Entry>(ai_settings.upcast_ref(), &|entry| {
            entry.widget_name() == key
        })
        .unwrap()
        .set_text(value);
    }
    let provider = find::<gtk4::ComboBoxText>(ai_settings.upcast_ref(), &|combo| {
        combo.widget_name() == "ui-settings-context-provider"
    })
    .unwrap();
    let model = find::<gtk4::ComboBoxText>(ai_settings.upcast_ref(), &|combo| {
        combo.widget_name() == "ui-settings-context-model"
    })
    .unwrap();
    let window = find::<gtk4::SpinButton>(ai_settings.upcast_ref(), &|spin| {
        spin.widget_name() == "ui-settings-model-windows-value"
    })
    .unwrap();
    assert_eq!(provider.active_text().as_deref(), Some(""));
    assert!(provider.set_active_id(Some("local-fixture")));
    assert!(model.set_active_id(Some("local-model")));
    set_mode("ui-settings-model-windows", "manual");
    window.set_value(8192.0);
    set_mode("ui-settings-model-windows", "auto");
    assert_eq!(window.value() as i64, 0);
    assert!(provider.set_active_id(Some("fixture")));
    assert!(model.set_active_id(Some("small")));
    set_mode("ui-settings-model-windows", "manual");
    window.set_value(4096.0);
    find::<gtk4::Button>(main.upcast_ref(), &|button| {
        button.is_mapped() && button.label().as_deref() == Some("Tallenna")
    })
    .unwrap()
    .emit_clicked();

    main.activate_action("win.show-chat", None).unwrap();
    while context.pending() {
        context.iteration(false);
    }
    let input = find::<gtk4::TextView>(main.upcast_ref(), &|view| {
        view.is_mapped() && view.is_editable()
    })
    .unwrap();
    let send = find::<gtk4::Button>(main.upcast_ref(), &|button| {
        button.is_mapped() && button.label().as_deref() == Some("Lähetä")
    })
    .unwrap();

    let submit = |command: &str, status: i32| {
        input.buffer().set_text(command);
        send.emit_clicked();
        let finished = format!("Ajo päättyi: exit=Some({status})");
        let start = std::time::Instant::now();
        while start.elapsed().as_secs() < 8 {
            while context.pending() {
                context.iteration(false);
            }
            if find::<gtk4::Label>(main.upcast_ref(), &|label| label.text() == finished).is_some() {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        panic!("{command} did not finish with exit status {status}");
    };
    submit("/run plan-1.md", 4);
    let config: toml::Value = fs::read_to_string(dir.join("runner-config.toml"))
        .unwrap()
        .parse()
        .unwrap();
    assert_eq!(
        config["agent"]["planner_repo_map_chars"].as_integer(),
        Some(3000)
    );
    assert_eq!(
        config["agent"]["coder_repo_map_chars"].as_integer(),
        Some(1200)
    );
    assert_eq!(
        config["agent"]["planner_response_tokens"].as_integer(),
        Some(512)
    );
    assert_eq!(
        config["agent"]["coder_response_tokens"].as_integer(),
        Some(1536)
    );
    assert_eq!(config["pool"]["failure_threshold"].as_integer(), Some(3));
    let nodes = &config["nodes"];
    assert_eq!(
        nodes["second"]["endpoint"].as_str(),
        Some("http://127.0.0.1:11436/v1")
    );
    assert_eq!(nodes["second"]["models"][0].as_str(), Some("small"));
    assert_eq!(nodes["second"]["models"][1].as_str(), Some("large"));
    assert_eq!(nodes["second"]["max_concurrent"].as_integer(), Some(2));
    assert_eq!(nodes["second"]["rpm_limit"].as_integer(), Some(1));
    assert_eq!(nodes["second"]["role"].as_str(), Some("planner"));
    assert_eq!(nodes["second"]["fallback"].as_bool(), Some(true));

    let windows = &config["providers"]["fixture"]["gtk4_model_context_windows"];
    assert_eq!(windows["small"].as_integer(), Some(4096));
    assert!(config["providers"]["local-fixture"]
        .get("gtk4_model_context_windows")
        .is_none());
    assert_eq!(fs::read_to_string(&core_config).unwrap(), base_config);
    assert_eq!(
        fs::read_to_string(&plan).unwrap(),
        "## Tasks\n- [x] Already done\n- [ ] Resume here\n"
    );
    fs::write(dir.join("can-succeed"), "").unwrap();
    submit("/run", 0);
    assert_eq!(
        fs::read_to_string(&plan).unwrap(),
        "## Tasks\n- [x] Already done\n- [x] Resume here\n"
    );
    assert_eq!(
        fs::read_to_string(dir.join("calls")).unwrap(),
        "Implement this project task: Resume here\nImplement this project task: Resume here\n"
    );
    let runs: Vec<_> = fs::read_dir(&history_dir)
        .unwrap()
        .map(|entry| fs::read_to_string(entry.unwrap().path()).unwrap())
        .collect();
    assert_eq!(runs.len(), 2);
    assert!(runs.iter().all(|run| run.contains("plan-1.md")));
    assert!(runs.iter().any(|run| run.contains("task_completed")));
    main.activate_action("win.plan-history", None).unwrap();
    let history = gtk4::Window::list_toplevels()
        .into_iter()
        .filter_map(|widget| widget.downcast::<gtk4::Window>().ok())
        .find(|window| window.is_mapped() && window.title().as_deref() == Some("Ajohistoria"))
        .unwrap();
    let completed_path = fs::read_dir(&history_dir)
        .unwrap()
        .flatten()
        .find(|entry| {
            fs::read_to_string(entry.path()).is_ok_and(|text| text.contains("task_completed"))
        })
        .unwrap()
        .path();
    let title = format!(
        "plan-1.md · {}",
        completed_path.file_stem().unwrap().to_string_lossy()
    );
    let completed = find::<gtk4::Expander>(history.upcast_ref(), &|expander| {
        expander.label().as_deref() == Some(title.as_str())
    })
    .unwrap();
    completed.set_expanded(true);
    while context.pending() {
        context.iteration(false);
    }
    assert!(
        runs.iter().any(|run| run.contains("context_window")),
        "{runs:?}"
    );
    let groq = find::<gtk4::Label>(completed.upcast_ref(), &|label| {
        let text = label.text();
        text.contains("planner · groq / groq-model")
            && text.contains("SERVICE_UNAVAILABLE")
            && text.contains("HTTP 503")
    })
    .expect("Groq's failure should appear in run history");
    let fallback = find::<gtk4::Label>(completed.upcast_ref(), &|label| {
        let text = label.text();
        text.contains("planner · second / small")
            && text.contains("Onnistui")
            && text.contains(&crate::i18n::t(Lang::Fi, "history-model-failover"))
    })
    .expect("The local fallback should appear in run history");
    assert!(fallback.text().contains("local · slow · RPM-raja 1"));
    assert!(fallback.text().contains("RPM-jäljellä 0"));
    assert!(fallback.text().contains("Seuraava pyyntö RPM-rajan mukaan"));
    assert!(groq
        .next_sibling()
        .is_some_and(|next| &next == fallback.upcast_ref::<gtk4::Widget>()));
    let db = rusqlite::Connection::open(dir.join("rpm.sqlite")).unwrap();
    let scope: String = db
        .query_row(
            "SELECT scope FROM quota_reservations WHERE kind = 'request' AND period = 60",
            [],
            |row| row.get(0),
        )
        .unwrap();
    let live = find::<gtk4::Label>(completed.upcast_ref(), &|label| {
        label.text().contains("RPM-jäljellä nyt 0")
    })
    .expect("Live RPM should show the occupied window");
    let wait_for_rpm = |expected: &str| {
        let start = std::time::Instant::now();
        while !live.text().contains(expected) {
            assert!(
                start.elapsed().as_secs() < 5,
                "Expected {expected}, got {}",
                live.text()
            );
            while context.pending() {
                context.iteration(false);
            }
            std::thread::sleep(Duration::from_millis(20));
        }
    };
    db.execute(
        "UPDATE quota_reservations SET expires = 0 WHERE scope = ?1",
        [&scope],
    )
    .unwrap();
    wait_for_rpm("RPM-jäljellä nyt 1");
    db.execute(
        "INSERT INTO quota_reservations (id, scope, kind, period, amount, expires)
         VALUES ('parallel-run', ?1, 'request', 60, 1, ?2)",
        rusqlite::params![scope, glib::real_time() as f64 / 1_000_000.0 + 1.8],
    )
    .unwrap();
    wait_for_rpm("RPM-jäljellä nyt 0");
    assert!(live.text().contains("Seuraava pyyntö RPM-rajan mukaan"));
    wait_for_rpm("RPM-jäljellä nyt 1");
    assert!(fallback.text().contains("RPM-jäljellä 0"));
    for (role, reserve) in [("planner", 512), ("coder", 1536)] {
        for (model, window) in [("large", 16384), ("small", 4096)] {
            let name = format!("{role} · fixture / {model}");
            let budget =
                format!("Konteksti-ikkuna {window} tokenia · Vastausvaraus {reserve} tokenia");
            assert!(
                find::<gtk4::Label>(completed.upcast_ref(), &|label| {
                    label.text().contains(&name) && label.text().contains(&budget)
                })
                .is_some(),
                "{name}: {budget}"
            );
        }
    }
    for (role, expected) in [
        (
            "planner",
            vec![
                "Arvioitu syöte 3400 tokenia",
                "Repokartasta karsittu 84 riviä",
            ],
        ),
        (
            "coder",
            vec![
                "Arvioitu syöte 2500 tokenia",
                "Repokartasta karsittu 84 riviä",
                "Repoaineistosta karsittu 12 riviä",
                "Tiedostokontekstista karsittu 33 riviä",
            ],
        ),
    ] {
        let name = format!("{role} · fixture / small");
        assert!(
            find::<gtk4::Label>(completed.upcast_ref(), &|label| {
                let text = label.text();
                text.contains(&name) && expected.iter().all(|detail| text.contains(detail))
            })
            .is_some(),
            "{name}: {expected:?}"
        );
    }
    history.close();

    let tabs = open_roles();
    find::<gtk4::Button>(tabs.upcast_ref(), &|item| {
        item.widget_name() == "pool-detach-second"
    })
    .unwrap()
    .emit_clicked();
    save_project();
    let (_, generated, _, _) =
        ui::project_providers::project_run_config(project.to_str().unwrap()).unwrap();
    let after: toml::Value = fs::read_to_string(generated.unwrap().path())
        .unwrap()
        .parse()
        .unwrap();
    assert!(after["nodes"].as_table().unwrap().is_empty());
    assert!(fs::read_to_string(&core_config)
        .unwrap()
        .contains("[nodes.second]"));
    let open_blueprint = || {
        super::error_blueprint::open_error_blueprint(
            Some(main.upcast_ref()),
            "offline-fixture",
            include_str!("../../../egui/template-test-policy.toml").parse().unwrap(),
            Lang::Fi,
        );
        gtk4::Window::list_toplevels()
            .into_iter()
            .filter_map(|widget| widget.downcast::<gtk4::Window>().ok())
            .find(|window| {
                window.is_mapped()
                    && window.title().as_deref()
                        == Some(crate::i18n::t(Lang::Fi, "ui-router-open-error-blueprint").as_str())
            })
            .unwrap()
    };
    let entry = |window: &gtk4::Window| {
        let placeholder = crate::i18n::t(Lang::Fi, "ui-router-sim-provider-placeholder");
        find::<gtk4::Entry>(window.upcast_ref(), &|entry| {
            entry.placeholder_text().as_deref() == Some(placeholder.as_str())
        })
        .unwrap()
    };
    let click = |window: &gtk4::Window, key| {
        let caption = crate::i18n::t(Lang::Fi, key);
        find::<gtk4::Button>(window.upcast_ref(), &|button| {
            button.label().as_deref() == Some(caption.as_str())
        })
        .unwrap()
        .emit_clicked();
    };
    let blueprint = open_blueprint();
    entry(&blueprint).set_text("fixture-provider");
    click(&blueprint, "ui-router-simulate");
    let start = std::time::Instant::now();
    loop {
        while context.pending() {
            context.iteration(false);
        }
        if find::<gtk4::ComboBoxText>(blueprint.upcast_ref(), &|picker| {
            picker.widget_name() == "simulation-history" && picker.active_id().is_some()
        })
        .is_some()
        {
            break;
        }
        assert!(start.elapsed().as_secs() < 5, "Simulation was not saved");
        std::thread::sleep(Duration::from_millis(20));
    }
    blueprint.close();
    let reopened = open_blueprint();
    assert!(entry(&reopened).text().is_empty());
    click(&reopened, "simulation-history-open");
    assert!(find::<gtk4::Label>(reopened.upcast_ref(), &|label| label
        .text()
        .contains("offline-rule → OFFLINE"))
    .is_some());
    click(&reopened, "simulation-history-reuse");
    assert_eq!(entry(&reopened).text(), "fixture-provider");
    reopened.close();
    main.close();
}

#[test]
#[ignore = "requires a GTK display and isolated process environment"]
fn api_budgets_reopens_with_paid_allocation_and_free_usage() {
    use std::{fs, path::Path, process::Command, time::Instant};

    adw::init().unwrap();
    let temporary = tempfile::tempdir().unwrap();
    let dir = temporary.path();
    std::env::set_var("XDG_CONFIG_HOME", dir.join("config"));
    std::env::set_var("XDG_CACHE_HOME", dir.join("cache"));
    std::env::set_var("XDG_DATA_HOME", dir.join("data"));
    let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..");
    std::env::set_var("PYTHONPATH", &source);
    let database = dir.join("state.sqlite");
    let config = dir.join("project.toml");
    fs::write(&config, format!(r#"
[agent]
state_db = {database:?}
[providers.fixture]
base_url = "https://fixture.invalid/v1"
model = "fixture"
tier = "free"
[roles]
planner = ["fixture"]
coder = ["fixture"]
[api_budgets]
project_id = "budget-project"
[api_budgets.services.fixture.paid]
enabled = true
mode = "balance"
"#)).unwrap();
    assert!(Command::new("python3").arg("-c").arg(r#"
import sys
import time
from forgepath.core.api_budgets import BudgetScope
from forgepath.core.state_db import StateDB
ledger = StateDB(sys.argv[1]).api_budgets
ledger.record_usage(BudgetScope("budget-project", "fixture", "free"), "free-1",
                    int(time.time()), run_id="run", attempt_id="1", model="fixture",
                    input_tokens=12, output_tokens=7)
"#).arg(&database).status().unwrap().success());

    let project = dir.to_str().unwrap();
    let mut saved = crate::services::project_settings::load_project_settings(project);
    saved.core_config_path = config.to_str().unwrap().into();
    crate::services::project_settings::save_project_settings(&saved).unwrap();
    let settings = crate::services::settings::default_settings_file().unwrap();
    fs::create_dir_all(settings.parent().unwrap()).unwrap();
    fs::write(&settings, "language = \"fi\"\n").unwrap();

    let parent = gtk4::Window::new();
    let active = project.to_owned();
    let help = ui::project_providers::build_cloud_model_help(&parent, &settings, Lang::Fi, move || Some(active.clone()));
    help.present();
    let button = find::<gtk4::Button>(help.upcast_ref(), &|button| {
        button.label().as_deref() == Some("API-budjetit ja käyttö")
    }).unwrap();
    let open = || {
        button.emit_clicked();
        gtk4::Window::list_toplevels().into_iter()
            .filter_map(|widget| widget.downcast::<gtk4::Window>().ok())
            .find(|window| window.is_visible() && window.title().as_deref() == Some("API-budjetit ja käyttö"))
            .unwrap()
    };
    let wait_text = |window: &gtk4::Window, text: &str| {
        let start = Instant::now();
        let context = glib::MainContext::default();
        loop {
            while context.pending() { context.iteration(false); }
            if find::<gtk4::Label>(window.upcast_ref(), &|label| label.text().contains(text)).is_some() {
                break;
            }
            if start.elapsed() >= Duration::from_secs(8) {
                find::<gtk4::Label>(window.upcast_ref(), &|label| {
                    eprintln!("Budget label: {}", label.text());
                    false
                });
                panic!("missing text {text}");
            }
            std::thread::sleep(Duration::from_millis(10));
        }
    };
    let window = open();
    wait_text(&window, "Syötetokenit 12");
    let route = find::<gtk4::ComboBoxText>(window.upcast_ref(), &|_| true).unwrap();
    assert!(route.set_active_id(Some("fixture/paid")));
    let tokens = find::<gtk4::Entry>(window.upcast_ref(), &|entry| {
        entry.placeholder_text().as_deref() == Some("Lisättävät tokenit")
    }).unwrap();
    tokens.set_text("150");
    find::<gtk4::Button>(window.upcast_ref(), &|button| {
        button.label().as_deref() == Some("Kirjaa paikallinen tokenlisäys")
    }).unwrap().emit_clicked();
    wait_text(&window, "Käytettävissä 150");
    window.close();
    drop(window);

    let reopened = open();
    wait_text(&reopened, "Syötetokenit 12");
    let route = find::<gtk4::ComboBoxText>(reopened.upcast_ref(), &|_| true).unwrap();
    assert!(route.set_active_id(Some("fixture/paid")));
    wait_text(&reopened, "Käytettävissä 150");
    find::<gtk4::Button>(reopened.upcast_ref(), &|button| {
        button.label().as_deref() == Some("Vie JSON-raportti")
    }).unwrap().emit_clicked();
    let chooser = gtk4::Window::list_toplevels().into_iter()
        .find_map(|widget| widget.downcast::<gtk4::FileChooserDialog>().ok())
        .unwrap();
    let folder = gtk4::gio::File::for_path(dir);
    let context = glib::MainContext::default();
    let start = Instant::now();
    while chooser.current_folder().is_none() {
        while context.pending() { context.iteration(false); }
        assert!(start.elapsed() < Duration::from_secs(8), "save dialog not ready");
        std::thread::sleep(Duration::from_millis(10));
    }
    chooser.set_current_folder(Some(&folder)).unwrap();
    let start = Instant::now();
    while !chooser.current_folder().is_some_and(|current| current.equal(&folder)) {
        while context.pending() { context.iteration(false); }
        assert!(start.elapsed() < Duration::from_secs(8), "missing export folder");
        std::thread::sleep(Duration::from_millis(10));
    }
    chooser.set_current_name("test-report.json");
    find::<gtk4::Button>(chooser.upcast_ref(), &|button| {
        button.label().as_deref() == Some("Vie JSON-raportti")
    }).unwrap().emit_clicked();
    wait_text(&reopened, "Raportti tallennettu.");
    let report: serde_json::Value = serde_json::from_slice(&fs::read(dir.join("test-report.json")).unwrap()).unwrap();
    assert_eq!(report["routes"][0]["input_tokens"], 12);
    assert_eq!(report["routes"][1]["available_tokens"], 150);
    reopened.close();
    help.destroy();
}

#[test]
#[ignore = "requires a GTK display and isolated process environment"]
fn cloud_refresh_dialog_limits_writes_to_selected_model_tiers() {
    use std::{fs, os::unix::fs::PermissionsExt, time::Instant};

    adw::init().unwrap();
    let temporary = tempfile::tempdir().unwrap();
    let dir = temporary.path();
    let settings = dir.join("config/forgepath/ui/gtk4/settings.toml");
    let database = dir.join("config/forgepath/data/help.sql");
    let curl = dir.join("curl");
    fs::write(&curl, r#"#!/bin/sh
for url; do :; done
case "$url" in
    https://openrouter.ai/api/v1/models)
        printf '%s' '{"data":[
            {"id":"fixture/cached-free","name":"Updated free","pricing":{"prompt":"0","completion":"0"}},
            {"id":"fixture/cached-paid","pricing":{"prompt":"0.000002","completion":"0.000004"}},
            {"id":"fixture/unknown","pricing":{"prompt":"0.000003","completion":"0.000006"}}
        ]}200'
        ;;
    https://openrouter.ai/api/v1/models?*)
        printf '%s' '{"data":[
            {"id":"fixture/cached-free","supported_parameters":["tools"]},
            {"id":"fixture/cached-paid","supported_parameters":["tools"]},
            {"id":"fixture/unknown","supported_parameters":["tools"]}
        ]}200'
        ;;
    https://models.dev/*)
        printf '%s' '{"fixture":{"models":{}}}200'
        ;;
    https://huggingface.co/*)
        printf '%s' '[{"id":"fixture/unknown","pipeline_tag":"text-generation"}]200'
        ;;
    *) printf '404' ;;
esac
"#).unwrap();
    fs::set_permissions(&curl, fs::Permissions::from_mode(0o700)).unwrap();
    std::env::set_var("PATH", std::env::join_paths(
        std::iter::once(dir.to_owned()).chain(std::env::split_paths(
            &std::env::var_os("PATH").unwrap_or_default(),
        )),
    ).unwrap());

    let parent = gtk4::Window::new();
    let help = ui::project_providers::build_cloud_model_help(&parent, &settings, Lang::Fi, || None);
    help.present();
    let (sender, receiver) = std::sync::mpsc::channel();
    crate::services::free_api_routes::load_cached(&database, sender);
    assert!(!receiver.into_iter().any(|update| {
        matches!(update, crate::services::free_api_routes::Update::CacheError(_))
    }));
    let db = rusqlite::Connection::open(database).unwrap();
    db.execute_batch(
        "INSERT INTO providers VALUES ('openrouter', 'OpenRouter');
         INSERT INTO models VALUES ('openrouter', 'fixture/cached-free'),
                                   ('openrouter', 'fixture/cached-paid'),
                                   ('openrouter', 'fixture/unknown');
         INSERT INTO free_api_routes VALUES ('OpenRouter', 'fixture/cached-free', '', 'old', 'Old free');
         INSERT INTO paid_api_routes VALUES ('OpenRouter', 'fixture/cached-paid', '', '$1', '$2', 'old');",
    ).unwrap();

    let refresh = find::<gtk4::Button>(help.upcast_ref(), &|button| {
        button.label().as_deref() == Some("Päivitä")
    }).unwrap();
    let run = |tier: &str, data: &[&str]| {
        refresh.emit_clicked();
        let dialog = gtk4::Window::list_toplevels().into_iter()
            .filter_map(|widget| widget.downcast::<gtk4::Window>().ok())
            .find(|window| window.is_visible() && window.title().as_deref() == Some("Päivitä pilvimallit"))
            .unwrap();
        let start = find::<gtk4::Button>(dialog.upcast_ref(), &|button| {
            button.label().as_deref() == Some("Päivitä valitut")
        }).unwrap();
        let tiers = ["Ilmaiset mallit", "Vain maksulliset mallit", "Tuntematon hintataso"];
        for label in tiers {
            find::<gtk4::CheckButton>(dialog.upcast_ref(), &|check| {
                check.label().as_deref() == Some(label)
            }).unwrap().set_active(false);
        }
        assert!(!start.is_sensitive());
        for label in ["Tagit ja ominaisuudet", "Hinnat"] {
            find::<gtk4::CheckButton>(dialog.upcast_ref(), &|check| {
                check.label().as_deref() == Some(label)
            }).unwrap().set_active(data.contains(&label));
        }
        find::<gtk4::CheckButton>(dialog.upcast_ref(), &|check| {
            check.label().as_deref() == Some(tier)
        }).unwrap().set_active(true);
        assert!(start.is_sensitive());
        start.emit_clicked();
        assert!(!refresh.is_sensitive());
        let started = Instant::now();
        let context = glib::MainContext::default();
        while !refresh.is_sensitive() {
            while context.pending() { context.iteration(false); }
            assert!(started.elapsed() < Duration::from_secs(8), "refresh timed out");
            std::thread::sleep(Duration::from_millis(10));
        }
    };
    let paid_price = |model| -> Option<String> {
        use rusqlite::OptionalExtension;
        db.query_row("SELECT input_usd_per_million FROM paid_api_routes WHERE model = ?1",
            [model], |row| row.get(0)).optional().unwrap()
    };
    let has_tag = |model| -> bool {
        db.query_row("SELECT EXISTS(SELECT 1 FROM automatic_model_tags WHERE model = ?1 AND tag = 'tool_calling')",
            [model], |row| row.get(0)).unwrap()
    };

    run("Ilmaiset mallit", &["Hinnat"]);
    let free_name: String = db.query_row("SELECT name FROM free_api_routes WHERE model = 'fixture/cached-free'",
        [], |row| row.get(0)).unwrap();
    assert_eq!(free_name, "Updated free");
    assert_eq!(paid_price("fixture/cached-paid").as_deref(), Some("$1"));
    assert_eq!(paid_price("fixture/unknown"), None);
    let unchanged: (String, i64) = db.query_row(
        "SELECT checked_at, (SELECT count(*) FROM paid_api_price_history WHERE model = 'fixture/cached-paid')
         FROM paid_api_routes WHERE model = 'fixture/cached-paid'",
        [], |row| Ok((row.get(0)?, row.get(1)?)),
    ).unwrap();
    assert_eq!(unchanged, ("old".into(), 0));
    assert!(!has_tag("fixture/cached-free"));

    run("Vain maksulliset mallit", &["Tagit ja ominaisuudet"]);
    assert!(has_tag("fixture/cached-paid"));
    assert!(!has_tag("fixture/cached-free"));
    assert!(!has_tag("fixture/unknown"));
    assert_eq!(paid_price("fixture/cached-paid").as_deref(), Some("$1"));

    run("Tuntematon hintataso", &["Tagit ja ominaisuudet", "Hinnat"]);
    assert_eq!(paid_price("fixture/unknown").as_deref(), Some("$3"));
    assert!(has_tag("fixture/unknown"));
    assert_eq!(paid_price("fixture/cached-paid").as_deref(), Some("$1"));
    help.close();
    parent.close();
}

#[test]
#[ignore = "requires a GTK display, live catalog access and a configured Gemini API key"]
fn cloud_metadata_refreshes_live_catalog_tags() {
    use std::time::Instant;

    adw::init().unwrap();
    let temporary = tempfile::tempdir().unwrap();
    let settings = temporary.path().join("forgepath/ui/gtk4/settings.toml");
    let database = temporary.path().join("forgepath/data/help.sql");
    let parent = gtk4::Window::new();
    let help = ui::project_providers::build_cloud_model_help(&parent, &settings, Lang::Fi, || None);
    let db = rusqlite::Connection::open(database).unwrap();

    let models = [
        ("openrouter", "qwen/qwen3-coder"),
        ("openrouter", "openai/text-embedding-3-small"),
        ("openrouter", "black-forest-labs/flux.2-klein-4b"),
        ("fireworks", "accounts/fireworks/models/glm-5p3"),
        ("cloudflare", "@cf/openai/gpt-oss-120b"),
        ("groq", "whisper-large-v3"),
        ("gemini", "models/gemini-2.5-flash"),
        ("gemini", "models/gemini-embedding-001"),
    ];
    for (provider, model) in models {
        db.execute("INSERT OR IGNORE INTO providers VALUES (?1, ?1)", [provider]).unwrap();
        db.execute("INSERT OR IGNORE INTO models VALUES (?1, ?2)", [provider, model]).unwrap();
    }
    help.present();
    let refresh = find::<gtk4::Button>(help.upcast_ref(), &|button| {
        button.label().as_deref() == Some("Päivitä")
    }).unwrap();
    refresh.emit_clicked();
    let window = |title: &str| {
        gtk4::Window::list_toplevels().into_iter()
            .filter_map(|widget| widget.downcast::<gtk4::Window>().ok())
            .find(|window| window.is_visible() && window.title().as_deref() == Some(title))
    };
    let dialog = window("Päivitä pilvimallit").unwrap();
    find::<gtk4::CheckButton>(dialog.upcast_ref(), &|check| {
        check.label().as_deref() == Some("Hinnat")
    }).unwrap().set_active(false);
    find::<gtk4::Button>(dialog.upcast_ref(), &|button| {
        button.label().as_deref() == Some("Päivitä valitut")
    }).unwrap().emit_clicked();

    let context = glib::MainContext::default();
    let wait = |ready: &dyn Fn() -> bool| {
        let started = Instant::now();
        while !ready() {
            while context.pending() { context.iteration(false); }
            assert!(started.elapsed() < Duration::from_secs(110), "GTK4 did not finish");
            std::thread::sleep(Duration::from_millis(10));
        }
    };
    wait(&|| refresh.is_sensitive());
    for (provider, model, tag, source) in [
        ("fireworks", "accounts/fireworks/models/glm-5p3", "structured_output", "https://models.dev/api.json"),
        ("cloudflare", "@cf/openai/gpt-oss-120b", "tool_calling", "https://models.dev/api.json"),
        ("groq", "whisper-large-v3", "speech_recognition", "https://models.dev/api.json"),
        ("openrouter", "qwen/qwen3-coder", "tool_calling", "https://openrouter.ai/api/v1/models?output_modalities=all"),
        ("openrouter", "openai/text-embedding-3-small", "embeddings", "https://openrouter.ai/api/v1/models?output_modalities=all"),
        ("openrouter", "black-forest-labs/flux.2-klein-4b", "image_input", "https://huggingface.co/api/models"),
        ("gemini", "models/gemini-2.5-flash", "reasoning", "https://generativelanguage.googleapis.com/v1beta/models"),
        ("gemini", "models/gemini-embedding-001", "embeddings", "https://generativelanguage.googleapis.com/v1beta/models"),
    ] {
        let saved: bool = db.query_row(
            "SELECT EXISTS(SELECT 1 FROM automatic_model_tags
             WHERE provider = ?1 AND model = ?2 AND tag = ?3 AND source = ?4 AND checked_at <> '')",
            [provider, model, tag, source], |row| row.get(0),
        ).unwrap();
        assert!(saved, "{provider}/{model}: missing {tag} from {source}");
    }

    let search = find::<gtk4::SearchEntry>(help.upcast_ref(), &|_| true).unwrap();
    search.set_text("qwen/qwen3-coder");
    let edit_button = || {
        let model = find::<gtk4::CheckButton>(help.upcast_ref(), &|check| {
            check.is_mapped() && check.label().as_deref() == Some("qwen/qwen3-coder")
        })?;
        find::<gtk4::Button>(&model.parent()?, &|button| {
            button.label().as_deref() == Some("Muokkaa tageja")
        })
    };
    wait(&|| edit_button().is_some());
    edit_button().unwrap().emit_clicked();
    let title = "Muokkaa tageja: qwen/qwen3-coder";
    wait(&|| window(title).is_some());
    let editor = window(title).unwrap();
    let tools = find::<gtk4::CheckButton>(editor.upcast_ref(), &|check| {
        check.label().as_deref() == Some("Työkalukutsut")
    }).unwrap();
    assert!(tools.is_active());
    assert!(!tools.is_sensitive());
    editor.close();
    help.close();
    parent.close();
}

#[test]
#[ignore = "requires a GTK display, live Gemini access and a key in Forgepath’s .env"]
fn planning_chat_uses_live_gemini_key_from_dotenv() {
    use std::{fs, os::unix::fs::symlink, time::Instant};

    let dotenv = dirs::config_dir().unwrap().join("forgepath/.env");
    assert!(dotenv.is_file(), "Forgepath .env is required");
    let temporary = tempfile::tempdir().unwrap();
    let dir = temporary.path();
    std::env::set_var("XDG_CONFIG_HOME", dir.join("config"));
    std::env::set_var("XDG_CACHE_HOME", dir.join("cache"));
    std::env::set_var("XDG_DATA_HOME", dir.join("data"));
    std::env::remove_var("GEMINI_API_KEY");
    adw::init().unwrap();

    let settings = crate::services::settings::default_settings_file().unwrap();
    fs::create_dir_all(settings.parent().unwrap()).unwrap();
    symlink(dotenv, dir.join("config/forgepath/.env")).unwrap();
    fs::write(&settings, r#"
language = "fi"
active_provider_profile = "Gemini verification"
planning_prompt = "Follow the user’s short response-format request."

[[cloud_profiles]]
preset = "gemini"
name = "Gemini verification"
base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
api_format = "openai_compatible"
authentication = "bearer"
key_source = "env"
key_reference = "GEMINI_API_KEY"
models = ["gemini-3.5-flash-lite"]
discover_models = false
message_sharing = "local"
"#).unwrap();
    let project = dir.join("project");
    fs::create_dir(&project).unwrap();
    let project = project.to_str().unwrap();
    projects::add_recent_project(
        &projects::default_state_file().unwrap(),
        ProjectEntry { path: project.into(), name: "Gemini verification".into(), last_opened: None },
        5,
    ).unwrap();

    let app = adw::Application::builder()
        .application_id("io.forgepath.LiveGeminiPlanningTest")
        .flags(gtk4::gio::ApplicationFlags::NON_UNIQUE)
        .build();
    app.register(None::<&gtk4::gio::Cancellable>).unwrap();
    build_ui(&app);
    let main = app.active_window().unwrap();
    let row = find::<gtk4::ListBoxRow>(main.upcast_ref(), &|row| row.widget_name() == project).unwrap();
    let list = row.parent().unwrap().downcast::<gtk4::ListBox>().unwrap();
    list.emit_by_name::<()>("row-activated", &[&row]);
    main.activate_action("win.show-chat", None).unwrap();

    let context = glib::MainContext::default();
    while context.pending() { context.iteration(false); }
    let input = find::<gtk4::TextView>(main.upcast_ref(), &|view| {
        view.is_mapped() && view.is_editable()
    }).unwrap();
    let send = find::<gtk4::Button>(main.upcast_ref(), &|button| {
        button.is_mapped() && button.label().as_deref() == Some("Lähetä")
    }).unwrap();
    input.buffer().set_text("Reply exactly with this word: FORGEPATH-CHAT-OK");
    send.emit_clicked();

    let started = Instant::now();
    loop {
        while context.pending() { context.iteration(false); }
        if find::<gtk4::Label>(main.upcast_ref(), &|label| {
            label.text().trim() == "FORGEPATH-CHAT-OK"
        }).is_some() {
            break;
        }
        let failed = find::<gtk4::Label>(main.upcast_ref(), &|label| {
            label.text() == "error"
        }).is_some();
        assert!(!failed, "GTK4 planning chat returned an error");
        assert!(started.elapsed() < Duration::from_secs(45), "GTK4 planning chat did not return the expected reply");
        std::thread::sleep(Duration::from_millis(10));
    }
    main.close();
}

#[test]
#[ignore = "requires a GTK display, live Gemini access and a key in Forgepath’s .env"]
fn gtk_run_applies_live_gemini_change_and_shows_history() {
    use std::{fs, os::unix::fs::{symlink, PermissionsExt}, path::Path, process::Command, time::Instant};

    let dotenv = dirs::config_dir().unwrap().join("forgepath/.env");
    assert!(dotenv.is_file(), "Forgepath .env is required");
    let temporary = tempfile::tempdir().unwrap();
    let dir = temporary.path();
    std::env::set_var("XDG_CONFIG_HOME", dir.join("config"));
    std::env::set_var("XDG_CACHE_HOME", dir.join("cache"));
    std::env::set_var("XDG_DATA_HOME", dir.join("data"));
    std::env::set_var("PYTHONPATH", Path::new(env!("CARGO_MANIFEST_DIR")).join("../../.."));
    std::env::set_var("FORGEPATH_TEST_RUN_CONFIG", dir.join("run-config.toml"));
    for name in ["GEMINI_API_KEY", "FORGEPATH_TRACE_FILE", "FORGEPATH_LLM_IO_FILE"] {
        std::env::remove_var(name);
    }
    adw::init().unwrap();

    let repo = dir.join("project");
    let plans = repo.join("docs/plans");
    fs::create_dir_all(&plans).unwrap();
    let git = |args: &[&str]| {
        let output = Command::new("git").current_dir(&repo).args(args).output().unwrap();
        assert!(output.status.success(), "git {args:?} failed");
        String::from_utf8(output.stdout).unwrap()
    };
    fs::write(repo.join("greetings.py"), "def greet():\n    return \"Hello\"\n").unwrap();
    let plan = plans.join("plan-1.md");
    let task = "In greetings.py change only the return value of greet to \"Hello, GTK4!\".";
    fs::write(&plan, format!("## Tasks\n- [ ] {task}\n")).unwrap();
    git(&["init", "-q"]);
    git(&["add", "."]);
    git(&["-c", "user.name=Forgepath Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Fixture"]);

    let base_config = dir.join("base.toml");
    let base = r#"
[agent]
state_db = false
max_llm_calls_per_run = 4
[providers.gemini]
base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
model = "gemini-unselected-fixture"
api_key_env = "GEMINI_API_KEY"
timeout = 45
[roles]
planner = ["gemini"]
coder = ["gemini"]
"#;
    fs::write(&base_config, base).unwrap();
    let project = repo.to_str().unwrap();
    let mut saved = crate::services::project_settings::load_project_settings(project);
    saved.core_config_path = base_config.to_str().unwrap().into();
    saved.no_branch_default = true;
    saved.dry_run_default = false;
    saved.provider_model_candidates.insert("gemini".into(), vec!["gemini-3.5-flash-lite".into()]);
    crate::services::project_settings::save_project_settings(&saved).unwrap();
    projects::add_recent_project(
        &projects::default_state_file().unwrap(),
        ProjectEntry { path: project.into(), name: "Gemini run verification".into(), last_opened: None },
        5,
    ).unwrap();

    // Record the generated TOML, then forward the original arguments to the real CLI.
    let wrapper = dir.join("forgepath");
    fs::write(&wrapper, r#"#!/bin/sh
set -eu
previous=
for arg; do
    if [ "$previous" = --config ]; then
        cp "$arg" "$FORGEPATH_TEST_RUN_CONFIG"
        break
    fi
    previous=$arg
done
exec python3 -m forgepath.cli.main "$@"
"#).unwrap();
    fs::set_permissions(&wrapper, fs::Permissions::from_mode(0o700)).unwrap();
    let settings = crate::services::settings::default_settings_file().unwrap();
    fs::create_dir_all(settings.parent().unwrap()).unwrap();
    symlink(dotenv, dir.join("config/forgepath/.env")).unwrap();
    fs::write(&settings, format!("language = \"fi\"\nforgepath_bin = {wrapper:?}\n")).unwrap();

    let app = adw::Application::builder()
        .application_id("io.forgepath.LiveGeminiRunTest")
        .flags(gtk4::gio::ApplicationFlags::NON_UNIQUE)
        .build();
    app.register(None::<&gtk4::gio::Cancellable>).unwrap();
    build_ui(&app);
    let main = app.active_window().unwrap();
    let row = find::<gtk4::ListBoxRow>(main.upcast_ref(), &|row| row.widget_name() == project).unwrap();
    let list = row.parent().unwrap().downcast::<gtk4::ListBox>().unwrap();
    list.emit_by_name::<()>("row-activated", &[&row]);
    main.activate_action("win.show-chat", None).unwrap();

    let context = glib::MainContext::default();
    while context.pending() { context.iteration(false); }
    let input = find::<gtk4::TextView>(main.upcast_ref(), &|view| {
        view.is_mapped() && view.is_editable()
    }).unwrap();
    let send = find::<gtk4::Button>(main.upcast_ref(), &|button| {
        button.is_mapped() && button.label().as_deref() == Some("Lähetä")
    }).unwrap();
    input.buffer().set_text("/run plan-1.md");
    send.emit_clicked();

    let started = Instant::now();
    loop {
        while context.pending() { context.iteration(false); }
        if let Some(status) = find::<gtk4::Label>(main.upcast_ref(), &|label| {
            label.text().starts_with("Ajo päättyi: exit=")
        }) {
            assert_eq!(status.text(), "Ajo päättyi: exit=Some(0)");
            break;
        }
        assert!(started.elapsed() < Duration::from_secs(110), "GTK4 /run did not finish");
        std::thread::sleep(Duration::from_millis(10));
    }
    let effective: toml::Value = fs::read_to_string(dir.join("run-config.toml")).unwrap().parse().unwrap();
    let provider = &effective["providers"]["gemini"];
    assert_eq!(provider["model"].as_str(), Some("gemini-3.5-flash-lite"));
    assert_eq!(provider["api_key_env"].as_str(), Some("GEMINI_API_KEY"));
    assert_eq!(effective["roles"]["planner"][0].as_str(), Some("gemini"));
    assert_eq!(effective["roles"]["coder"][0].as_str(), Some("gemini"));
    assert_eq!(fs::read_to_string(base_config).unwrap(), base);
    assert_eq!(fs::read_to_string(repo.join("greetings.py")).unwrap(), "def greet():\n    return \"Hello, GTK4!\"\n");
    assert_eq!(fs::read_to_string(plan).unwrap(), format!("## Tasks\n- [x] {task}\n"));
    assert_eq!(git(&["status", "--porcelain"]), " M docs/plans/plan-1.md\n M greetings.py\n");

    main.activate_action("win.plan-history", None).unwrap();
    let history = gtk4::Window::list_toplevels().into_iter()
        .filter_map(|widget| widget.downcast::<gtk4::Window>().ok())
        .find(|window| window.is_mapped() && window.title().as_deref() == Some("Ajohistoria"))
        .unwrap();
    let run = find::<gtk4::Expander>(history.upcast_ref(), &|row| {
        row.label().is_some_and(|label| label.starts_with("plan-1.md · run-"))
    }).unwrap();
    run.set_expanded(true);
    while context.pending() { context.iteration(false); }
    for role in ["planner", "coder"] {
        assert!(find::<gtk4::Label>(run.upcast_ref(), &|label| {
            let text = label.text();
            text.contains(&format!("{role} · gemini / gemini-3.5-flash-lite")) && text.contains("Onnistui")
        }).is_some(), "Ajohistoria is missing the successful {role} attempt");
    }
    find::<gtk4::Button>(run.upcast_ref(), &|button| {
        button.label().as_deref() == Some("Avaa diffi")
    }).unwrap().emit_clicked();
    let diff = gtk4::Window::list_toplevels().into_iter()
        .filter_map(|widget| widget.downcast::<gtk4::Window>().ok())
        .find(|window| window.is_visible() && window.title().as_deref() == Some("Avaa diffi"))
        .unwrap();
    let view = find::<gtk4::TextView>(diff.upcast_ref(), &|_| true).unwrap();
    let buffer = view.buffer();
    let text = buffer.text(&buffer.start_iter(), &buffer.end_iter(), false);
    assert!(text.contains("+    return \"Hello, GTK4!\""));
    diff.close();
    history.close();
    main.close();
}
