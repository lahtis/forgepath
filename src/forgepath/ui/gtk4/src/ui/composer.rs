use gtk4::prelude::*;

pub fn build() -> gtk4::Widget {
    let container = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    container.set_margin_top(8);
    container.set_margin_bottom(12);
    container.set_margin_start(12);
    container.set_margin_end(12);

    let text = gtk4::TextView::builder()
        .hexpand(true)
        .wrap_mode(gtk4::WrapMode::WordChar)
        .accepts_tab(false)
        .build();
    text.buffer().set_text("Kirjoita tehtävä...", None);

    let send = gtk4::Button::with_label("Lähetä");
    send.add_css_class("suggested-action");

    // TODO: wire send to services::runner (forgepath --json)
    container.append(&text);
    container.append(&send);
    container.upcast()
}
