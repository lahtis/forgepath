pub use crate::i18n::Lang;

/// Compatibility wrapper kept during i18n migration.
/// Source of truth for UI text is `crate::i18n` (`locales/*/main.ftl`).
#[derive(Debug, Clone, Copy)]
pub struct Strings {
    pub lang: Lang,
}

pub fn strings(lang: Lang) -> Strings {
    Strings { lang }
}
