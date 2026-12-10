use fluent_bundle::{FluentArgs, FluentBundle, FluentResource};
use unic_langid::LanguageIdentifier;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Lang {
    Fi,
    En,
}

impl Lang {
    pub fn from_code(code: &str) -> Self {
        match code.trim().to_lowercase().as_str() {
            "en" | "en-us" | "en-gb" | "english" => Self::En,
            _ => Self::Fi,
        }
    }

    pub fn code(self) -> &'static str {
        match self {
            Self::Fi => "fi",
            Self::En => "en",
        }
    }

    fn locale(self) -> LanguageIdentifier {
        self.code().parse().expect("valid locale")
    }
}

pub struct I18n {
    bundle: FluentBundle<FluentResource>,
    lang: Lang,
}

pub fn t(lang: Lang, key: &str) -> String {
    I18n::new(lang).text(key)
}

pub fn tf(lang: Lang, key: &str, args: &[(&str, &str)]) -> String {
    I18n::new(lang).format(key, args)
}

impl I18n {
    pub fn new(lang: Lang) -> Self {
        let mut bundle = FluentBundle::new(vec![lang.locale()]);
        bundle.set_use_isolating(false);
        let source = match lang {
            Lang::Fi => include_str!("locales/fi/main.ftl"),
            Lang::En => include_str!("locales/en/main.ftl"),
        };
        let resource = FluentResource::try_new(source.to_owned())
            .expect("embedded Fluent resource must parse");
        bundle
            .add_resource(resource)
            .expect("embedded Fluent resource must add");
        Self { bundle, lang }
    }

    pub fn lang(&self) -> Lang {
        self.lang
    }

    pub fn text(&self, id: &str) -> String {
        let Some(msg) = self.bundle.get_message(id) else {
            return id.to_string();
        };
        let Some(pattern) = msg.value() else {
            return id.to_string();
        };
        let mut errors = Vec::new();
        let value = self.bundle.format_pattern(pattern, None, &mut errors);
        if errors.is_empty() {
            value.into_owned()
        } else {
            id.to_string()
        }
    }

    pub fn format(&self, id: &str, args: &[(&str, &str)]) -> String {
        let Some(msg) = self.bundle.get_message(id) else {
            return id.to_string();
        };
        let Some(pattern) = msg.value() else {
            return id.to_string();
        };
        let mut fargs = FluentArgs::new();
        for (k, v) in args {
            fargs.set(*k, *v);
        }
        let mut errors = Vec::new();
        let value = self.bundle.format_pattern(pattern, Some(&fargs), &mut errors);
        if errors.is_empty() {
            value.into_owned()
        } else {
            id.to_string()
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    fn keys(source: &str) -> BTreeSet<String> {
        source
            .lines()
            .filter_map(|line| {
                let line = line.trim();
                if line.is_empty() || line.starts_with('#') {
                    return None;
                }
                // fluent term/attribute lines start with '.'; skip attributes for now
                if line.starts_with('.') {
                    return None;
                }
                let (key, _) = line.split_once('=')?;
                let key = key.trim();
                if key.is_empty() { None } else { Some(key.to_string()) }
            })
            .collect()
    }

    #[test]
    fn loads_embedded_locales() {
        let en = I18n::new(Lang::En);
        let fi = I18n::new(Lang::Fi);
        assert_eq!(en.text("common-save"), "Save");
        assert_eq!(fi.text("common-save"), "Tallenna");
    }

    #[test]
    fn formats_args() {
        let en = I18n::new(Lang::En);
        assert_eq!(en.format("models-downloading", &[("name", "qwen")]), "Downloading model: qwen");
    }

    #[test]
    fn locales_have_same_keys() {
        let en = keys(include_str!("locales/en/main.ftl"));
        let fi = keys(include_str!("locales/fi/main.ftl"));
        assert_eq!(en, fi, "fi/en Fluent key sets must match");
    }
}
