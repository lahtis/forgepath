use fluent_bundle::{FluentArgs, FluentBundle, FluentResource};
use unic_langid::LanguageIdentifier;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Lang {
    Fi,
    En,
}

pub const SUPPORTED_LANGS: &[Lang] = &[Lang::Fi, Lang::En];

impl Lang {
    /// Add new language: add enum variant + SUPPORTED_LANGS + code/native_name + locale .ftl file.
    pub fn from_code(code: &str) -> Self {
        let code = code.trim().to_lowercase();
        for lang in SUPPORTED_LANGS {
            if lang.code() == code {
                return *lang;
            }
        }
        match code.as_str() {
            "en-us" | "en-gb" | "english" => Self::En,
            _ => Self::Fi,
        }
    }

    pub fn code(self) -> &'static str {
        match self {
            Self::Fi => "fi",
            Self::En => "en",
        }
    }

    pub fn native_name(self) -> &'static str {
        match self {
            Self::Fi => "Suomi",
            Self::En => "English",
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

    #[test]
    fn used_keys_exist_in_locales() {
        let en = keys(include_str!("locales/en/main.ftl"));
        let fi = keys(include_str!("locales/fi/main.ftl"));
        let mut used = std::collections::BTreeSet::new();
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("src");
        let mut stack = vec![root];
        let prefixes = ["common-", "chat-", "models-", "providers-", "ui-", "menu-"];
        while let Some(dir) = stack.pop() {
            for entry in std::fs::read_dir(&dir).expect("read src dir") {
                let entry = entry.expect("dir entry");
                let path = entry.path();
                if path.is_dir() {
                    stack.push(path);
                    continue;
                }
                if path.extension().and_then(|e| e.to_str()) != Some("rs") {
                    continue;
                }
                let src = std::fs::read_to_string(&path).expect("read rs");
                for marker in ["text(\"", "t(s.lang, \"", "t(s, \"", "t(lang, \""] {
                    let mut rest = src.as_str();
                    while let Some(pos) = rest.find(marker) {
                        let after = &rest[pos + marker.len()..];
                        if let Some(end) = after.find('"') {
                            let key = &after[..end];
                            if prefixes.iter().any(|p| key.starts_with(p)) {
                                used.insert(key.to_string());
                            }
                            rest = &after[end + 1..];
                        } else {
                            break;
                        }
                    }
                }
            }
        }
        let missing_en: Vec<_> = used.iter().filter(|k| !en.contains(*k)).cloned().collect();
        let missing_fi: Vec<_> = used.iter().filter(|k| !fi.contains(*k)).cloned().collect();
        assert!(missing_en.is_empty(), "keys used in code missing from en/main.ftl: {missing_en:?}");
        assert!(missing_fi.is_empty(), "keys used in code missing from fi/main.ftl: {missing_fi:?}");
    }
}
