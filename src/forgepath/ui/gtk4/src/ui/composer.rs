use gtk4::prelude::*;

pub struct ComposerParts {
    pub root: gtk4::Widget,
    pub text_view: gtk4::TextView,
    pub send_button: gtk4::Button,
}

impl ComposerParts {
    pub fn text(&self) -> String {
        let buf = self.text_view.buffer();
        let (start, end) = buf.bounds();
        buf.text(&start, &end, false).to_string()
    }

    pub fn clear(&self) {
        self.text_view.buffer().set_text("");
    }
}

pub fn build() -> ComposerParts {
    let container = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    container.set_margin_top(8);
    container.set_margin_bottom(12);
    container.set_margin_start(12);
    container.set_margin_end(12);

    let text_view = gtk4::TextView::builder()
        .hexpand(true)
        .vexpand(true)
        .wrap_mode(gtk4::WrapMode::WordChar)
        .accepts_tab(false)
        .top_margin(10)
        .bottom_margin(10)
        .left_margin(10)
        .right_margin(10)
        .build();

    let placeholder = gtk4::Label::builder()
        .label("Kirjoita tehtävä tai komento (/toteuta, /merge)...")
        .halign(gtk4::Align::Start)
        .valign(gtk4::Align::Start)
        .margin_top(10)
        .margin_start(10)
        .margin_end(10)
        .sensitive(false)
        .wrap(true)
        .build();

    let overlay = gtk4::Overlay::new();
    let scroller = gtk4::ScrolledWindow::builder()
        .hexpand(true)
        .vexpand(true)
        .min_content_height(56)
        .max_content_height(180)
        .child(&text_view)
        .build();
    overlay.set_child(Some(&scroller));
    overlay.add_overlay(&placeholder);

    {
        let placeholder = placeholder.clone();
        let buffer = text_view.buffer();
        let update = move |buf: &gtk4::TextBuffer| {
            let (start, end) = buf.bounds();
            let text = buf.text(&start, &end, false);
            placeholder.set_visible(text.trim().is_empty());
        };
        update(&buffer);
        buffer.connect_changed(move |buf| update(buf));
    }

    let frame = gtk4::Frame::new(None);
    frame.set_hexpand(true);
    frame.set_child(Some(&overlay));

    let send_button = gtk4::Button::with_label("Lähetä");
    send_button.add_css_class("suggested-action");
    send_button.set_valign(gtk4::Align::End);
    send_button.set_margin_bottom(2);

    container.append(&frame);
    container.append(&send_button);
    ComposerParts { root: container.upcast(), text_view, send_button }
}
