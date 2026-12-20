pub mod chat_view;
pub mod cloud_provider;
pub mod composer;
pub mod graph_view;
pub mod model_manager;
pub mod model_picker;
pub mod provider_form;
pub mod provider_picker;
pub mod provider_package;
pub mod provider_setup;
pub mod sidebar;
pub mod templates;

use std::cell::RefCell;
use std::rc::Rc;

#[derive(Clone)]
pub struct AppState {
    pub active_project: Option<String>,
    pub conversation_id: Option<String>,
    pub recent_projects: Vec<String>,
    pub dry_run: bool,
    pub lang: crate::i18n::Lang,
}

impl Default for AppState {
    fn default() -> Self {
        Self {
            active_project: None,
            conversation_id: None,
            recent_projects: Vec::new(),
            dry_run: true,
            lang: crate::i18n::Lang::Fi,
        }
    }
}

pub type SharedState = Rc<RefCell<AppState>>;

pub fn shared_state() -> SharedState {
    Rc::new(RefCell::new(AppState::default()))
}

pub mod local_setup;

pub mod geography;
#[cfg(feature = "gui")]
pub mod model_limits;
pub mod catalog_defaults_editor;

#[cfg(feature = "gui")]
pub mod node_pool;
pub mod project_providers;
pub mod api_budgets;
mod free_api_routes;

pub mod plan_history;

#[cfg(feature = "gui")]
pub mod simulation_history;

#[cfg(feature = "gui")]
pub mod simulation_archive;

pub fn combo_box_text() -> gtk4::ComboBoxText {
    let widget = gtk4::ComboBoxText::new();
    disable_scroll_while_unfocused(&widget);
    widget
}

pub fn spin_button(adjustment: Option<&gtk4::Adjustment>, climb_rate: f64, digits: u32) -> gtk4::SpinButton {
    let widget = gtk4::SpinButton::new(adjustment, climb_rate, digits);
    disable_scroll_while_unfocused(&widget);
    widget
}

pub fn drop_down_strings(strings: &[&str]) -> gtk4::DropDown {
    let widget = gtk4::DropDown::from_strings(strings);
    disable_scroll_while_unfocused(&widget);
    widget
}

pub fn disable_scroll_while_unfocused(widget: &impl gtk4::prelude::IsA<gtk4::Widget>) {
    use gtk4::prelude::*;
    let control: &gtk4::Widget = widget.as_ref();
    let is_target = control.downcast_ref::<gtk4::DropDown>().is_some()
        || control.downcast_ref::<gtk4::ComboBoxText>().is_some()
        || control.downcast_ref::<gtk4::SpinButton>().is_some();
    if !is_target {
        return;
    }
    let controller = gtk4::EventControllerScroll::new(gtk4::EventControllerScrollFlags::VERTICAL);
    let weak = control.downgrade();
    controller.connect_scroll(move |_, _, _| {
        if weak.upgrade().is_some_and(|w| w.has_focus() || w.focus_child().is_some_and(|c| c.has_focus())) {
            gtk4::glib::Propagation::Proceed
        } else {
            gtk4::glib::Propagation::Stop
        }
    });
    control.add_controller(controller);
}

pub fn settings_row(caption: &str, control: &impl gtk4::prelude::IsA<gtk4::Widget>) -> gtk4::Box {
    use gtk4::prelude::*;

    let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 16);
    let label = gtk4::Label::builder()
        .label(caption)
        .xalign(0.0)
        .valign(gtk4::Align::Center)
        .wrap(true)
        .wrap_mode(gtk4::pango::WrapMode::WordChar)
        .width_chars(14)
        .max_width_chars(18)
        .build();
    let control: &gtk4::Widget = control.as_ref();
    disable_scroll_while_unfocused(control);
    if let Some(picker) = control.downcast_ref::<gtk4::DropDown>() {
        let factory = gtk4::SignalListItemFactory::new();
        factory.connect_setup(|_, object| {
            let Some(item) = object.downcast_ref::<gtk4::ListItem>() else {
                return;
            };
            item.set_child(Some(
                &gtk4::Label::builder()
                    .xalign(0.0)
                    .wrap(true)
                    .wrap_mode(gtk4::pango::WrapMode::WordChar)
                    .max_width_chars(20)
                    .build(),
            ));
        });
        factory.connect_bind(|_, object| {
            let Some(item) = object.downcast_ref::<gtk4::ListItem>() else {
                return;
            };
            if let (Some(label), Some(value)) = (
                item.child().and_downcast::<gtk4::Label>(),
                item.item().and_downcast::<gtk4::StringObject>(),
            ) {
                label.set_text(&value.string());
            }
        });
        picker.set_factory(Some(&factory));
    } else if let Some(picker) = control.downcast_ref::<gtk4::ComboBoxText>() {
        for cell in picker
            .cells()
            .into_iter()
            .filter_map(|cell| cell.downcast::<gtk4::CellRendererText>().ok())
        {
            cell.set_wrap_mode(gtk4::pango::WrapMode::WordChar);
            cell.set_wrap_width(144);
        }
    }
    control.set_hexpand(true);
    control.update_property(&[gtk4::accessible::Property::Label(caption)]);
    row.append(&label);
    row.append(control);
    row
}

pub mod prompt_guard_models;
