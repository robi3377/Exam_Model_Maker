# Generator Modele de Examen

Încarcă un PDF de examen de informatică și generează N variante echivalente structural — fiecare cu întrebări noi, barem de corectare și explicații complete — exportate ca PDF-uri gata de tipărit.

## Cum funcționează

1. **Încarcă** un PDF de examen existent → aplicația îi analizează structura (categorii, tipuri de întrebări, distribuție de dificultate).
2. **Configurează** câte modele vrei și ajustează opțiunile (tip de întrebări, dificultate, limbaj de programare, număr de exerciții).
3. **Descarcă** PDF-urile generate individual sau ca arhivă ZIP.

## Cerințe

- Python 3.11+
- O cheie API de la unul dintre furnizorii AI suportați: **OpenAI**, **Anthropic Claude** sau **Google Gemini**

## Instalare

```bash
# 1. Clonează repository-ul
git clone <url-repo>
cd Exam_Model_Maker

# 2. Creează și activează un mediu virtual
python -m venv venv

# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

# 3. Instalează dependențele
pip install -r backend/requirements.txt
```

## Configurare

```bash
# Copiază template-ul și completează cheia ta
cp backend/.env.example backend/.env
```

Deschide `backend/.env` și setează furnizorul și cheia API:

```env
# Alege unul: openai | claude | gemini
AI_PROVIDER=openai

OPENAI_API_KEY=sk-...        # dacă folosești OpenAI
ANTHROPIC_API_KEY=sk-ant-... # dacă folosești Claude
GEMINI_API_KEY=AIza...       # dacă folosești Gemini
```

Celelalte chei pot rămâne goale — se folosește doar cheia furnizorului activ.

## Pornire

```bash
python main.py
```

Serverul pornește la **http://localhost:8000** și deschide interfața web.

## Utilizare

### Pasul 1 — Încarcă
Trage și plasează un PDF pe zona de încărcare sau apasă **Alege fișier**. Aplicația parsează structura examenului și afișează un sumar al categoriilor detectate, numărul de întrebări și formatul paginii.

### Pasul 2 — Configurează și generează

| Opțiune | Descriere |
|---|---|
| **Număr de modele** | Câte variante noi să genereze (1–20) |
| **Exerciții per model** | Suprascrie numărul total de întrebări (lasă gol pentru a păstra originalul) |
| **Tip de exerciții** | Auto (oglindește originalul) / Scrise (deschise) / Grilă răspuns unic / Grilă răspunsuri multiple |
| **Variante de răspuns** | Numărul de opțiuni per întrebare la grilă (2–8); apare doar pentru tipurile grilă |
| **Dificultate** | Auto (oglindește distribuția originală) / Ușor / Mediu / Greu |
| **Limbaj de programare** | Auto (din model) / C / C++ / Python / Java / JavaScript / Pascal |

Apasă **Generează** și așteaptă. Timpul de generare crește cu numărul de modele și întrebări.

### Pasul 3 — Descarcă
Descarcă fiecare PDF individual sau pe toate ca arhivă ZIP.
Apasă **↩ Generează un alt lot** pentru a începe din nou cu un alt PDF.

## Structura proiectului

```
Exam_Model_Maker/
├── main.py                   # Lansator — pornește serverul FastAPI
├── backend/
│   ├── .env                  # Secretele tale (nu îl adăuga niciodată în git)
│   ├── .env.example          # Template — acesta se adaugă în git
│   ├── requirements.txt
│   └── app/
│       ├── main.py           # Aplicația FastAPI, servire fișiere statice
│       ├── config.py         # Căi, setări
│       ├── models/           # Modele de date Pydantic
│       ├── routers/          # Endpoint-uri API (upload, generate, download)
│       ├── services/         # Logică principală
│       │   ├── ai_client.py      # Interfață unificată pentru furnizorii AI
│       │   ├── ai_analyzer.py    # Analiză structură PDF prin AI
│       │   ├── generator.py      # Prompturi și logică de generare întrebări
│       │   ├── pdf_parser.py     # Extragere text PDF cu pdfplumber
│       │   ├── pdf_renderer.py   # Generare PDF cu ReportLab
│       │   └── validator.py      # Validare răspunsuri MCQ (al doilea apel AI)
│       └── storage/          # Persistență pe disc
│           ├── category_store.py  # Urmărește întrebările folosite per categorie
│           └── structure_store.py # Stochează structurile de examene parsate
└── frontend/
    ├── index.html
    ├── app.js
    └── style.css
```

## Furnizori AI suportați

| Furnizor | Variabilă de mediu | Model implicit |
|---|---|---|
| OpenAI | `OPENAI_API_KEY` | `gpt-4o` |
| Anthropic | `ANTHROPIC_API_KEY` | `claude-opus-4-6` |
| Google | `GEMINI_API_KEY` | `gemini-2.0-flash` |

Schimbă furnizorul oricând modificând `AI_PROVIDER` în `.env` și repornind aplicația.
