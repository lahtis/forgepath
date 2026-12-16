# OpenAI-yhteensopivien palvelujen virhesääntöpohja

Forgepathin yhteinen luonnos virheiden tunnistukseen ja niiden pohjalta tehtäviin reitityspäätöksiin. `schema_version = 1` määrittelee tiedostomuodon ja `kind = "openai_compatible"` kertoo, minkä rajapintaperheen pohjasta on kyse. Pohja sisältää myös yhteensopivien palvelujen omia vastauskoodeja.

## Tiedostot

- [`openai-compatible.toml`](../../src/forgepath/data/error-rules/openai-compatible.toml) — oletussäännöt ja politiikat. Python-paketti jakaa tämän tiedoston resurssina, ja GTK4 sisällyttää saman tiedoston binääriin.
- [`cloudflare-error-rules.toml`](../../src/forgepath/data/error-rules/cloudflare-error-rules.toml) sisältää Cloudflare Workers AI:n oman pohjan (`builtin:cloudflare`).
- `errors.default.graph.toml` — GTK4-graafieditorin vienti samassa TOML-muodossa
- `errors.cases.toml` — tapaukset (status/body_code/text -> expect_code/expect_cooldown)
- `check_errors.py` — lint + case-runner (stdlib-only)

## Tarjoajakohtaiset luonnokset

Toimitetut tarjoajakohtaiset TOML-pohjat ja parserilaajennuksen ehdotus ovat [paketin virhepohjakansiossa](../../src/forgepath/data/error-rules/). Cloudflare on sisäänrakennettu pohja. Muut luonnokset voi ottaa käyttöön valitsemalla TOML-tiedoston erikseen. Pohjille on tehty ajonaikainen skeematarkistus ja sääntöjärjestyksen simulointi. Tarjoajien vastemuotojen live-varmennus on erillinen työ.

Virhepohjien päällekkäiset ehdot on poistettu ja tarkemmat ehdot arvioidaan ennen tarjoajakohtaisia varasääntöjä. Kaikki pakatut pohjat tarkistetaan ajonaikaisella parserilla, sääntötarkistimella ja verkottomilla reititintesteillä. `vercel.toml` ja `vercel-error-rules.toml` ovat saman pohjan yhteensopivat tiedostonimet. Tarjoajakohtaisten HTTP-vastausten live-varmennus on backlogissa tehtävänä ERR-DRAFT-5.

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

Ajonaikainen kytkentä tehdään tarjoajalle erikseen `[providers.<tunnus>].error_policy`-asetuksella. Asetus viittaa `[router_templates.<pohja>]`-tauluun, jonka `endpoints`-listalla tarjoajan tunnuksen pitää olla. Pohjan `provider`-arvoa käytetään säännön palvelurajauksessa. Valitse `error_template`-arvoksi sisäänrakennettu tunnus `builtin:openai-compatible` tai TOML-tiedoston polku. Suhteellinen polku tulkitaan asetustiedoston hakemistosta. Jos pohjalle on tallennettu `error_template_sha256`, Forgepath tarkistaa sisällön asetuksia ladattaessa.

Sääntö arvioidaan rooliketjun tarjoajan HTTP-virheelle tai adapterin tunnistamalle JSON-virhevastaukselle. Ensimmäinen osuma määrää normalisoidun virhekoodin. `cooldown` voi olla `none`, `transient`, `max`, `service_wait` tai `quarantine`. Jos kenttä puuttuu, jäähy lasketaan nykyisestä virheluokasta. Reititin huomioi lisäksi mahdolliset erilliset kiintiöikkunat. Asetus valitaan tarjoaja-aliakselle, joten yhdelle roolille rajatussa kokeilussa käytetään omaa aliasta. [Asetusesimerkki](../../docs/fi/konfiguraatioesimerkit.md#virhepohjan-pilotti-yhdelle-tarjoajalle)

Omalle virherakenteelle voi tehdä jaettavan sääntöpohjan. Sen `[parse]`-taulussa voi kuvata palvelun oman virhekoodikentän sekä rungon statuskentät, kun palvelu ilmoittaa virheestä 2xx-vastauksessa. Lisää jokaiselle poikkeamalle testitapaus, joka osoittaa odotetun luokituksen.

## Päätökset

- **413 / 414 -luokittelu (lukittu):** `413` -> `REQUEST_TOO_LONG` (payload/konteksti liian suuri; vastaa `context_length_exceeded`-tapausta). `414` -> `TEXT_TOO_LONG` (URI liian pitkä, harvinainen). Molemmat ovat pyyntövirheitä ilman jäähyä. Parserin vanha `DEFAULT_HTTP_CODES`-oletus kuvaa 413/414 toisin historiallisista syistä; opt-in-datapohja on kanoninen luokittelu sitä käyttäville tarjoajille. Muutos on päätös, ei bugi, ja se on lukittu `errors.cases.toml`-fixtureissä sekä testissä `tests/test_error_rule_spec.py::test_openai_compatible_classification_lock`.

## Seuraava askel

- Lisää CLI: `forgepath errors check ...`.
- Varmenna tarjoajakohtainen kytkentä live-ajossa ja laajenna erikseen solmupoolin politiikkaan.
