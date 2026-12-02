# ForgePathin GTK4-asetuspaneeli

Tämä on toteutussuunnitelma. Asetuspaneelin ensimmäinen versio kokoaa usein muuttuvat reititysasetukset yhteen ikkunaan. Paneeli toimii erillisenä asiakkaana ja käyttää ForgePathin nykyistä asetusskeemaa. [UI-kerroksen suunnitelma](../suunnitelmat/ui-kerros.md)

## Asetustiedoston valinta

Suunniteltu käynnistyskomento avaa globaalin asetustiedoston suoraan.

```sh
forgepath config ui --config ~/.config/forgepath/config.toml
```

Ilman `--config`-valintaa käytetään ForgePathin nykyistä polunvalintaa. Näytä ikkunan yläreunassa käytössä olevan tiedoston koko polku ja lähde, esimerkiksi projekti tai globaali asetus. **Avaa toinen tiedosto** antaa vaihtaa kohdetta. Jos tiedostossa on tallentamattomia muutoksia, käyttäjä valitsee tallentamisen tai muutosten hylkäämisen ennen vaihtoa. Jos ratkaistu tiedosto on `pyproject.toml`, muokattavat avaimet kuuluvat `[tool.forgepath]`-tauluun. [Nykyinen asetusten polunvalinta](../../src/forgepath/core/config.py)

## Ohjaimet

| Ryhmä | Ohjain ja käyttäytyminen | Asetus |
| --- | --- | --- |
| Tarjoajat | Mallin nimi ja tasovalikko jokaisella tarjoajarivillä. Puuttuva taso näkyy tekstinä **Taso puuttuu, oletus `paid`**. Valikko säilyttää tarjoajakohtaiset tasot, kuten `credited_free` ja `tier_1`. | `providers.<nimi>.tier` |
| Käyttörajat | Kiintiöseurannan kytkin. | `agent.rate_limits.enabled` |
| Käyttörajat | Paikallisten JSON-rajojen kytkin ja käytössä oleva hakemistopolku. | `agent.rate_limits.use_provider_files`, `agent.rate_limits.limits_dir` |
| Käyttörajat | Etäpäivityksen kytkin. Kytkin on käytettävissä, kun rajatiedostot ovat käytössä. | `agent.rate_limits.download_provider_files` |
| Laatupisteytys | Valikko **Pois / Varjotila / Reititys**. | `agent.model_quality.mode` |
| Laatupisteytys | Karsinnan kytkin reititystilassa. Näytä vähimmäisotos kytkimen alla. Siirtyminen pois reititystilasta asettaa karsinnan pois päältä samassa tallennuksessa. | `agent.model_quality.prune`, `agent.model_quality.min_samples` |

## Toteutus

1. **Asetusten luku ja tallennus.** Käytä nykyistä polunvalintaa ja ForgePathin validaattoria. Muuta vain valittuja TOML-avaimia ja säilytä kommentit, järjestys sekä muut asetukset. Validoi koko ehdotettu sisältö ennen atomista kirjoitusta. Jos tiedosto on muuttunut avaamisen jälkeen, pyydä lataamaan se uudelleen. [Nykyinen asetustoteutus](../../src/forgepath/core/config.py)
2. **GTK4-ikkuna.** Toteuta PyGObjectilla yksi asetussivu, jossa on `Gtk.Switch`-kytkimet, `Gtk.DropDown`-valikot ja **Tallenna**-painike. Ota GTK-riippuvuudet käyttöön vain asetuspaneelia käynnistettäessä. Kohdista ensimmäinen toteutus tarjoajatasoihin ja JSON-rajoihin. Lisää laatupisteytyksen ohjaimet samalla tiedostonkäsittelyllä seuraavaksi. [GTK4:n Python-rajapinta](https://api.pygobject.gnome.org/Gtk-4.0/class-Application.html)
3. **Varmennus.** Testaa asetusten muokkaus ilman graafista ympäristöä. Kata ainakin puuttuvan `tier`-avaimen lisääminen, kommenttien säilyminen, virheelliset yhdistelmät ja ulkoisen muokkauksen havaitseminen. Tarkista GTK-ikkunassa näppäimistökäyttö, kytkinten riippuvuudet ja tallennuksen palaute. Varmista, että ForgePathin CLI hyväksyy tallennetun tiedoston.

Laatutuloksille voidaan myöhemmin lisätä lukuvälilehti, joka hakee benchmark- ja live-havainnot nykyisellä `forgepath providers quality --json` -rajapinnalla. [Mallien laatupisteet](../fi/virhekoodit-ja-reititys.md#mallien-laatupisteet)
