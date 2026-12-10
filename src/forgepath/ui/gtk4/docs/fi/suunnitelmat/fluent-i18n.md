# Fluent-i18n (GTK4 UI)

## Tavoite

Korvata nykyinen kovakoodattu `Strings`-rakenne Fluent-pohjaisella monikielisyydellä ennen kuin kielimäärä ja tekstimäärä kasvavat.

Nykytila:
- `src/ui/strings.rs`: `Lang` (`Fi`/`En`) + yksi iso `Strings`-rakenne + `strings(lang)`.
- Osa teksteistä on inline-`match`eina (`app.rs`).
- Kieli asetuksesta `ui_settings.language` (fi/en).

Tavoitetila:
- Fluent-viestit (`.ftl`) per kieli, käännökset embedattuna binääriin.
- Ohut Rust-rajapinta UI:lle (ei raakoja avainstringejä hajallaan).
- Helppo lisätä uusi kieli lisäämällä locale-tiedosto ja rekisteröinti.

## Miksi Fluent

- Monta kieltä tulossa → välttää ison Rust-rakenteen monistamisen.
- Nimetyt muuttujat (`{ $name }`) ja monikko-/kielisäännöt valmiina.
- Kääntäjä voi muokata `.ftl`-tiedostoja ilman Rust-muutoksia.
- Modulaarinen: pienet locale-tiedostot.

## Ehdotettu rakenne

```text
src/ui/i18n/
  mod.rs            # Lang, I18n/l10n-lataus, käännösrajapinta
  locales/
    en/main.ftl     # lähdekieli / täysi avainjoukko
    fi/main.ftl
    ...             # myöhemmin lisää kieliä
```

Vaihtoehto jos kasvaa: jaa `.ftl` alueittain (`common.ftl`, `models.ftl`, `providers.ftl`) per kieli.

## Rajapinta (suunta)

- UI kutsuu pientä rajapintaa, esim.:
  - `i18n.text("models-download")`
  - `i18n.format("models-downloading", &[("name", model_name)])`
- Domain-ryhmittely avaimissa: `common-*`, `chat-*`, `models-*`, `providers-*`, `settings-*`, `errors-*`.
- Ei inline-käännöksiä `app.rs`:ään; valikkotekstit myös i18n:n kautta.

## Migraatioaskeleet

1. **Valitse crate** (pieni, ylläpidetty): esim. `fluent-bundle` + `fluent-resmgr`/oma lataus, tai `i18n-embed-fl`/`fluent-templates` (embed). Suosi compile-time/embed-ratkaisua (ei ajonaikaisia ulkoisia tiedostoja).
2. **Lisää `i18n/`-moduuli** ja lataa `en` + `fi` embedatuista `.ftl`-tiedostoista.
3. **Siirrä avaimet vaiheittain**:
   - ensin yhteiset napit/tilat (`common`),
   - sitten models/provider/chat/settings.
4. **Korvaa `Strings`-kenttäkäyttö** kutsuilla i18n-rajapintaan.
5. **Poista inline `match lang` -tekstit** `app.rs`:stä.
6. **Säilytä kieliasetus** (`settings.toml` `language`), laajenna `Lang`/locale-koodit.
7. **Poista vanha `strings.rs`** kun kaikki viittaukset siirretty.

## Laatuvaatimukset

- Kaikki käyttäjälle näkyvät tekstit i18n:n kautta (ei hajallisia kovakoodattuja UI-tekstejä).
- Testi: `en` ja `fi` sisältävät samat avaimet; puuttuva avain näkyy selvästi testissä.
- Testi: tuntematon kielikoodi fallback `fi` (tai määritelty oletus) ja lokalisointi ei kaadu.
- Uuden kielen lisäys: lisää `locales/<lang>/main.ftl` + rekisteröi kieli + lisää valinta-asetuksiin.
- Ei `unwrap()`-panikkeja puuttuvasta viestistä normaalissa UI-polussa; loki + fallback-teksti/avain.

## Ei tässä vaiheessa

- Ei konekäännöksiä/translation-pipelinea.
- Ei runtime-latausta levyltä (embed riittää).
- Ei Python-core-tekstien lokalisointia tässä suunnitelmassa.

## Valmiin määritelmä

- `strings.rs` poistettu/korvattu `i18n/`-rakenteella.
- FI/EN toimivat kuten ennen.
- Uuden kielen lisäämisen ohje on README/AGENTS/docs:ssa.
- Testit ja `cargo check --features gui` vihreät.
