use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::*;

pub fn window(
    parent: &gtk4::Window,
    title: &str,
    description: &str,
    height: i32,
) -> (adw::Window, gtk4::Box) {
    let window = adw::Window::builder()
        .title(title)
        .default_width(620)
        .default_height(height)
        .modal(true)
        .transient_for(parent)
        .destroy_with_parent(true)
        .build();
    let toolbar = adw::ToolbarView::new();
    toolbar.add_top_bar(&adw::HeaderBar::new());
    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 18);
    page.set_margin_start(20);
    page.set_margin_end(20);
    page.set_margin_top(16);
    page.set_margin_bottom(20);
    page.append(
        &gtk4::Label::builder()
            .label(description)
            .xalign(0.0)
            .wrap(true)
            .css_classes(["dim-label"])
            .build(),
    );
    let scroller = gtk4::ScrolledWindow::builder()
        .hscrollbar_policy(gtk4::PolicyType::Never)
        .child(&page)
        .build();
    toolbar.set_content(Some(&scroller));
    window.set_content(Some(&toolbar));
    (window, page)
}

pub fn group(page: &gtk4::Box, title: &str) -> adw::PreferencesGroup {
    let group = adw::PreferencesGroup::builder().title(title).build();
    page.append(&group);
    group
}

pub fn combo(group: &adw::PreferencesGroup, title: &str, choices: &[&str]) -> adw::ComboRow {
    let row = adw::ComboRow::builder()
        .title(title)
        .model(&gtk4::StringList::new(choices))
        .build();
    group.add(&row);
    row
}
