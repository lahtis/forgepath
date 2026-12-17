use gtk4::prelude::*;

pub struct ComposerParts {
    pub root: gtk4::Widget,
    pub text_view: gtk4::TextView,
    pub send_button: gtk4::Button,
    pub attach_button: gtk4::Button,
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

pub fn build(lang: crate::i18n::Lang) -> ComposerParts {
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
        .left_margin(10)
        .right_margin(10)
        .build();

    let t = crate::i18n::I18n::new(lang);
    let placeholder = gtk4::Label::builder()
        .label(&t.text("chat-composer-placeholder"))
        .halign(gtk4::Align::Start)
        .valign(gtk4::Align::Start)
        .margin_top(10)
        .margin_start(10)
        .margin_end(10)
        .sensitive(false)
        .ellipsize(gtk4::pango::EllipsizeMode::End)
        .build();

    let overlay = gtk4::Overlay::new();
    let scroller = gtk4::ScrolledWindow::builder()
        .hexpand(true)
        .min_content_height(42)
        .max_content_height(120)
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

    let attach_button = gtk4::Button::builder()
        .icon_name("mail-attachment-symbolic")
        .tooltip_text(&t.text("chat-attach-text"))
        .css_classes(["flat"])
        .build();
    attach_button.update_property(&[gtk4::accessible::Property::Label(&t.text("chat-attach-text"))]);
    attach_button.update_property(&[gtk4::accessible::Property::Description(&t.text("common-attach-text-hint"))]);

    let send_button = gtk4::Button::with_label(&t.text("common-send"));
    send_button.set_tooltip_text(Some(&t.text("common-send-hint")));
    send_button.update_property(&[gtk4::accessible::Property::Label(&t.text("common-send"))]);
    send_button.update_property(&[gtk4::accessible::Property::Description(&t.text("common-send-hint"))]);
    send_button.add_css_class("suggested-action");

    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    actions.set_margin_start(6);
    actions.set_margin_end(6);
    actions.set_margin_bottom(6);
    actions.append(&attach_button);
    actions.append(&gtk4::Box::builder().hexpand(true).build());
    actions.append(&send_button);

    let editor = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    editor.append(&overlay);
    editor.append(&actions);

    let frame = gtk4::Frame::new(None);
    frame.set_hexpand(true);
    frame.set_child(Some(&editor));

    container.append(&frame);
    ComposerParts { root: container.upcast(), text_view, send_button, attach_button }
}
