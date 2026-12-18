use gtk4::prelude::*;

#[derive(Clone)]
pub struct ChatView {
    pub root: gtk4::Widget,
    list: gtk4::Box,
    scroller: gtk4::ScrolledWindow,
    recall_panel: gtk4::Box,
    recall_list: gtk4::Box,
    recall_title: gtk4::Label,
}

impl ChatView {
    fn scroll_to_bottom(&self) {
        let scroller = self.scroller.clone();
        gtk4::glib::idle_add_local_once(move || {
            let adj = scroller.vadjustment();
            let bottom = (adj.upper() - adj.page_size()).max(adj.lower());
            adj.set_value(bottom);
        });
    }

    pub fn begin_stream_message(&self, role: &str) -> gtk4::Label {
        let row = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
        row.set_margin_top(4);
        row.set_margin_bottom(4);
        row.set_margin_start(4);
        row.set_margin_end(4);

        let role_label = gtk4::Label::builder()
            .label(role)
            .halign(gtk4::Align::Start)
            .css_classes(["caption", "dim-label"])
            .build();
        let body = gtk4::Label::builder()
            .label("")
            .halign(gtk4::Align::Start)
            .valign(gtk4::Align::Start)
            .selectable(true)
            .wrap(true)
            .xalign(0.0)
            .build();
        row.append(&role_label);
        row.append(&body);
        self.list.append(&row);
        self.scroll_to_bottom();
        body
    }

    pub fn append_to_stream_message(&self, label: &gtk4::Label, chunk: &str) {
        let mut text = label.text().to_string();
        text.push_str(chunk);
        label.set_text(&text);
        self.scroll_to_bottom();
    }

    pub fn append_message(&self, role: &str, text: &str) {
        let row = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
        row.set_margin_top(4);
        row.set_margin_bottom(4);
        row.set_margin_start(4);
        row.set_margin_end(4);

        let role_label = gtk4::Label::builder()
            .label(role)
            .halign(gtk4::Align::Start)
            .css_classes(["caption", "dim-label"])
            .build();
        let body = gtk4::Label::builder()
            .label(text)
            .halign(gtk4::Align::Start)
            .valign(gtk4::Align::Start)
            .selectable(true)
            .wrap(true)
            .xalign(0.0)
            .build();
        row.append(&role_label);
        row.append(&body);
        self.list.append(&row);
        self.scroll_to_bottom();
    }

    pub fn clear(&self) {
        while let Some(child) = self.list.first_child() {
            self.list.remove(&child);
        }
    }

    pub fn set_recall_title(&self, title: &str) {
        self.recall_title.set_text(title);
    }

    pub fn set_recall_hints(&self, hints: &[(String, String)]) {
        while let Some(child) = self.recall_list.first_child() {
            self.recall_list.remove(&child);
        }
        if hints.is_empty() {
            self.recall_panel.set_visible(false);
            return;
        }
        for (title, detail) in hints.iter().take(6) {
            let row = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
            let t = gtk4::Label::builder()
                .label(title)
                .halign(gtk4::Align::Start)
                .wrap(true)
                .xalign(0.0)
                .css_classes(["caption"])
                .build();
            let d = gtk4::Label::builder()
                .label(detail)
                .halign(gtk4::Align::Start)
                .wrap(true)
                .xalign(0.0)
                .selectable(true)
                .css_classes(["dim-label"])
                .build();
            row.append(&t);
            row.append(&d);
            self.recall_list.append(&row);
        }
        self.recall_panel.set_visible(true);
    }
}

pub fn build(lang: crate::i18n::Lang, save_plan: impl Fn() -> Result<String, String> + 'static) -> ChatView {
    let root_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);

    let recall_panel = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
    recall_panel.set_margin_top(8);
    recall_panel.set_margin_start(12);
    recall_panel.set_margin_end(12);
    recall_panel.set_visible(false);
    let recall_title = gtk4::Label::builder()
        .label("Related notes")
        .halign(gtk4::Align::Start)
        .css_classes(["heading"])
        .build();
    let recall_list = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    recall_panel.append(&recall_title);
    recall_panel.append(&recall_list);
    root_box.append(&recall_panel);

    let scroller = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .hexpand(true)
        .build();

    let list = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    list.set_margin_top(12);
    list.set_margin_bottom(12);
    list.set_margin_start(12);
    list.set_margin_end(12);

    scroller.set_child(Some(&list));
    let copy_label = crate::i18n::t(lang, "chat-copy-all");
    let copy = gtk4::Button::with_label(&copy_label);
    copy.set_halign(gtk4::Align::End);
    copy.set_margin_end(12);
    copy.set_margin_top(6);
    let weak_list = list.downgrade();
    copy.connect_clicked(move |button| {
        let Some(list) = weak_list.upgrade() else { return; };
        let mut messages = Vec::new();
        let mut child = list.first_child();
        while let Some(widget) = child {
            child = widget.next_sibling();
            if let Some((role, body)) = widget.first_child().and_downcast::<gtk4::Label>()
                .zip(widget.last_child().and_downcast::<gtk4::Label>())
            {
                messages.push(format!("{}:\n{}", role.text(), body.text()));
            }
        }
        if !messages.is_empty() {
            button.clipboard().set_text(&messages.join("\n\n"));
        }
    });
    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    actions.set_halign(gtk4::Align::End);
    let save = gtk4::Button::with_label(&crate::i18n::t(lang, "chat-save-plan"));
    actions.append(&save);
    actions.append(&copy);
    root_box.append(&actions);
    let status = gtk4::Label::builder().xalign(0.0).wrap(true).selectable(true).build();
    status.set_accessible_role(gtk4::AccessibleRole::Status);
    status.set_visible(false);
    root_box.append(&status);
    save.connect_clicked(move |_| {
        let message = save_plan().unwrap_or_else(|error| error);
        status.set_label(&message);
        status.set_visible(true);
    });
    root_box.append(&scroller);
    let root = root_box.upcast();
    ChatView { root, list, scroller, recall_panel, recall_list, recall_title }
}
