---
title: Legal Aid AI
emoji: ⚖️
colorFrom: yellow
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# Legal Aid AI

Frontend pages are in the `frontend/` Vite app. The backend is a small FastAPI RAG MVP for Indian consumer-law questions using only PDFs placed in `backend/documents/`.

The default backend setup uses local SentenceTransformer embeddings with FAISS retrieval, then sends only the retrieved context to Gemini for structured answer generation.

## Backend Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

On Windows:

```powershell
cd backend
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Add your Gemini API key in `backend/.env`:

```text
GEMINI_API_KEY=your_gemini_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
EMBEDDING_PROVIDER=local
LLM_PROVIDER=gemini
```

`GEMINI_MODEL` is pinned to an exact version (not the `gemini-flash-lite-latest` alias) so evaluation results stay comparable between runs; change it deliberately and re-run the evals when you do.

The two legal PDFs should be placed in:

```text
backend/documents/
```

Expected files for this MVP:

```text
backend/documents/consumer_protection_act_2019.pdf
backend/documents/consumer_protection_general_rules_2020.pdf
```

## Ingest PDFs

Because the MVP now uses SentenceTransformer embeddings, any vector store created with a previous embedding provider must be rebuilt. Running `python ingest.py` removes and recreates `backend/vectorstore/` using the configured local embedding model.

```bash
cd backend
source .venv/bin/activate
python ingest.py
```

The ingestion script extracts PDF text page by page, chunks it with a 1000-character chunk size and 160-character overlap, embeds the chunks locally with `sentence-transformers/all-MiniLM-L6-v2`, and stores a FAISS index in `backend/vectorstore/`. The API loads this index and does not recreate it on each question.

## Run Backend

```bash
cd backend
source .venv/bin/activate
uvicorn main:app --reload --port 8000
```

## Lawyer Directory

The **Find a Lawyer** page displays lawyer profiles from the local SQLite database. The backend exposes the directory through the `/api/lawyers` endpoints.

### Import the shared lawyer profiles

After completing Backend Setup and installing the backend requirements, collaborators can import the shared lawyer data into their local database.

**macOS/Linux:**

```bash
cd backend
source .venv/bin/activate
python import_lawyer_seed.py
```

**Windows PowerShell:**

```powershell
cd backend
.venv\Scripts\Activate.ps1
python import_lawyer_seed.py
```

The importer reads `backend/lawyer_directory_seed.json` and adds the lawyer profiles, existing specialization records and source records to the local `backend/legal_aid.db`.

The importer can safely be run more than once. It identifies existing profiles using normalized enrollment numbers and State Bar Council names and avoids inserting duplicate specialization and source records.

### Data included

The shared seed file contains:

- Lawyer names and enrollment details
- State, district and city
- Credential and practice statuses
- Existing specializations
- Source names, URLs and record dates

The shared seed file intentionally excludes:

- Office addresses
- Professional phone numbers
- Professional email addresses

**Credential verification notice:** All 50 profiles in the current seed file are marked `imported_unverified`. The presence of a lawyer profile or source record does not mean that the lawyer's credentials have been independently verified. Do not describe these profiles as verified unless a separate verification process has been completed and the credential status has been updated appropriately.

### Maintainer: regenerate the seed file

The maintainer can regenerate the shared JSON file from their local lawyer database.

```bash
cd backend
source .venv/bin/activate
python export_lawyer_seed.py
```

On Windows PowerShell, activate the environment using:

```powershell
.venv\Scripts\Activate.ps1
```

Review the generated `lawyer_directory_seed.json` before committing it.

**Privacy and database safety:** Never commit or share `legal_aid.db`, database backups, user accounts, saved cases, uploaded documents or other local database files. Only commit the reviewed seed JSON and the relevant scripts.

## User Accounts

People sign up with an email address or a phone number and a password (Sign in, top right). Saved cases and uploaded documents belong to the account that created them, and no other account can see them. Guests can still ask questions, but their conversations are not saved.

Cases and documents saved before accounts existed are given to an **admin account** (`admin@legalaid.local`) the first time the backend starts. Nothing is deleted. To choose the admin password:

```bash
cd backend
python set_admin_password.py
```

Optional settings in `backend/.env`:

```bash
LEGAL_AID_ADMIN_EMAIL=admin@legalaid.local
LEGAL_AID_ADMIN_PASSWORD=...
AUTH_COOKIE_SECURE=true
```

## Run Frontend

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the Vite URL, then use the Ask Question page. The frontend calls `POST /api/ask` through the Vite dev proxy.

## Case File export

From **My Cases** (download icon on each case) or inside an open case on the **Ask** page ("Download case file"), a user can download a saved case as a PDF or Word file to take to a lawyer or the District Legal Services Authority.

It is assembled, not generated: no LLM call is made; every line comes from the saved conversation, user-confirmed document facts, or corpus sources that passed claim verification. See `backend/case_file.py` and the 2026-10-28 entry in `CHANGELOG.md`.

| Endpoint | Returns |
| --- | --- |
| `GET /api/cases/{case_id}/case-file.pdf` | PDF (`application/pdf`) |
| `GET /api/cases/{case_id}/case-file.docx` | Word document |

Both need a signed-in user and use the same check as `GET /api/cases/{case_id}`: `401` for a guest, `404` for an unknown case or one that belongs to someone else, and `409` if the case has no answers yet.

Files are generated per request and streamed back; nothing is stored. The filename is `case-file-<short-title>-<YYYY-MM-DD>.<ext>`.

**PDF needs LibreOffice** (`soffice` on `PATH`), the same requirement as the Complaint Drafter's PDF download.

On macOS: `brew install --cask libreoffice`

On Debian/Ubuntu:

```bash
sudo apt install libreoffice-writer
```

Without it, the `.pdf` endpoint returns `503` with a message telling the user to download the Word version instead, and the UI offers that option. DOCX export has no extra requirement.

The template lives at `backend/templates/case_file_base.docx`; regenerate it with:

```bash
python -c "import build_templates as b; b.build_case_file_base_template()"
```

Run from `backend/`.

Evaluation:

```bash
python evaluate_case_file.py
```

## Check a Message (scam checker)

The **Check a Message** page (`#/scam-check`) lets a user paste a suspicious SMS, WhatsApp or email message and see the warning signs found in it, what to do next, and corpus provisions that may apply.

Backend: `backend/scam_checker.py`.

| Endpoint | Body | Returns |
| --- | --- | --- |
| `POST /api/scam-check` | `{"message": "<up to 2,000 characters>"}` | Scam-check result |

Empty, non-text or oversized input returns `422`. Fixed rules decide the verdict; one Gemini call can only add weak warning signs. If Gemini fails, the rules-only result comes back with a note. There is no "safe" verdict.

The message is never stored or logged, and links in it are never opened.

## Free Legal Aid Check

The **Free Legal Aid Check** page (`#/legal-aid`) is a short wizard that tells a user whether they are likely entitled to free legal services, why (with the legal source), and where to apply.

Backend: `backend/legal_aid_eligibility.py`.

Fixed rules only, with no Gemini call and no login.

| Endpoint | Body | Returns |
| --- | --- | --- |
| `POST /api/legal-aid/eligibility` | State, court, categories, age and optional annual income | Eligibility result and application guidance |

Delhi-only rules are used. Other states and Supreme Court cases return `cannot_determine`, pointing to the appropriate authority.

## Schemes

The **Schemes** page (`#/schemes`) helps someone find central government schemes they may be able to apply for.

It runs entirely on the Python backend and the frontend, with no Node or Postgres requirement for the scheme matching logic.

Data: `backend/data/schemes.json`, cleaned by:

```bash
python scripts/clean_schemes.py
```

Run from `backend/`.

## Running everything (2 terminals)

| Terminal | Command | Port | Serves |
|----------|---------|------|--------|
| 1 | `cd backend && source .venv/bin/activate && uvicorn main:app --reload --port 8000` | **8000** | Python API (`/api/*`) |
| 2 | `cd frontend && npm run dev` | **4000** | React app |

The Vite dev server proxies `/api/*` to `http://localhost:8000`, so the browser only talks to port 4000.

`schemes-legal-support/` is a separate, unused experimental project; the app does not use it.

## Deploying to Hugging Face Spaces

The repo builds into one Docker container (`Dockerfile`, `.dockerignore`): FastAPI serves the API and the built React app from the same origin on port 7860.

1. Create a new Space and choose the Docker SDK.
2. Push this repository to the Space's Git remote.
3. In the Space's Settings → Variables and secrets, add `GEMINI_API_KEY` and `LEGAL_AID_ADMIN_PASSWORD`.
4. The first build installs dependencies, downloads the embedding model and embeds the corpus.

**Data is not kept.** The database, accounts, saved cases and uploaded documents live inside the container and are lost whenever the Space restarts or rebuilds. Do not use a demo Space for real cases.

To try the same image locally:

```bash
docker build -t legal-aid-ai .
docker run -p 7860:7860 -e GEMINI_API_KEY=... -e LEGAL_AID_ADMIN_PASSWORD=... legal-aid-ai
```

Open `http://localhost:7860`.

## Local Development Fallback

For a local smoke test without a Gemini API key, use:

```text
EMBEDDING_PROVIDER=local
LLM_PROVIDER=local
```

This still uses the local SentenceTransformer FAISS retrieval flow, but it does not call Gemini. Use `LLM_PROVIDER=gemini` with `GEMINI_API_KEY` for real generated answers.

# Legal-Aid-Ai
