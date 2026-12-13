use super::*;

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
            "language = \"fi\"\nforgepath_bin = {:?}\n",
            dir.join("fixture-cli").to_str().unwrap()
        ),
    )
    .unwrap();

    let history_dir = dirs::cache_dir()
        .unwrap()
        .join("forgepath/ui/gtk4/plan-runs");
    fs::create_dir_all(&history_dir).unwrap();
    let prior = [
        json!({"event":"run_started","data":{"project":project,"plan":"plan-2.md","run_id":"old-fixture"}}),
        json!({"task":1,"event":"task_started","data":{"text":"Resume here"}}),
        json!({"task":1,"event":"model","data":{"model":"backup","status":"rate_limit","quota_reason":"shared_quota_cooldown","cooldown_until":1,"wait_seconds":28}}),
        json!({"task":1,"event":"routing_stopped","data":null}),
    ];
    fs::write(
        history_dir.join("old.jsonl"),
        prior.map(|row| row.to_string()).join("\n"),
    )
    .unwrap();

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
    let retry = || {
        let window = history();
        let old = find::<gtk4::Expander>(window.upcast_ref(), &|expander| {
            expander.label().is_some_and(|s| s.contains("old-fixture"))
        })
        .unwrap();
        old.set_expanded(true);
        let retry = find::<gtk4::Button>(old.upcast_ref(), &|b| {
            b.label().as_deref() == Some("Kokeile uudelleen")
        })
        .unwrap();
        assert!(retry.is_sensitive());
        retry.emit_clicked();
    };

    let context = glib::MainContext::default();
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
    retry();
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
    retry();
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
