# Shakkinuoli – paras siirto suoraan kuvaan

Windows-työpöytäohjelma: annat sille kuvan shakkilaudasta (esim. kuvakaappaus
chess.comista tai lichessistä), ja se piirtää kuvaan nuolen parhaasta
siirrosta. Analyysin tekee Stockfish.

- Kuvan voi **raahata ikkunaan**, **avata tiedostosta** tai **liittää
  leikepöydältä (Ctrl+V)**, joten kuvakaappauksen saa sisään suoraan.
- Ohjelma etsii laudan kuvasta, tunnistaa nappulat ja muodostaa asemasta FEN-merkkijonon.
- Ennen analyysiä näet tunnistetun aseman pienellä 2D-laudalla ja voit korjata
  väärin tunnistetut ruudut klikkaamalla.
- Tulos: paras siirto paksulla vihreällä nuolella ja 2 vaihtoehtoa ohuempina,
  läpikuultavina nuolina, kaikki arvioineen (esim. `+1.20` tai `Matti 3 (valkea)`).
- Kuvan voi tallentaa tiedostoksi tai kopioida leikepöydälle.

## iPhone (web-versio)

Kansiossa `web/` on sama ohjelma selainversiona. Se toimii iPhonella ilman asennusta:
avaa Shakkinuolen linkki Claude-sovelluksessa tai Safarissa ja valitse kuvakaappaus
kuvista. Laudan ja nappuloiden tunnistus sekä Stockfish 18 (lite, WebAssembly) ajetaan
kokonaan puhelimessa. Kalibroinnit tallentuvat selaimeen.

---

## Asennus

### 1. Asenna Python (kerran)

1. Lataa **Python 3.11 tai uudempi** osoitteesta <https://www.python.org/downloads/>.
2. Käynnistä asennusohjelma ja **valitse alhaalta kohta "Add python.exe to PATH"**.
3. Paina *Install Now*.

### 2. Hae ohjelma

Lataa tämä `shakkinuoli`-kansio koneellesi, esimerkiksi `C:\Ohjelmat\shakkinuoli`.
(GitHubissa: *Code → Download ZIP*, pura ja ota sieltä `shakkinuoli`-kansio.)

### 3. Käynnistä

Tuplaklikkaa **`kaynnista.bat`**.

- Ensimmäisellä kerralla se luo kansioon virtuaaliympäristön (`.venv`) ja
  asentaa kirjastot (`requirements.txt`). Tämä kestää 1–3 minuuttia ja vaatii
  nettiyhteyden.
- Seuraavilla kerroilla ohjelma aukeaa heti.
- Pikakuvake työpöydälle: hiiren oikea nappi `kaynnista.bat` → *Lähetä* →
  *Työpöytä (luo pikakuvake)*.

<details>
<summary>Asennus käsin komentoriviltä (vaihtoehto)</summary>

```bat
cd C:\Ohjelmat\shakkinuoli
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```
</details>

### 4. Stockfish (ladataan automaattisesti)

Kun painat ensimmäisen kerran **Analysoi**, ohjelma etsii Stockfishia. Jos sitä
ei löydy, ohjelma kysyy saako sen ladata. Vastaa *Kyllä*, niin ohjelma lataa
Stockfishin virallisesta GitHub-julkaisusta. Se kokeilee ensin nopeaa
AVX2-versiota ja vaihtaa yleisversioon, jos prosessori ei tue sitä.

**Jos haluat asentaa käsin:** lataa Stockfish osoitteesta
<https://stockfishchess.org/download/> (Windows), pura zip ja laita
`stockfish-….exe` tähän kansioon:

```
shakkinuoli\stockfish\
```

(Esim. `C:\Ohjelmat\shakkinuoli\stockfish\stockfish-windows-x86-64-avx2.exe`.)
Ohjelma löytää kansiosta minkä tahansa tiedoston, jonka nimi alkaa sanalla
`stockfish` ja päättyy `.exe`. Myös PATH-ympäristömuuttujassa oleva Stockfish käy.

---

## Käyttö askel askeleelta

### Vaihe 0: Kalibrointi (kerran per sivusto/teema)

Mukana on valmis kalibrointi **lichessin oletusnappuloille** (`lichess_oletus`),
joten lichess toimii heti. **chess.comia ja muita nappulasettejä varten
kalibroi kerran:**

1. Avaa chess.comissa uusi analyysilauta tai peli, jossa on **aloitusasema**
   (ei siirtokorostuksia, ei nuolia).
2. Ota kuvakaappaus laudasta: **Win+Shift+S** ja rajaa lauta (vähän ylimääräistä
   ympärille ei haittaa).
3. Paina ohjelmassa **Kalibroi…**, anna nimi (esim. `chesscom`) ja valitse
   **Liitä leikepöydältä**.
4. Ohjelma kertoo, montako mallikuvaa tallennettiin ja tunnistiko se
   aloitusaseman. Lauta saa olla myös käännetty (musta alhaalla): ohjelma
   päättelee kännön itse.

Kalibrointeja voi olla useita. Tunnistus valitsee automaattisesti
parhaiten sopivan. Jos vaihdat sivuston lauta- tai nappulateemaa, kalibroi
uudelleen. Mallikuvat tallentuvat kansioon `templates\<nimi>\`.

### Vaihe 1: Anna kuva

- **Ctrl+V**: liitä kuvakaappaus suoraan (Win+Shift+S → Ctrl+V).
- **Raahaa** kuvatiedosto ikkunaan.
- **Avaa kuva…**: valitse tiedosto (PNG, JPG, BMP, WebP …).

Ohjelma etsii laudan ja piirtää sen ympärille oranssin kehyksen, joten näet
mitä se löysi.

### Vaihe 2: Tarkista asema

Oikealla näkyy tunnistettu asema samassa suunnassa kuin kuvassa.

- **Oranssi reunus** ruudussa = tunnistus oli epävarma, tarkista se.
- **Klikkaa ruutua** → valitse oikea nappula valikosta (tai *Tyhjä ruutu*).
  Hiiren oikea nappi tyhjentää ruudun.
- **Vuorossa: Valkea / Musta**: ohjelma yrittää arvata vuoron viimeisen
  siirron korostuksesta tai shakista. Tarkista aina!
- **Lauta käännetty (musta alhaalla)**: arvataan automaattisesti
  nappuloiden sijainnista. Korjaa tarvittaessa.
- **Linnoitusoikeudet** päätellään: jos kuningas ja torni ovat
  alkuruuduissaan, linnoitus on sallittu.
- **FEN** näkyy kentässä. Voit kopioida sen tai kirjoittaa oman FENin ja painaa Enter.
- Punainen varoitus kertoo, jos asema on mahdoton (esim. kuningas puuttuu
  tai väärä puoli on shakissa).

### Vaihe 3: Analysoi

- Säädä **syvyyttä** liukusäätimellä (oletus 18; isompi = tarkempi mutta hitaampi).
- Paina **Analysoi** (tai **F5**).
- Kuvaan piirtyy:
  - **vihreä paksu nuoli** = paras siirto
  - **sininen** ja **oranssi** ohut läpikuultava nuoli = vaihtoehdot 2 ja 3
- Kuvan alla näkyvät siirrot, arviot ja jatkot. Arviot ovat **valkean
  näkökulmasta**: `+1.20` = valkea on 1,2 sotilaan verran paremmin, `−0.50` =
  musta paremmin, `Matti 3 (musta)` = musta mattaa kolmessa siirrossa.

### Vaihe 4: Tallenna tai kopioi

- **Tallenna kuva…** (Ctrl+S): PNG tai JPG.
- **Kopioi kuva leikepöydälle** (Ctrl+Shift+C): liitä esim. Discordiin tai WhatsAppiin.

### Pikanäppäimet

| Näppäin | Toiminto |
|---|---|
| Ctrl+V | Liitä kuva leikepöydältä |
| Ctrl+O | Avaa kuva |
| F5 | Analysoi |
| Ctrl+S | Tallenna kuva |
| Ctrl+Shift+C | Kopioi kuva leikepöydälle |

---

## Kansiorakenne

```
shakkinuoli/
├── main.py                 käynnistys, virheiden kirjaus (virheloki.txt)
├── gui.py                  käyttöliittymä (CustomTkinter, tumma teema)
├── board_detect.py         laudan etsintä ja rajaus (OpenCV), 8×8-ruudukko
├── piece_recognition.py    kalibrointi, template matching, FEN, kääntö/vuoro/linnoitus
├── engine.py               Stockfish (python-chess), automaattinen lataus
├── arrows.py               nuolten piirto alkuperäiseen kuvaan
├── kaynnista.bat           käynnistys tuplaklikkaamalla (asentaa kirjastot 1. kerralla)
├── requirements.txt        ajonaikaiset kirjastot
├── requirements-dev.txt    testien lisäkirjastot (cairosvg, pytest)
├── templates/              kalibroinnit (lichess_oletus valmiina)
├── stockfish/              Stockfish-ohjelma (luodaan latauksessa)
└── tests/
    ├── testikuvat.py           testikuvien generointi python-chessin SVG:stä
    ├── test_tunnistus.py       automaattiset testit
    └── luo_oletuskalibrointi.py   luo templates/lichess_oletus
```

## Miten tunnistus toimii (lyhyesti)

1. **Laudan etsintä** (`board_detect.py`): kuvasta etsitään tasavärisiä
   neliöitä (ruutuja) ja vuorottelevia reunaviivoja. Niistä päätellään ruudun
   koko ja ruudukon paikka. Ehdokkaat pisteytetään sen mukaan, kuinka
   säännöllisesti ruutujen värit vuorottelevat, ja ruudukko hienosäädetään
   pikselin tarkkuudella ruutujen rajoihin. Lauta oikaistaan 512×512-kuvaksi.
2. **Nappulat** (`piece_recognition.py`): jokaisen ruudun taustaväri
   arvioidaan ruudun reunoilta, ja jokainen kalibroinnin mallikuva
   "piirretään" tälle taustalle ja verrataan ruutuun pienillä siirtymillä
   (`cv2.matchTemplate`). Siksi korostetut ruudut (viimeinen siirto, shakki)
   eivät haittaa, ja kuningas ja kuningatar tunnistuvat kummankin värisellä
   ruudulla, vaikka aloitusasemassa ne ovat vain yhdellä.
3. **Nuolet** (`arrows.py`): siirron ruudut muunnetaan kuvan ruudukkoon
   (huomioiden kääntö) ja sieltä alkuperäisen kuvan pikseleiksi. Ratsun nuoli
   piirretään L-muotoisena.

## Testit

Testit generoivat satunnaisia laillisia asemia python-chessin
SVG-renderöinnillä eri väriteemoilla ja kokoilla. Mukana on käännettyjä
lautoja, siirtokorostuksia, koordinaatteja ruutujen sisällä ja reunuksessa,
"kuvakaappauksia", joissa lauta on keskellä sotkuista selainikkunaa, sekä
JPEG-pakkausta ja skaalausta. Testit tarkistavat, että FEN tulee oikein.

```bat
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests -q
.venv\Scripts\python tests\test_tunnistus.py 200     REM yhteenveto 200 kuvasta
```

> Windowsissa `cairosvg` tarvitsee lisäksi Cairo-kirjaston (esim. asentamalla
> GTK3-runtimen). Itse ohjelma **ei** tarvitse cairosvg:tä.

## Vianmääritys

| Ongelma | Ratkaisu |
|---|---|
| "Lautaa ei löytynyt" | Rajaa kuvakaappaus tiiviimmin laudan ympärille. Varmista, että koko lauta näkyy eikä sen päällä ole valikoita tai ponnahdusikkunoita. |
| Paljon vääriä nappuloita / oransseja ruutuja | Nappulasetti ei vastaa kalibrointia. Kalibroi kyseisen sivuston aloitusasemasta. |
| Musta ja valkea ovat väärin päin | Vaihda *Lauta käännetty* -valinta. |
| Analyysi ehdottaa outoa siirtoa | Tarkista **vuoro**: kuvasta ei aina voi päätellä, kumman vuoro on. |
| Stockfishin lataus epäonnistuu | Lataa käsin (ks. kohta 4) kansioon `stockfish\`. |
| Ohjelma ei käynnisty | Katso `virheloki.txt`. Poista kansio `.venv` ja käynnistä `kaynnista.bat` uudelleen. |
