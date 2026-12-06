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
        .wrap_mode(gtk4::WrapMode::WordChar)
        .accepts_tab(false)
        .top_margin(8)
        .bottom_margin(8)
        .left_margin(8)
        .right_margin(8)
        .build();

    let scroller = gtk4::ScrolledWindow::builder()
        .hexpand(true)
        .min_content_height(48)
        .max_content_height(140)
        .child(&text_view)
        .build();

    let send_button = gtk4::Button::with_label("Lähetä");
    send_button.add_css_class("suggested-action");
    send_button.set_valign(gtk4::Align::End);

    container.append(&scroller);
    container.append(&send_button);
    ComposerParts { root: container.upcast(), text_view, send_button }
}
