use gtk4::prelude::*;

use crate::i18n::{self, Lang};
use crate::services::catalog_defaults::CatalogDefaults;

#[derive(Clone)]
pub struct GeographyPicker {
    pub widget: gtk4::DropDown,
    values: std::rc::Rc<std::cell::RefCell<Vec<String>>>,
    is_country: bool,
}

impl GeographyPicker {
    pub fn new(lang: Lang, country: bool) -> Self {
        let picker = Self {
            widget: gtk4::DropDown::from_strings(&[]),
            values: Default::default(),
            is_country: country,
        };
        picker.widget.set_expression(Some(gtk4::PropertyExpression::new(
            gtk4::StringObject::static_type(),
            None::<gtk4::Expression>,
            "string",
        )));
        picker.widget.set_enable_search(true);
        picker.reload(lang, &crate::services::catalog_defaults::load_defaults());
        picker
    }

    pub fn reload(&self, lang: Lang, defaults: &CatalogDefaults) {
        let current = self.text();
        let mut choices: Vec<(String, String)> = if self.is_country {
            defaults
                .countries
                .iter()
                .map(|c| (c.label(lang).to_owned(), c.label(lang).to_owned()))
                .collect()
        } else {
            defaults
                .regions
                .iter()
                .map(|r| (r.label(lang).to_owned(), r.id.clone()))
                .collect()
        };
        choices.sort_by_key(|(label, _)| label.to_lowercase());
        choices.insert(0, (i18n::t(lang, "ui-router-status-unspecified"), String::new()));
        self.set_choices(choices, &current);
    }

    fn set_choices(&self, choices: Vec<(String, String)>, current: &str) {
        let label = choices
            .iter()
            .find(|(_, value)| value == current)
            .map_or(current, |(label, _)| label.as_str());
        let mut labels = vec![label.to_owned()];
        let mut values = vec![current.to_owned()];
        for (choice_label, value) in choices {
            if value != current {
                labels.push(choice_label);
                values.push(value);
            }
        }
        *self.values.borrow_mut() = values;
        self.widget.set_model(Some(&gtk4::StringList::new(
            &labels.iter().map(String::as_str).collect::<Vec<_>>(),
        )));
        self.widget.set_selected(0);
    }

    pub fn set_text(&self, current: &str) {
        // Reload-style set: keep current model but ensure the value is present/selected.
        let mut values = self.values.borrow().clone();
        if values.is_empty() {
            values.push(String::new());
        }
        let pos = values.iter().position(|v| v == current);
        if let Some(pos) = pos {
            self.widget.set_selected(pos as u32);
            return;
        }
        // Value not in list: insert it at front while keeping the rest.
        let mut labels: Vec<String> = Vec::new();
        let mut new_values: Vec<String> = Vec::new();
        labels.push(current.to_owned());
        new_values.push(current.to_owned());
        for (idx, value) in values.iter().enumerate() {
            if idx == self.widget.selected() as usize {
                continue;
            }
            // We don't have labels stored; rebuild by reading model strings.
            if let Some(model) = self.widget.model() {
                if let Some(obj) = model.item(idx as u32).and_downcast::<gtk4::StringObject>() {
                    let label = obj.string().to_string();
                    if value != current {
                        labels.push(label);
                        new_values.push(value.clone());
                    }
                    continue;
                }
            }
            if value != current {
                labels.push(value.clone());
                new_values.push(value.clone());
            }
        }
        *self.values.borrow_mut() = new_values;
        self.widget.set_model(Some(&gtk4::StringList::new(
            &labels.iter().map(String::as_str).collect::<Vec<_>>(),
        )));
        self.widget.set_selected(0);
    }

    pub fn text(&self) -> String {
        self.values
            .borrow()
            .get(self.widget.selected() as usize)
            .cloned()
            .unwrap_or_default()
    }
}
