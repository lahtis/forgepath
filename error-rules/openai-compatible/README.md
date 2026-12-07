# OpenAI-yhteensopivien palvelujen virhesääntöpohja

Forgepathin yhteinen luonnos virheiden tunnistukseen ja niiden pohjalta tehtäviin reitityspäätöksiin. `schema_version = 1` määrittelee tiedostomuodon ja `kind = "openai_compatible"` kertoo, minkä rajapintaperheen pohjasta on kyse. Pohja sisältää myös yhteensopivien palvelujen omia vastauskoodeja.

## Tiedostot

- `errors.default.toml` — säännöt (when -> code) + policyt (cooldown/retry/hint)
- `errors.default.graph.toml` — GTK4-graafieditorin vienti samassa TOML-muodossa
- `errors.cases.toml` — tapaukset (status/body_code/text -> expect_code/expect_cooldown)
- `check_errors.py` — lint + case-runner (stdlib-only)

## Ajo

```bash
python3 -I error-rules/openai-compatible/check_errors.py \
  error-rules/openai-compatible/errors.default.toml \
  error-rules/openai-compatible/errors.cases.toml
```

## Palvelukohtaiset säännöt

OpenAI-yhteensopivan palvelun poikkeamat voi mallintaa tarkastetun palveluprofiilin `[errors]`-osiossa. Profiilissa kuvataan esimerkiksi palvelun oma virhekoodin kenttä tai tapa erottaa päiväkiintiö muista HTTP 429 -vastauksista. Kun tuki kytketään ytimeen, tarkka palvelukohtainen sääntö tarkistetaan ennen yleistä varasääntöä. Lisää jokaiselle poikkeamalle testitapaus, joka osoittaa odotetun luokituksen.

Omalle virherakenteelle voi tehdä rinnakkaisen sääntöpohjan `error-rules/`-hakemistoon. Se voi käyttää samoja Forgepathin virheluokkia, jolloin kuittaus, jäähy ja mallin vaihto toimivat yhteisten käytäntöjen mukaan.

## Seuraava askel

- Siirrä ydinlogiikka `src/forgepath/core/error_rules.py`:iin.
- Lisää CLI: `forgepath errors check ...`
- Yhtenäistä GTK4-simulaation ja tarkistimen sääntötulkinta. Kytke sen jälkeen normalisointi ja reititys yhteiseen sääntödataan.
