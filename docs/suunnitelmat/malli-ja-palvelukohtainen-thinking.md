# Malli- ja palvelukohtainen thinking-taso

Tämä suunnitelma määrittelee, miten Forgepath valitsee pilvimallin päättelytason (thinking / reasoning), vaihtaa sitä ajon aikana ja kirjaa päätöksen Ajohistoriaan. Ensimmäinen toteutus käyttää projektin asetuksia, mallirajoja ja nykyisiä reititys- ja budjettirajoja. Automaattinen säätö otetaan käyttöön erikseen.

## Oletus, automaattinen ja manuaalinen

| Tila | Mitä Forgepath tekee |
| --- | --- |
| **Oletus** | Käyttää palvelun oletusta jättämällä uuden thinking-parametrin pois. Nykyiset nimenomaiset `extra_body`-asetukset säilyvät yhteensopivina. |
| **Automaattinen** | Valitsee tuetuista tasoista roolin lähtötason. Vaihtaa sitä kesken tehtävän vain määritellyn ehdon perusteella. |
| **Manuaalinen** | Lähettää valitun tason jokaisella kyseisen palvelu–malli-parin yrityksellä. Taso pysyy samana tehtävän uusintayrityksissä. |
| **Peri** | Käyttää alla olevan asetusjärjestyksen seuraavaa arvoa. |

`Pois` on manuaalinen arvo silloin, kun palvelu tukee päättelyn kytkemistä pois. Valikko näyttää vain kyseiselle palvelu–malli-parille vahvistetut arvot. Tuntemattomalla tuella uusi asetus tarjoaa Oletuksen ja Peri-valinnan.

### Asetusjärjestys

Reititin ratkaisee asetuksen jokaiselle malliyritykselle, myös varamalleille, vahvimmasta heikoimpaan.

1. **Tämän ajon manuaalinen ohitus** kyseiselle palvelu–malli-parille. Voimassa ajon loppuun.
2. **Projektin palvelu–malli–rooli-asetus**.
3. **Projektin palvelu–malli-asetus**.
4. **Palvelun oletus**.

Esimerkiksi saman mallin Planner voi käyttää Automaattista ja Coder manuaalista `low`-tasoa. Kun Coder vaihtaa varamalliin, varamalli ratkaisee asetuksen omalla avaimellaan. Jos palveluun on määritetty useita yhteysprofiileja, avaimena käytetään reitittimen yhteysprofiilin tunnistetta. Oletus ja Peri ovat eri valintoja. Oletus katkaisee periytymisen, Peri jatkaa seuraavaan asetukseen.

### Vaihtaminen GTK4:ssä

- **Projektin asetukset → Mallit ja palvelut → Mallirajat**. Palvelun mallille lisätään thinking-tila ja tarvittaessa tason valinta. Mallin alla voi asettaa roolikohtaisen ohituksen. Tallenna kirjoittaa aktiivisen projektin runtime-TOML-asetukseen, jota ajo käyttää.
- **Suunnitelma-ajon käynnistys**. Valinnainen tämän ajon ohitus valitaan palvelun ja mallin mukaan. Yhdessä käynnissä olevassa ajossa asetukset säilyvät samoina. Asetuksen voi vaihtaa seuraavaan ajoon tai pysäyttää suunnitelman tehtävän rajalla komennolla `/pause` ja antaa uuden ohituksen seuraavalle `/run`-ajolle.
- **Ajohistoria**. Näytä palvelu, malli, rooli, valittu tila, pyydetty taso, lähde ja vaihdon syy. Toteutunut taso ja thinking-tokenit näytetään silloin, kun palvelu ilmoittaa ne. Puuttuva luku esitetään tuntemattomana.

## Automaattinen vaihtaminen

Määritä jokaiselle automatiikkaa käyttävälle roolille lähtötaso, sallittu tasoväli ja enimmäisnostot tehtävää kohti. Ensimmäisen version ehdotus on korkeintaan yksi nosto. Kun haluttu lähtötaso ei ole tuettu, valitse sallituista tasoista lähin alempi. Jos sellaista ei ole, käytä palvelun oletusta ja kirjaa syy. Rajatun thinking-profiilin voi ottaa käyttöön vasta, kun palvelun oletuskin mahtuu profiilin ehtoihin tai voidaan valita tuettu taso niiden sisältä.

| Tilanne | Päätös |
| --- | --- |
| Tehtävä alkaa | Planner ja Reviewer voivat lähteä tasolta `medium`, Coder ja Tester tasolta `low`. Lähtötasot ovat projektin muokattavia oletuksia. |
| Sama sisältövirhe toistuu | Kun sama testivirhe tai ratkaisun toiminnallinen validointivirhe toistuu palautteen jälkeen, nosta yksi tuettu taso seuraavaan normaalisti sallittuun yritykseen. |
| Muotovirhe tai puuttuva konteksti | Käytä nykyistä muodonkorjausta tai täydennä kontekstia. Thinking-taso säilyy. |
| 429, 5xx, aikakatkaisu tai tarjoajan kiintiö | Nykyinen virhepolitiikka hoitaa odotuksen ja varamallin. Varamalli aloittaa omalta automaattiselta lähtötasoltaan tai käyttää omaa manuaalista asetustaan. |
| Suunniteltu taso ylittää budjetin | Automaattinen tila saa laskea seuraavaan sallittuun tasoon vain, jos rajaan mahtuminen voidaan varmistaa palvelun ilmoittamien rajojen perusteella. Muussa tapauksessa käytetään normaalia budjettiohitusta ja varareititystä. |
| Tehtävä päättyy | Tasomuutos päättyy tehtävän mukana. Seuraava tehtävä aloittaa omasta lähtötasostaan. |

Automaattinen vaihto käyttää olemassa olevia korjausyrityksiä. Se ei lisää uusia yrityksiä, ohita cooldownia eikä avaa maksullista reittiä. Historian onnistumisprosenttia voidaan myöhemmin käyttää asetussuosituksiin, kun samalta mallilta ja tehtävätyypiltä on riittävästi vertailukelpoisia tuloksia.

## Palvelutuki, budjetti ja mittaus

- Pidä yhteisessä reitityskerroksessa mallikohtainen kuvaus tuetuista tasoista, palvelun pyyntöparametreista, lähteestä ja tarkistuspäivästä. Käytä tarjolla olevia `extra_body`- ja adapterikytkentöjä. Validoi yhteentörmäys, jos uusi Automaattinen tai Manuaalinen tila ja vanha `extra_body` määrittävät saman parametrin.
- Vanha konfiguraatio lähettää samat pyynnöt ilman uusia asetuksia. Epäkelpo manuaalinen taso näkyy konfiguraatiovirheenä ennen lähetystä. Kun palvelu hylkää vahvistetun parametrin, kirjaa syy ja käytä normaalia varareititystä. Automaattisessa tilassa voidaan palata palvelun oletukseen kerran, jos hylkäys kohdistuu varmasti thinking-parametriin, normaali yritysbudjetti sallii uuden kutsun ja budjettiehdot pätevät.
- Selvitä adapterikohtaisesti, sisältääkö raportoitu vastaustokenimäärä thinking-tokenit ja kattaako palvelun vastausraja molemmat. Lisää thinking-erittely budjettiraporttiin silloin, kun se on saatavilla. Jos thinking sisältyy vastaustokeneihin, se veloitetaan osana niitä kerran. Rahakatto ja tokenvaraus käyttävät palvelulle vahvistettua ylärajaa. Tuntematonta thinking-määrää ei kirjata nollaksi.
- Vertaa samalla palvelulla ja mallilla samoja tehtäviä Oletus-, Manuaalinen- ja Automaattinen-tiloissa. Mittaa ensimmäisen yrityksen testien läpäisy, koko tehtävän onnistuminen, korjauskierrokset, aika ja kulutus. Raportoi tehtävätyypeittäin, ennen kuin roolien lähtötasoja muutetaan.

## Toteutusjärjestys

1. **THINK-1 – Mallituki ja asetusten ratkaisu.** Lisää Oletus ja Manuaalinen, periytyminen ja palvelukohtainen pyyntömuunnos. Verkoton testi tarkistaa vanhan konfiguraation, saman mallin eri palvelut, rooliohituksen, varamallin ja väärän tason.
2. **THINK-2 – GTK4 ja Ajohistoria.** Lisää mallirajojen valinnat ja ajon ohitus. Testaa tallennus aktiiviseen TOML-tiedostoon, uudelleenavaus, lähteen näkyminen ja thinking-tokenien puuttuva tai raportoitu erittely.
3. **THINK-3 – Rajattu automatiikka ja arviointi.** Lisää roolikohtainen lähtötaso, sisältövirheeseen reagoiva nousu ja budjettitarkistus. Verkottomat testit kattavat vaihdon, yritysrajan, sisältö- ja palveluvirheen eron, varamallin ja nollauksen seuraavalle tehtävälle. Vertailuajo arvioi laatua ja kulutusta ennen laajempaa käyttöönottoa.
