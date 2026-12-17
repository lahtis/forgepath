# Provider-paketit (FPP)

ForgePath Provider Package (`.fpp`) on paikallinen pakettimuoto tarjoajan virhepohjille, parseriprofiileille, ohituksille ja testitapauksille. Paketti on ZIP-arkisto, jonka sisältö on deklaratiivista dataa (TOML/JSON/Markdown).

Tämä toteutus kattaa paikallisen FPP-3-työnkulun: pakkaus, tarkastus, validointi, testaus, asennus, vienti, poisto ja rollback.

## Paketoinnin sisältö

Pienin paketti sisältää pääkonfiguraation (provider-TOML, jossa on `[package]`) ja tarkistussummat.

Tyypillisiä tiedostoja:

- `<provider>.toml` – pääkonfiguraatio ja `[package]`-metatiedot
- `parser.toml` – valinnainen parseriprofiili
- `error-rules.toml` – valinnainen virhesäännöt/ohitukset
- `error-rules.toml.layout.json` – valinnainen editorin asettelu
- `test-cases.toml` – valinnaiset deklaratiiviset testitapaukset
- `models.toml` – valinnainen mallilista
- `checksums.json` – SHA-256-tarkistussummat
- `README.md`, `LICENSE` – valinnaiset

Paketti validoidaan turvallisesti: sallittuja ovat vain odotetut tiedostotyypit, turvalliset tiedostonimet (ei polkujen ylitystä), rajattu tiedostomäärä ja koko.

## Komennot

```bash
forgepath providers pack    <source-dir> --output FILE [--json]
forgepath providers inspect <package.fpp> [--json]
forgepath providers validate <package.fpp> [--json]
forgepath providers test    <package.fpp> [--json]
forgepath providers package-view <package.fpp> [--json]
forgepath providers install <package.fpp> [--config-dir DIR] --yes [--json]
forgepath providers list    [--config-dir DIR] [--json]
forgepath providers export  <provider-id> --output FILE [--config-dir DIR] [--json]
forgepath providers remove  <provider-id> [--config-dir DIR] [--json]
forgepath providers rollback <provider-id> [--config-dir DIR] [--json]
forgepath providers templates [--json]
```

### Työnkulku

1. **Pakkaa** lähdehakemisto: `forgepath providers pack ./cohere --output cohere-1.0.0.fpp`
2. **Tarkista** sisältö: `forgepath providers inspect cohere-1.0.0.fpp`
3. **Validoi** rakenne ja tarkistussummat: `forgepath providers validate cohere-1.0.0.fpp`
4. **Testaa** deklaratiiviset tapaukset: `forgepath providers test cohere-1.0.0.fpp`
5. **Asenna** vasta vahvistuksen jälkeen: `forgepath providers install cohere-1.0.0.fpp --yes`

`install` näyttää kohde-/viitemuutokset (esim. `provider.base_url`, `api_key_env`, `template_selection.*`) ja vaatii `--yes`-vahvistuksen. Asennus on atominen ja epäonnistuessa nykyinen asennus säilyy.

## Valinnainen sisältötarkistus

Asenna Forgepath `prompt-guard`-lisäriippuvuuksilla (lähdehakemistossa `pip install -e '.[prompt-guard]'`). Anna komennolle paikallinen Transformers-luokittimen hakemisto, jossa on nopea tokenisaattori, mallin konfiguraatio ja safetensors-painot. Komento käyttää mallia paikallisesti.

```bash
forgepath providers inspect cohere-1.0.0.fpp --prompt-guard-model /polku/malliin
```

Varoituskynnys on oletuksena 0,5 ja sitä voi säätää valinnalla `--prompt-guard-threshold`. Mallin haitallisiksi tulkittavia luokkia ovat `MALICIOUS`, `INJECTION` ja `JAILBREAK`. Geneerisillä kahden luokan tunnisteilla komento olettaa `LABEL_1`:n tarkoittavan haitallista sisältöä. Tarkista luokkajärjestys ennen tällaisen mallin käyttöä.

Raportti kattaa README:n ja TOML:n merkkijonoarvot. Varoitus ilmoittaa tiedoston sekä rivivälin tai TOML-kentän. Testitapaukset näkyvät testiaineistona. JSON-tilassa tulos on `content_check`-kentässä, jonka tila on `completed`, `partial` tai `unavailable`. Varoitukset ja luokittimen saatavuus eivät muuta onnistuneen pakettitarkastuksen paluukoodia. Ota havainnot huomioon ennen normaalia validointia, testausta ja asennusta.

Paikallinen tarkistus on varmennettu Llama Prompt Guard 2 22M -mallilla. Oletuskynnyksellä puhdas testipaketti valmistui ilman varoituksia, ja pitkässä README:ssä lopun testiosuma näkyi yhtenä varoituksena. [Varmennustulokset](../suunnitelmat/kehoteinjektioiden-tarkistus.md#varmennus-llama-prompt-guard-2-22m--mallilla).

## Asennuspolut

Oletuksena paketit tallennetaan ForgePathin konfiguraatiohakemiston alle:

```text
~/.config/forgepath/
├── providers/<provider-id>/          # asennettu paketin sisältö
├── provider-packages/
│   ├── installed/                    # asennetut .fpp-kopiot
│   ├── staging/                      # väliaikainen purku
│   └── backups/<provider-id>/        # varmuuskopiot ja rollback-meta
└── provider-overrides/               # paikalliset ohitukset (erillään paketista)
```

`--config-dir` ohjaa juurihakemistoa (testejä/erillisiä asennuksia varten).

## Vienti ja palautus

- `export` pakkaa asennetun providerin uudelleen `.fpp`-tiedostoksi.
- `remove` poistaa asennetun paketin mutta säilyttää varmuuskopion.
- `rollback` palauttaa viimeisimmän saatavilla olevan varmuuskopion.

## Rajaukset

- Paikallinen hallinta: ei verkkorekisteriä, ei julkaisijan allekirjoitustarkistusta.
- `test-cases.toml` käyttää deklaratiivista syöte/odote-muotoa ja evaluoi virhesäännöt paikallisesti.
- Yhteisöpaketteja tulee käsitellä epäluotettavana datana; tarkista sisältö ennen `--yes`-asennusta.

Katso myös: [suunnitelma ja formaatti](../suunnitelmat/provider-package-and-blueprint-editor.md).
