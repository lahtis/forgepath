use adw::prelude::*;
use libadwaita as adw;

pub fn build() -> gtk4::Widget {
    let container = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    container.set_margin_top(12);
    container.set_margin_bottom(12);
    container.set_margin_start(12);
    container.set_margin_end(12);

    let title = gtk4::Label::builder()
        .label("Forgepath")
        .halign(gtk4::Align::Start)
        .css_classes(["title-2"])
        .build();
    container.append(&title);

    let new_project = gtk4::Button::with_label("Uusi projekti");
    let open_project = gtk4::Button::with_label("Avaa projekti");
    let settings = gtk4::Button::with_label("Asetukset");
    container.append(&new_project);
    container.append(&open_project);
    container.append(&settings);

    let recent_label = gtk4::Label::builder()
        .label("Viimeaikaiset projektit")
        .halign(gtk4::Align::Start)
        .margin_top(12)
        .css_classes(["heading"])
        .build();
    container.append(&recent_label);

    let recent_list = gtk4::ListBox::new();
    recent_list.add_css_class("boxed-list");
    // TODO: load from services::projects
    container.append(&recent_list);

    let clamp = adw::Clamp::builder().child(&container).maximum_size(360).build();
    clamp.upcast()
}
