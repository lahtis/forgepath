# Painotettu kiintiöreititys

1. Varaa saman lukon alla mallin pyyntöpaikka ja jaetun budjetin arvio. Käsittele RPM/RPD ja TPM/TPD omina ikkunoinaan.
2. Täsmäytä toteutunut käyttö. Vapauta varmasti lähettämättä jääneen pyynnön varaukset. Säilytä epäselvä arvio ikkunan loppuun tai kun samaan kiintiöön kuuluva palvelintieto todistetusti kattaa pyynnön.
3. Käytä heti vapaata ehdokasta roolijärjestyksessä. Käytä nykyisen reitittimen odotusbudjettia, jos yksikään ehdokas ei ole vapaa.
4. Näytä kiintiön ohitussyy ja epäselvä kulutus Ajohistoriassa. Varamallin kutsu näkyy vasta sen käynnistyessä.

Offline-hyväksyntä: 100 000 päiväbudjetista A varaa 20 000, aikakatkaistaan, ja B käyttää 10 000. B:n liian aikaisen 90 000 saldon jälkeen vapaa budjetti on 70 000. Testaa sekä kattavan saldon täsmäytys että ikkunan päättyminen.

## Käyttöönotto

Lisää halutulle Python-tarjoajalle kiintiöasetukset. Jaa budjetti samalla poolin nimellä ja samoilla tilitunnuksilla. Käytä pooliin kuuluville tarjoajille samoja tokenirajoja.

```toml
[providers.example.quota]
rpm = 10
tpd = 100000
budget_pool = "example-account"
output_token_estimate = 2000
retry_scope = "model"

[providers.example.quota.multipliers]
"model-a" = 2.0
"model-b" = 5.0
```

Aseta `agent.rate_limits.enabled` ja `max_wait_seconds` käyttääksesi nykyistä odotuslogiikkaa. `retry_scope = "pool"` kohdistaa 429-jäähyn jaettuun budjettiin, kun tarjoajan kiintiö toimii tilitasolla. TPM ja pyyntöikkunat ovat liukuvia, TPD vaihtuu UTC-vuorokauden rajalla. Aseta rinnakkaisille ajoille sama `[agent]`-kohdan `state_db = "auto"` tai sama absoluuttinen SQLite-polku. SQLite varaa pyyntöpaikat ja tokenit yhdessä kirjoitustransaktiossa. Epäselvä kulutus säilyy tietokannassa alkuperäiseen vanhenemisaikaansa asti. Ilman tilatietokantaa varaukset ovat reititininstanssikohtaisia.

Palvelukohtainen mekanismi, joka todistaa yksittäisen epäselvän pyynnön sisältyvän saldoon, on jatkotyötä. Ilman tällaista näyttöä reititin pitää arvion kiintiöikkunan loppuun. Jaetun kiintiön 429-jäähyaika tallentuu samaan SQLite-tietokantaan. Kaikki samaa poolia ja tunnusta käyttävät ajot odottavat tallennettuun päättymisaikaan asti. Lyhyempi uusi jäähy ei lyhennä voimassa olevaa jäähyä. Ilman tilatietokantaa jäähy on reititininstanssikohtainen.
