# Museum Collection Provenance & Conservation-Intake Assistant
**BITS Pilani WILP | Conversational AI (`S1-26_AIMLCZG521`) | Group 37 — Phase I**

## 1. Project Purpose
A context-aware conversational AI assistant for museum curators to:
- Inspect catalogue records and surface conflicting provenance fields (catalogue vs. archival ledgers).
- Reconcile provenance conflicts while preserving an immutable, dated correction history.
- Log conservation-intake tickets with multi-turn entity memory.
- Enforce explicit action status reporting (`SUCCESS`, `PENDING_APPROVAL`, `SIMULATED`, `FAILED`).

## 2. System Architecture
```mermaid
flowchart LR
    U[Curator / User] --> UI[Streamlit UI / FastAPI Swagger]
    UI --> API[FastAPI Gateway<br/>src/api/app.py]
    API --> MEM[Dialogue Memory<br/>src/dialogue/memory.py]
    API --> LLM[Gemini 3.8 Flash Engine<br/>src/llm/gemini_engine.py]
    LLM <--> TOOLS[Museum Domain Tools<br/>src/tools/museum_tools.py]
    TOOLS <--> DB[(SQLite Database<br/>src/db/database.py)]
    MEM <--> DB
```

## 3. Prerequisites & Reproducibility
- **Python:** 3.11+
- **LLM:** Google Gemini API (`gemini-3.8-flash` via `google-genai==3.6.1`)
- **Database:** SQLite3 (auto-initialized with synthetic museum records on startup)

## 4. Setup & Installation
```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY
```

## 5. Run Commands
**Terminal 1 — Start FastAPI Backend (Swagger UI at `http://127.0.0.1:8000/docs`):**
```bash
uvicorn src.api.app:app --reload --port 8000
```

**Terminal 2 — Start Streamlit Chat UI:**
```bash
streamlit run src/ui/streamlit_app.py
```

## 6. Running Automated Tests
```bash
pytest -v
```

## 7. Known Limitations (Phase I)
- **No Unstructured Document RAG:** Archival references are stored as structured SQLite rows; full PDF/document RAG with passage citations is scheduled for **Phase II**.
- **Simulated External Actions:** `notify_conservation_lab` returns `SIMULATED` and does not send real SMTP emails.
- **Approval Queue:** `HIGH_VALUE` provenance updates are logged as `PENDING_APPROVAL`; the interactive Chief Curator approval dashboard is planned for **Phase II**.

## 8. Team Ownership
See [`CONTRIBUTIONS.md`](CONTRIBUTIONS.md) for the 4-member module breakdown, commit evidence, and Microsoft Stream timestamps.
