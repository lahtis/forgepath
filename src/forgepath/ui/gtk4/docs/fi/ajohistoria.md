# Ajohistoria

**Ajohistoria** avaa valitun projektin ajot päävalikosta. Laajenna ajo nähdäksesi tehtävän, malliyritykset järjestyksessä (rooli, tarjoaja, malli ja tulos) sekä tehtävän lopputilan. **Avaa diffi** ja **Avaa testitulos** avaavat tallennetut tiedot omiin ikkunoihinsa. Ajon aikana **Päivitä** lukee uudet tapahtumat. Vanhemmista ajoista mallitieto voi puuttua.

Kontekstibudjetin käyttävästä malliyrityksestä näkyvät toteutunut konteksti-ikkuna, vastausvaraus ja syötebudjetti sekä ikkunan ja vastausvarauksen lähteet. Myös syötebudjettiin mahtumaton yritys näkyy, vaikka pyyntöä ei lähetetty. Mallin vaihtuessa jokaisen yrityksen budjetti näkyy omalla rivillään.

Jaetun kiintiön ohitusrivi säilyttää ohitushetken odotusajan. Uusissa ajoissa sen alla näkyy tallennettu päättymisaika paikallisessa aikavyöhykkeessä ja päivittyvä laskuri. Uusien SQLite-tapahtumien laskuri lukee poolin uusimman päättymisajan myös ikkunan ollessa auki. Jos tietokantatieto puuttuu, laskuri käyttää viimeksi saatua päättymisaikaa.

Kun jaettu jäähy päättyy, Ajohistoria näyttää, että mallia voi kokeilla uudelleen. SQLiteen kytketty laskuri seuraa samaa poolia myös jäähyn päätyttyä, joten uusi jäähy näkyy samassa ikkunassa.

Jaettuun jäähyyn pysähtyneen suunnitelma-ajon kohdalla **Kokeile uudelleen** aktivoituu jäähyn päätyttyä. Painike avaa chatin ja jatkaa suunnitelmaa ensimmäisestä avoimesta tehtävästä samalla tavalla kuin `/run plan-2.md`. Uusi jäähy poistaa painikkeen käytöstä.

Plannerin ja Coderin malliketjussa näkyvät ajon käyttämä konteksti-ikkuna ja vastaukselle varatut tokenit. Varamallin rivillä näkyy sen oma budjetti. Arvot tallentuvat malliyrityksen yhteydessä, joten ne säilyvät myös asetuksia muutettaessa. Vanhoissa ajoissa tiedot näkyvät vain, jos ne on tallennettu.

Malliyrityksessä näkyy lähetetyn syötteen arvioitu tokenimäärä. Jos promptia lyhennettiin mallin ikkunaan, rivi kertoo karsittujen rivien määrän erikseen repokartasta, repoaineistosta ja tiedostokontekstista. Arvio koskee malliyrityksen lopullista promptia.

Poolisolmun malliyrityksessä näkyvät solmun tagit ja ajon aikana määritetty RPM-raja. Nopeustagi on `slow` välillä 1–4 RPM ja `fast` vähintään 5 RPM. Jos RPM-rajaa ei ole asetettu, raja ja nopeustagi jäävät pois.

RPM-jäljellä kertoo malliyrityksen kirjaushetkellä vapaina olleet pyynnöt solmun liukuvassa 60 sekunnin ikkunassa. Kun ikkuna on täynnä, näkyy myös seuraavan paikan vapautumisaika paikallisessa ajassa. Ikkuna koskee saman solmun malleja yhteisesti.

Jos ajon RPM-ikkuna on tallennettu yhteiseen SQLite-tilatietokantaan, malliyrityksen alla näkyy myös **RPM-jäljellä nyt**. Lukema päivittyy noin sekunnin välein ja reagoi muiden ajojen varauksiin ja varausten vanhenemiseen. Malliyrityksen oma rivi säilyttää alkuperäisen lukeman ja vapautumisajan.
