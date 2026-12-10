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

fn main() {
    #[cfg(feature = "gui")]
    {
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
