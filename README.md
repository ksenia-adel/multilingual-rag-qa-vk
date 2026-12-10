# Virumaa kolledži õppeinfo vestlusrobot

Mitmekeelne küsimustele vastamise vestlusrobot õppeinfo jaoks. Robot vastab eesti, vene või inglise keeles esitatud
küsimustele dokumentide (korrad, juhendid, lepingud jms) põhjal. Vastused põhinevad ainult teadmistebaasi
dokumentidel. Iga vastuse all näitab robot allikat: dokumendi nime, mis on lingina, kui allika aadress on antud.

Programmiga kaasneb Virumaa kolledži kaheksa dokumenti kolmes keeles (kaust `documents/`, kokku 24 faili, loend failis
`documents/manifest.csv`). Rakenduse esimesel käivitamisel indekseeritakse need automaatselt (umbes minut); lisaks saab
dokumente halduslehel ise lisada ja kustutada.

## Mida robot teeb

- **Vestlus** — esita küsimus eesti, vene või inglise keeles; vastus tuleb küsimuse keeles. Dokumentidest saab otsida
  kõigis keeltes või ainult ET, EN või RU keeles. Märkeruut „Kasuta eelnevaid sõnumeid..." võimaldab robotil võtta
  jätkuküsimuste puhul arvesse varasemaid sõnumeid ning „Puhasta vestlus" tühjendab vestluse. Kui dokumentides
  vastust ei ole, ütleb robot seda otse, selle asemel et arvata.
- **Dokumentide haldus** — laadi üles PDF-, DOCX-, TXT- või MD-fail ning sisesta selle pealkiri, kategooria,
  **Allika URL** (veebileht, kust fail pärineb) ja keel (kohustuslik). Lehel on ka üleslaaditud dokumentide loend ning
  neid saab sealt kustutada. Kui seade `ADMIN_PASSWORD` on määratud, küsib leht parooli (soovitatav, kui rakendus on
  avalikult kättesaadav).

Lühidalt tööpõhimõttest: üleslaaditud dokument jagatakse fragmentideks ja salvestatakse kohalikku vektorandmebaasi
(ChromaDB), kasutades mitmekeelset otsingumudelit. Iga küsimuse jaoks leitakse valitud dokumendikeeles kõige
sarnasemad fragmendid ning saadetakse koos küsimusega keelemudelile (vaikimisi OpenAI `gpt-4o-mini`, valikuliselt
Anthropic Claude, vt „Seaded"), mis koostab vastuse.

## Nõuded

- Python 3.11 või uuem (https://www.python.org/downloads/; Windowsis märgi paigaldamisel ära „Add python.exe to PATH")
- Internetiühendus (esimesel käivitamisel laaditakse alla teegid ja otsingumudel; vastamiseks on internetti samuti vaja)
- API võti ühele keelemudeli teenusele: OpenAI (vaikimisi) või Anthropic (Claude). Vastamine maksab API kasutuse eest.

## Käivitamine Macis

Ava Terminal selles kaustas ja käivita:

```bash
bash start_mac.sh
```

## Käivitamine Windowsis

Tee topeltklõps failil `start_windows.bat`.

## Mis juhtub esimesel käivitamisel

Skript loob kausta `.venv` privaatse Pythoni keskkonna, paigaldab teegid (5–15 minutit), laeb alla otsingumudeli
(umbes 450 MB), küsib sinu OpenAI API võtit (see salvestatakse ainult selles kaustas olevasse faili `.env`),
käivitab vestlusroboti ja avab selle brauseris. Järgmised käivitused võtavad umbes minuti. Hoia aken vestlusroboti
kasutamise ajal lahti; peatamiseks vajuta aknas `Ctrl+C` (Windowsis võid akna ka sulgeda). Käivitusskriptid küsivad
OpenAI võtit; Claude'i kasutamiseks käivita rakendus käsitsi (vt allpool) ja pane Anthropicu võti faili `.env`.

## Käsitsi käivitamine (Mac ja Windows)

```bash
python3.11 -m venv .venv           # Windows: py -3.11 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env; seejärel pane API võti faili .env
streamlit run app.py
```

## Esimesed sammud vestlusrobotis

1. Ava **Vestlus** ja esita küsimus: kaasasolevad dokumendid on juba indekseeritud.
2. Oma dokumendi lisamiseks ava vasakus menüüs **Dokumentide haldus**, vali fail, täida pealkiri, kategooria,
   Allika URL ja keel ning vajuta „Laadi üles ja indekseeri". Sama dokument mitmes keeles laaditakse üles eraldi
   failidena, igaühel oma keel.

## Seaded

Kohustuslik on ühe keelemudeli API võti failis `.env`: vaikimisi `OPENAI_API_KEY` (mudel `gpt-4o-mini`).
Keelemudelina saab kasutada ka Anthropic Claude'i: pane faili `.env` (Streamlit Community Cloudis jaotisse Secrets)
`ANTHROPIC_API_KEY` ja soovi korral `LLM_PROVIDER=claude` (mudel on vaikimisi `claude-haiku-5-5`, muuta saab
seadega `ANTHROPIC_MODEL`). Kui `LLM_PROVIDER` on määramata, valitakse teenusepakkuja selle järgi, milline võti on
olemas; kui on mõlemad, kasutatakse OpenAI-d. Otsing ja prompt on mõlema teenusepakkuja puhul samad.
Failis `.env.example` on loetletud valikulised seaded (mudeli nimi, fragmentide arv, sarnasuse lävi, halduslehe
parool `ADMIN_PASSWORD` jt) koos vaikeväärtustega.

## Kus andmeid hoitakse

- `data/` — andmebaas (`app.db`: dokumentide loend ja esitatud küsimuste logi) ning otsinguindeks (`chroma/`);
- `uploads/` — üleslaaditud failide koopiad.

Teadmistebaasi uuesti loomiseks (näiteks pärast kausta `documents/` muutmist) peata programm ja kustuta mõlema kausta
sisu (failid `.gitkeep` jäta alles); järgmisel käivitamisel luuakse baas uuesti kaustast `documents/`. Veebiserveris
(Streamlit Community Cloud) neid kaustu ei säilitata, seega luuakse baas iga serveri taaskäivituse järel uuesti.

Ära saada faili `.env` kellelegi: selles on sinu API võti.

## Failid

- `app.py` — Streamliti kasutajaliides;
- `documents/` — kaasasolevad dokumendid (ET, EN, RU) ja loend `manifest.csv`; `load_documents.py` indekseerib need;
- `src/` — dokumentide lugemine, jagamine, vektorotsing, keele tuvastamine ja vastuste genereerimine;
- `start_mac.sh`, `start_windows.bat`, `setup_helper.py` — käivitusskriptid;
- `requirements.txt` — Pythoni teegid; `.env.example` — seadete mall.
