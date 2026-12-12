# Projektin pilvipalveluiden käyttötavat

Projektin pilvipalvelut -ikkuna tallentaa palvelukohtaisen käyttötavan projektin GTK4-asetuksiin. Tämä suunnitelma kuvaa, miten valinnat kytketään myöhemmin käyttöön.

| Valinta | Suunniteltu toiminta |
|---|---|
| **Normaalisti** | Palvelu ja sen mallit ovat valittavissa aktiivisen projektin suorassa käytössä. Kun palveluja on useita, käyttäjä valitsee käytettävän palvelun ja mallin. |
| **Solmuna** | Palvelu näkyy projektin reitityskaavion solmuvalitsimessa. Käyttäjä lisää solmun ja määrittää sen paikan reitissä. |
| **Ei käytössä** | Palvelu poistuu projektin valitsimista. Jos kaavio viittaa palveluun, editori näyttää viittauksen ja pyytää korjaamaan sen ennen ajoa. |

Katalogi tarjoaa palveluntarjoajan määrityksen. Projekti tallentaa käyttötavan ja palvelukohtaiset osoiteparametrit. Ajossa osoitemalli täytetään aktiivisen projektin arvoilla ja avain haetaan palvelun määrittämästä lähteestä. Puuttuva määritys, osoiteparametri tai avain ilmoitetaan, kun käyttäjä yrittää käyttää palvelua.

Toteutuksessa tarkistetaan, että projektin vaihtaminen päivittää molemmat valitsimet, solmuksi merkitty palvelu tulee käytettäväksi vasta, kun käyttäjä lisää sen kaavioon, ja tallennettu käyttötapa palautuu ikkunaa avattaessa.
