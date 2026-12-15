# Confirm-diffin katselu

Tila: suunnitelma. Toteutus: ei aloitettu. Backlog: [CLI-2](../../BACKLOG.md#aloitettavissa-nykyisillä-edellytyksillä).

## Nykytila

`--confirm` näyttää ehdotetun diff-esikatselun terminaaliin ennen hyväksyntäkysymystä (`src/forgepath/core/engine.py`, `_confirm_apply`).

- Esikatselu tulostetaan stderr:iin (`=== Proposed diff ===`).
- Näkyviin tulee enintään 50 ensimmäistä riviä; jos rivejä on enemmän, loppuun lisätään `... (N more lines)`.
- Hyväksyntä on `y/N`-kehote (`Apply this diff? [y/N]:`).
- Hylkäyksen jälkeen kysytään valinnainen syy (`Reason (optional, press Enter to skip):`), joka tallennetaan redaktoituna audit-lokiin (`details.user_reason`).
- `--json` ei ole yhteensopiva `--confirm`-lipun kanssa. `--dry-run` ohittaa vahvistuksen.
- Jos diff koskee arkaluontoisia polkuja, soveltaminen vaatii `--confirm`-vahvistuksen.

Koko diffin voi tarkistaa nykyisellään näin:

```bash
forgepath "tehtävä" --repo . --dry-run --save-diff /tmp/forgepath.patch
$EDITOR /tmp/forgepath.patch
```

## Tavoite

Käyttäjä voi tarkistaa koko diff ennen hyväksyntää ilman erillistä dry-run + save-diff -kierrosta.

## Toteutussuunnitelma

### 1. Pager/editori-katselu (pieni, paikallinen)

- Lisää `_confirm_apply`-polkuun valinnainen toiminto “näytä koko diff”:
  - esimerkiksi hyväksymiskehotteen rinnalle vastaus `v`/`view` (näytä koko diff pagerissa) tai erillinen kehotus.
  - vaihtoehto: `--confirm-view pager|editor|inline` / `FORGEPATH_DIFF_VIEWER`.
- Oletus säilyy nykyisenä (`inline`, max 50 riviä) yhteensopivuuden vuoksi.
- Pager/editori:
  - `$PAGER` (oletus `less -R` jos saatavilla) tai `$EDITOR`
  - fallback: tulosta koko diff terminaaliin pyynnöstä
- Älä avaa ulkoista ohjelmaa kun stdin/stdout/stderr ei ole TTY tai kun `--json` on käytössä.

### 2. Turva ja rajat

- Käytä samaa redaktiota kuin nykyisin (`scrub_secret_text`) ennen tulostusta.
- Älä kirjoita diffiä väliaikaistiedostoon oletuksena; jos editori vaatii tiedoston, käytä turvallista temp-tiedostoa ja siivoa se.
- Älä käynnistä komentoa shell-merkkijonona; käytä argumenttilistaa.
- Säilytä nykyinen turvallinen oletus: jos kehotetta ei voi näyttää, hylkää.

### 3. CLI/konfiguraatio

- Mahdollinen lippu: `--diff-view auto|inline|pager|editor` (nimi tarkentuu toteutuksessa).
- Mahdollinen config: `agent.confirm_diff_view`.
- Yhteensopivuus: ilman lippua käyttäytyminen ennallaan.

### 4. Testit

- Yksikkötesti: `v/view` näyttää koko diffin (mockattu pager/editori-komento, ei oikeaa ulkoista ohjelmaa).
- Yksikkötesti: ei-TTY/JSON ei käynnistä pageria.
- Yksikkötesti: tyhjä/puuttuva `$PAGER` fallbackaa turvallisesti.
- Yksikkötesti: olemassa oleva `y/N`- ja tyhjän syyn -käyttäytyminen säilyy.

## Ei tässä vaiheessa

- Ei GUI-diffieditoria.
- Ei automaattista diff-syntaksiväritystä muualle kuin pagerin/editorin oman tuen kautta.
- Ei muutosta audit-skeemaan (syylogi on jo CLI-1:ssä).
