# app.rs-pilkkominen (GTK4 UI)

## Tavoite

Pienentää `src/forgepath/ui/gtk4/src/app.rs` pilkkomalla se vastuualueittain omiin moduuleihin ilman käyttäytymismuutoksia. Tavoite on parempi luettavuus, helpompi testattavuus ja pienemmät muutokset jatkossa.

## Nykytila

- `app.rs` on yksi suuri tiedosto (~5092 riviä).
- Testimoduuli on jo siirretty pois tiedostosta kansioon `src/forgepath/ui/gtk4/src/tests/` (`#[path = "tests/retry_history_test.rs"]`).
- Suurimmat funktiot (arvio):
  - `build_router_drafts_page` ~1225 riviä (n. 1539–2763)
  - `rebuild_project_settings_page` ~909 riviä (n. 630–1538)
  - `build_ui` ~580 riviä (n. 50–629)
  - `build_settings_page` ~343 riviä (n. 3126–3468)
  - `handle_user_input` ~276 riviä (n. 4063–4338)

## Ehdotettu rakenne

```text
src/forgepath/ui/gtk4/src/
  app.rs                # ohut moduulijulkistus / run() tai siirtymävaiheen koordinaattori
  app/
    mod.rs              # pub(crate) rajapinta ja yhteiset tyypit
    window.rs           # build_ui / ikkunan kokoaminen
    router_drafts_page.rs
    project_settings.rs
    settings_page.rs
    chat.rs             # handle_user_input + chat-kytkennät
    mcp.rs              # MCP-muistihaut/tallennus/luku/ask + JSON-apurit
    util.rs             # pienet puhtaat apurit (now_ts, extract_* jne.)
```

Huom: rakenne voidaan toteuttaa vaiheittain. Jos koko `app/`-hakemistorakenne tuntuu yhdellä askeleelta liian suurelta, ensimmäinen askel voi olla vain yhden ison funktion siirto omaan tiedostoon ja `app.rs` pitää koordinaattorina.

## Pilkkomisperiaatteet

- Ei käyttäytymismuutoksia: sama GTK4-käyttöliittymä, samat asetukset, samat komennot.
- Siirrä ensin koodi sellaisenaan; älä yhdistä refaktorointiin logiikkamuutoksia.
- Pidä jaetut tyypit (`RunState`, `SharedRunState`, `DEFAULT_PLANNING_PROMPT` jne.) yhdessä paikassa (`app/mod.rs` tai `app.rs`).
- Pidä `Rc<RefCell<...>>`-tilan omistajuus selkeänä; vältä ylimääräisiä tilamuutoksia.
- UI-rakentajafunktiot palauttavat tarvittavat widgetit/handle-tyypit; signaalikytkennät pysyvät lähellä niitä käyttäviä widgettejä.

## Vaiheet

### 1. Valmistele moduulirakenne

- Lisää `app/`-moduuli ja siirrä nykyinen `app.rs` tarvittaessa `app/mod.rs`-muotoon (tai pidä `app.rs` julkisena ja tee `app/`-almoduulit).
- Varmista, että `main.rs` ja olemassa olevat testit kääntyvät ilman muutosta.
- Tarkistus: `cargo check --manifest-path src/forgepath/ui/gtk4/Cargo.toml --features gui`

### 2. Siirrä nopein iso voitto: router-drafts-sivu

- Siirrä `build_router_drafts_page` tiedostoon `app/router_drafts_page.rs`.
- Siirrä sen mukana vain siihen tiukasti kuuluvat apufunktiot/tyypit (jos ne eivät ole yhteisiä).
- Jätä `build_ui`/kutsuja kutsumaan uutta funktiota.
- Tarkistus: `cargo test --manifest-path src/forgepath/ui/gtk4/Cargo.toml --features gui`

### 3. Siirrä projektiasetusten rakentajat

- Siirrä `rebuild_project_settings_page` → `app/project_settings.rs`.
- Siirrä `build_settings_page` → `app/settings_page.rs` (tai samaan tiedostoon, jos ne jakavat paljon apuja; mieluummin erilliset jos selkeää).
- Pidä yhteiset lomakeapufunktiot yhdessä paikassa, ettei synny kopioita.

### 4. Siirrä chat/komentokäsittely

- Siirrä `handle_user_input` → `app/chat.rs`.
- Siirrä siihen liittyvät MCP- ja muistiapu-funktiot (`start_mcp_memory_*`, `load_mcp_settings`, `extract_*`, `unwrap_mcp_json`) → `app/mcp.rs`.
- Pidä komennon jäsennys ja suorituksen käynnistys erillään UI-päivityksistä, kun se on luonnollista.

### 5. Ohennna `build_ui`

- Jätä `build_ui`-funktioon vain:
  - ikkunan/perusrakenteen luonti
  - sivujen/moduulien kokoaminen
  - signaalien ylikytkentä
  - sovelluksen käynnistystila
- Tavoite: `build_ui` luettavaksi koordinaattoriksi (ei tuhat riviä).

### 6. Siivoa jäljelle jäävät apurit

- Siirrä pienet puhtaat apurit `app/util.rs`-tiedostoon.
- Poista turhat duplikaatit vain jos ne ovat ilmeisiä ja turvallisia.
- Varmista, että moduulirajat vastaavat vastuuta (UI, palvelukutsu, tila).

## Riskit ja huomioita

- **Suuret closuret:** GTK-signaalit kaappaavat arvoja; siirrossa on helppo rikkoa omistajuus/clone-järjestys. Siirrä ensin muuttamatta logiikkaa.
- **Näkyvyydet:** osa funktioista voi tarvita `pub(super)`/`pub(crate)` näkyvyyden.
- **Testit:** nykyinen `retry_history_test` käyttää `use super::*;` ja on sidottu `app`-moduulin rakenteeseen; moduulisiirron jälkeen testin polku/`super` on tarkistettava.
- **Käännösaika/feature-gate:** GUI-koodi on `#[cfg(feature = "gui")]`-rajattu; tarkista aina myös `--features gui`.
- **Ei rinnakkaista toiminnallista muutosta:** bugikorjaukset ja rakenteen siirto eri committeihin.

## Hyväksymiskriteerit

- `app.rs` on selvästi pienempi (ensisijainen tavoite: alle ~1500 riviä; ihanne alle ~800 riviä).
- Router-drafts/projektiasetukset/chat-käsittely ovat omissa moduuleissaan.
- Käyttäytyminen säilyy (ei UI-regressioita peruspoluissa).
- `cargo test --manifest-path src/forgepath/ui/gtk4/Cargo.toml` läpäisee.
- `cargo test --manifest-path src/forgepath/ui/gtk4/Cargo.toml --features gui` läpäisee.
- Muutos tehdään pienissä vaiheissa, yksi iso lohko per commit.
