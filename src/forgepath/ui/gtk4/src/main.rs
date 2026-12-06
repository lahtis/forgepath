#[cfg_attr(not(feature = "gui"), allow(dead_code))]
mod domain;
#[cfg_attr(not(feature = "gui"), allow(dead_code))]
mod services;

#[cfg(feature = "gui")]
mod app;
#[cfg(feature = "gui")]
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
