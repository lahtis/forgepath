#[allow(dead_code)]
mod domain;
#[allow(dead_code)]
mod services;
#[allow(dead_code)]
mod i18n;

#[cfg(feature = "gui")]
#[allow(dead_code)]
mod app;
#[cfg(feature = "gui")]
#[allow(dead_code)]
mod ui;

#[cfg(feature = "gui")]
fn remove_legacy_gtk_bridge() {
    use std::env;

    let Some(value) = env::var_os("GTK_MODULES") else {
        return;
    };
    let mut modules: Vec<_> = env::split_paths(&value).collect();
    let original_count = modules.len();
    modules.retain(|module| module.as_os_str() != "atk-bridge");
    if modules.len() == original_count {
        return;
    }

    // Main calls this before GTK starts and before Forgepath creates any threads.
    if modules.is_empty() {
        env::remove_var("GTK_MODULES");
    } else if let Ok(value) = env::join_paths(modules) {
        env::set_var("GTK_MODULES", value);
    }
}

fn main() {
    #[cfg(feature = "gui")]
    {
        remove_legacy_gtk_bridge();
        app::run();
    }
    #[cfg(not(feature = "gui"))]
    {
        eprintln!(
            "forgepath-gtk4: GUI feature not enabled.\n\
             Build with: cargo run --features gui\n\
             Core logic tests: cargo test"
        );
    }
}
