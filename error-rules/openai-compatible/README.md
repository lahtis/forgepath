# OpenAI-yhteensopivien palvelujen virhesääntöpohja

Forgepathin yhteinen luonnos virheiden tunnistukseen ja niiden pohjalta tehtäviin reitityspäätöksiin. `schema_version = 1` määrittelee tiedostomuodon ja `kind = "openai_compatible"` kertoo, minkä rajapintaperheen pohjasta on kyse. Pohja sisältää myös yhteensopivien palvelujen omia vastauskoodeja.

## Tiedostot

- [`openai-compatible.toml`](../../src/forgepath/data/error-rules/openai-compatible.toml) — oletussäännöt ja politiikat. Python-paketti jakaa tämän tiedoston resurssina, ja GTK4 sisällyttää saman tiedoston binääriin.
- `errors.default.graph.toml` — GTK4-graafieditorin vienti samassa TOML-muodossa
- `errors.cases.toml` — tapaukset (status/body_code/text -> expect_code/expect_cooldown)
- `check_errors.py` — lint + case-runner (stdlib-only)

## Ajo

```bash
python3 -I error-rules/openai-compatible/check_errors.py \
  src/forgepath/data/error-rules/openai-compatible.toml \
  error-rules/openai-compatible/errors.cases.toml
```

Tarkistin ja GTK4:n Blueprint käyttävät Forgepathin samaa sääntötulkintaa. Blueprint lähettää muokatun sääntöpohjan ja simuloidun virheen JSONina komennolle `forgepath errors simulate`. Vastauksessa ovat osuneen säännön tunnus, virhekoodi ja jäähypolitiikka. Varasäännön virhekoodi tulee `[fallback]`-taulusta.

Säännön `provider` rajaa osumat palvelutunnukseen. `when` voi sisältää tilakoodin `status`, tilakoodilistan `status_in`, virhekoodilistan `body_code_in` ja tekstiehdon `text_contains`. `body_code_in` vertaa koodia täsmälleen. Vanhan graafiviennin `body_code`-ehto tulkitaan edelleen kirjainkoosta riippumatta.

GTK4 avaa sisäänrakennetun pohjan myös repohakemiston ulkopuolelta. **Import error TOML** kopioi jaetun pohjan käyttäjän Forgepath-asetusten `error-rules/`-kansioon. **Export error TOML** tallentaa Blueprintissä muokatun pohjan jaettavaksi. Käyttäjän pohjalle voi antaa oman `kind`-tunnisteen, kun sen säännöt noudattavat versiota 1.

## Palvelukohtaiset säännöt

OpenAI-yhteensopivan palvelun poikkeamat voi mallintaa tarkastetun palveluprofiilin `[errors]`-osiossa. Profiilissa kuvataan esimerkiksi palvelun oma virhekoodin kenttä tai tapa erottaa päiväkiintiö muista HTTP 429 -vastauksista. Kun tuki kytketään ytimeen, tarkka palvelukohtainen sääntö tarkistetaan ennen yleistä varasääntöä. Lisää jokaiselle poikkeamalle testitapaus, joka osoittaa odotetun luokituksen.

Omalle virherakenteelle voi tehdä rinnakkaisen sääntöpohjan `error-rules/`-hakemistoon. Se voi käyttää samoja Forgepathin virheluokkia, jolloin kuittaus, jäähy ja mallin vaihto toimivat yhteisten käytäntöjen mukaan.

## Seuraava askel

- Lisää CLI: `forgepath errors check ...`.
- Kytke normalisointi ja reititys yhteiseen sääntödataan erikseen valituille palveluprofiileille.
