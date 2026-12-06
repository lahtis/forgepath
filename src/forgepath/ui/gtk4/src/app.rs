use adw::prelude::*;
use libadwaita as adw;

use crate::ui::{chat_view, composer, sidebar};

pub fn run() {
    let app = adw::Application::builder()
        .application_id("io.forgepath.Gtk4")
        .build();

    app.connect_activate(build_ui);
    app.run();
}

fn build_ui(app: &adw::Application) {
    let window = adw::ApplicationWindow::builder()
        .application(app)
        .title("Forgepath")
        .default_width(1100)
        .default_height(720)
        .build();

    let split = adw::OverlaySplitView::builder()
        .sidebar_width_fraction(0.28)
        .min_sidebar_width(240.0)
        .max_sidebar_width(360.0)
        .build();

    split.set_sidebar(Some(&sidebar::build()));
    split.set_content(Some(&build_content()));

    window.set_content(Some(&split));
    window.present();
}

fn build_content() -> gtk4::Widget {
    let root = gtk4::Box::new(gtk4::Orientation::Vertical, 0);

    let header = adw::HeaderBar::new();
    root.append(&header);

    let chat = chat_view::build();
    root.append(&chat);

    let input = composer::build();
    root.append(&input);

    root.upcast()
}
