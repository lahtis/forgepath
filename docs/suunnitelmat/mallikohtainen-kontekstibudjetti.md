# Plannerin ja Coderin mallikohtainen kontekstibudjetti

Tila: ydin toteutettu (per-malliyrityksen budjetti + offline-hyväksymistesti); kartan muodostusajan rajaus ja symbolitason kohdistus ovat seurantaa.

## Nykytila

Diff-ajossa Plannerin ja Coderin repokartalla on säädettävät merkkirajat. Reititin sovittaa lopullisen promptin kunkin mallin konteksti-ikkunaan, varaa tilaa vastaukselle ja laskee budjetin uudelleen varamallia kokeiltaessa.

Aineiston keruu käyttää yhä kiinteitä rajoja. Oletuspolku lukee enintään 12 tiedostoa, 20 000 merkkiä tiedostoa kohti ja 80 000 merkkiä yhteensä. Repoaineiston oletusraja on 6 000 merkkiä ja kontekstikatkelman 3 000 merkkiä. Lisäksi `build_repo_map` muodostaa täyden karttatekstin ennen sen lyhentämistä.

## Toteutussuunnitelma

1. Määritä jokaisen malliyrityksen syötebudjetti konfiguroidusta konteksti-ikkunasta. Vähennä vastausvaraus ja arvioi pakolliset ohjeet, tehtävä sekä Coderille annettava suunnitelma nykyisellä `token_estimation`-moduulilla. Säilytä lopullisen promptin rajatarkistus ennen kutsua.
2. Jaa jäljellä oleva budjetti roolin tarpeen mukaan. Plannerille anna tehtävään osuvat polut ja symbolit. Coderille anna ensisijaisesti valittujen tiedostojen olennaiset lähdekoodialueet, sitten täydentävä kartta ja repoaineisto. Karsi erilliset symboliyhteenvedot tiedostoista, joiden sisältö on jo mukana kokonaan.
3. Rajaa kertynyt karttateksti jo muodostettaessa. Priorisoi olennaiset osumat myös polkujärjestyksen lopusta. Säilytä riippuvuusgraafi tiedostovalintaa varten ja pidä skannaus- ja tiedostonlukurajat erillisinä resurssirajoina.
4. Muodosta aineisto uudelleen ehdokkaan vaihtuessa. Pienempi varamalli saa tiiviimmän kontekstin, ja suurempi ehdokas voi käyttää lisää oleellista aineistoa. Jos pakollinen sisältö ja vastausvaraus eivät mahdu, ohita ehdokas ennen kutsua ja kirjaa syy.

## Verkoton hyväksymistesti

- Luo suuri paikallinen Git-testirepo, esimerkiksi 600 täytetiedostoa sekä polkujärjestyksen loppuun sijoitettu tehtävään osuva tiedosto. Sijoita olennainen symboli pitkän lähdetiedoston loppupuolelle.
- Käytä sekä Plannerille että Coderille suurta simuloitua konteksti-ikkunaa, esimerkiksi 128 000 tokenia, ja pienempää varamallia, esimerkiksi 8 192 tokenia. Korvaa verkkokutsut testivastauksilla. Aja onnistuva ensisijaisen mallin polku ja pakota toisessa ajossa kummankin roolin ensisijainen malli epäonnistumaan.
- Tarkista kaapatusta promptista, että suuri malli saa enemmän tehtävään liittyvää aineistoa, kun sitä on tarjolla. Pienen mallin promptissa säilyvät tehtävä ja olennaiset polut tai symbolit sekä Coderin suunnitelma ja tarpeellinen lähdekoodikohta.
- Tarkista erikseen kummallekin roolille ja malliyritykselle, että arvioitu syöte ja vastausvaraus mahtuvat kyseisen mallin ikkunaan. Varmista, että pienemmän mallin aineisto muodostettiin sen omalla budjetilla.
- Mittaa kerätyn karttatekstin koko ennen promptin koostamista. Karttateksti pysyy määritetyssä budjetissa, vaikka testirepoon lisätään täytetiedostoja. Varmista samalla, että tiedostovalinta löytää olennaisen tiedoston ja voi käyttää riippuvuusgraafia.
