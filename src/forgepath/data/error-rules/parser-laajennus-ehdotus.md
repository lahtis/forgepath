# Virhesääntöparserin nykytila ja jatkotyöt

Alkuperäinen ehdotus on päivätty 15.12.2026. Tehtävien tilaa seurataan [backlogissa](../../../../BACKLOG.md#virhepolitiikka-data-first).

## Nykyinen toteutus

`provider_error_policy.py` käy `parse.body_code_fields`-polut läpi annetussa järjestyksessä. Se käyttää ensimmäistä löytyvää kelvollista arvoa. Arvo voi olla epätyhjä merkkijono tai kokonaisluku, joka muunnetaan merkkijonoksi. Jos poluista ei löydy kelvollista arvoa, parseri käyttää normalisoitua `provider_code`-arvoa.

Pistepolku voi sisältää sekä objektin avaimia että taulukon nollasta alkavia indeksejä. Objektissa numeerinen osa käsitellään avaimena. Esimerkiksi `error.code` lukee objektikentän ja `errors.0.code` lukee ensimmäisen taulukkoalkion `code`-kentän.

Sääntöjen käytettävissä olevat ehdot ovat `status`, `status_in`, `body_code_in`, `provider_code_in`, `body_code` ja `text_contains`.

### Cloudflare Workers AI

```json
{"success": false, "errors": [{"code": 3036, "message": "..."}], "result": null}
```

[Cloudflaren oma pohja](cloudflare-error-rules.toml) lukee koodin ensin polusta `errors.0.code`. Tässä esimerkissä säännöt saavat `body_code`-arvoksi merkkijonon `"3036"`. Verkoton reititintesti kattaa kaikki 18 dokumentoitua Workers AI -virhekoodia tämän polun kautta ilman `provider_code`-varalähdettä. Backlogissa taulukkopolku on tehtävä ERR-PATH-1 ja virhekoodien kattavuus ERR-CF-5.

## Lisäominaisuudet

- **ERR-HEADER-1** `parse.body_code_header = "X-Error-Code"` lukee otsakkeen varalähteenä rungon jälkeen. xKiron pohja käyttää asetusta.
- **ERR-CODE-1** `parse.provider_code_fields` lukee erillisen toissijaisen runkokoodin. `provider_code_in` voidaan yhdistää samaan sääntöön `body_code_in`-ehdon kanssa. OpenRouterin pohja tuntee toissijaisen kenttäpolun.
- **ERR-TEXT-1** Trace voi näyttää korkeintaan viisi aiempaa tekstisäännön tunnistetta, kun status ja muut ehdot täsmäävät ja ajo käyttää muuta sääntöä tai jää ilman osumaa. Tieto kirjataan kenttään `error_rule_text_misses`.

## Avoimet jatkotyöt

- **ERR-HEADER-2** Varmenna xKiron otsake oikealla Anthropic-yhteensopivalla `/v1/messages`-reitillä.
- **ERR-CODE-2** Lisää OpenRouterin tuotantopohjaan yhdistelmäehto, kun todelliselle koodiyhdistelmälle on määritelty luokitus.
- **ERR-FIXTURE-1** Varmenna Nousin, OVHcloudin ja Synapin virherungot aidoista redaktoiduista vastauksista. Päivitä kenttäpolut ja säännöt havaintojen perusteella.
