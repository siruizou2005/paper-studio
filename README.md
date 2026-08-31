# Paper Studio

> Give the agent a revision request in plain language — get back a **compiled, glyph-checked, citation-audited** paper, with every translated companion version kept in sync.

**Built with Gemini 3.7 Flash · Google ADK (Python) · Google Cloud (Compute Engine + Vertex AI)**

| | |
|---|---|
| **Live demo** | https://paper-studio.siruizou.com |
| **Track** | Taskmaster |
| **Health check** | `curl https://paper-studio.siruizou.com/api/health` |
| **Demo video** | _<add YouTube/Vimeo link before submitting>_ |

---

## What it does

Paper Studio is an autonomous LaTeX writing desk for academic papers. You describe a
change — *"tighten the introduction"*, *"add a robustness check discussion and cite the
relevant literature"*, *"translate the paper into a Japanese companion version"* — and the
agent carries the task all the way to a **build that actually compiles**:

1. It edits the `.tex` sources directly.
2. A **deterministic self-check loop** compiles every language variant, feeds any LaTeX
   errors back to the model, and lets it fix them (up to 3 rounds).
3. It verifies the PDF for **missing glyphs** — the failure mode that `xelatex`/`lualatex`
   log *nothing* about but that silently renders CJK/RTL text as blank boxes.
4. It **audits every new citation** against a ledger of entries actually fetched from
   Semantic Scholar / arXiv / Crossref — hand-written or hallucinated BibTeX is flagged.
5. Only a clean build is snapshotted as a reviewable version and pushed to the UI.

The result is an agent you can hand a real revision request and trust to return
something that builds, not a diff you have to babysit through `latexmk`.

---

## The Taskmaster loop

```mermaid
flowchart TD
    U[User: revision request in natural language] --> A[LlmAgent and Gemini 3.7 Flash]
    A -->|EditFile / WriteFile in sandbox| F[(Project .tex sources)]
    A -.->|search then get_bibtex| P[Semantic Scholar / arXiv / Crossref]
    P -.->|verified BibTeX| F
    F --> D{Tree digest changed?}
    D -->|no| DONE[UI gets the reply, no version]
    D -->|yes| C[Compile every variant with TeX Live]
    C --> G[Glyph-coverage check with PyMuPDF]
    G --> E{Errors?}
    E -->|yes, up to 3 rounds| FIX[Feed error list back to agent]
    FIX --> A
    E -->|no, or rounds exhausted| CITE[Citation audit: bibtexparser plus ledger]
    CITE --> V[Snapshot version, content-addressed sha256]
    V --> DONE2[SSE to UI: diff, compile status, PDF, warnings]
```

**Why a deterministic loop instead of ADK's `LoopAgent`?** Compilation has to happen the
moment a file changes — not when the model decides to call a tool. The `LoopAgent` loop
body *is* an agent, so there is no seam to run an external compile step between turns. We
keep the "edit → must compile → must fix → snapshot only if clean" invariant in ordinary
Python around the `Runner`, and *also* expose a `compile_paper` tool so the model can
self-check mid-turn if it wants to. (This trade-off is documented in
[`server/agent/runtime.py`](server/agent/runtime.py).)

---

## Architecture

A rendered version (for slides / Devpost upload) lives in
[`docs/architecture.html`](docs/architecture.html).

```mermaid
flowchart LR
    W[Browser SPA: React, TypeScript, Zustand, CodeMirror, pdf.js]
    subgraph GCE [Google Compute Engine]
      CADDY[Caddy: automatic HTTPS, shared-token guard]
      API[FastAPI: REST and SSE]
      RT[ADK Runner and LlmAgent]
      TL[TeX Live: pdflatex, xelatex, lualatex]
      DB[(SQLite: ADK sessions)]
      FS[(Project store: CAS versions)]
      AV[analysis-venv: numpy, pandas, statsmodels]
    end
    VX[Vertex AI: Gemini 3.7 Flash]
    EXT[Semantic Scholar, arXiv, Crossref]

    W -->|requests and SSE over HTTPS| CADDY
    CADDY --> API
    API --> RT
    API --> FS
    RT -->|generate| VX
    RT -->|EnvironmentToolset, SkillToolset, FunctionTool| FS
    RT --> TL
    RT --> DB
    RT --> AV
    RT -->|search, get_bibtex| EXT
```

| Layer | Stack | Notes |
|---|---|---|
| Frontend | React 18, TypeScript, Zustand, CodeMirror 6, pdf.js, react-i18next | Source / PDF / translation panes side by side; click the PDF to jump to source (SyncTeX); diff & version drawer; in-app skill and language editors. UI in English or 简体中文. |
| API | FastAPI, Uvicorn, SSE | Same origin serves the built SPA. On a public deployment only the model-invoking endpoints require the shared token; everything else (browsing, PDFs, history) is open. |
| Agent | **Google ADK 2.8 (Python)** — `LlmAgent`, `Runner`, `DatabaseSessionService`, `SkillToolset`, `EnvironmentToolset`, `FunctionTool` | See [below](#how-the-agent-is-built-google-adk). |
| Model | **Gemini 3.7 Flash** via Vertex AI (`global` endpoint) or the Gemini API | Model is per-project configurable; the picker marks which ids satisfy the "Gemini 3.5 or newer" rule. |
| LaTeX | TeX Live, pylatexenc, PyMuPDF, bibtexparser, SyncTeX | Multi-engine compile, preamble injection, glyph verification, citation audit, bidirectional PDF↔source. |
| Infra | Google Compute Engine + Caddy | Backend runs entirely on GCE; `systemd` unit with `CPUQuota=150% MemoryMax=1800M` so LaTeX builds can't starve co-tenant services. |
| Storage | Content-addressed version store + SQLite | Unchanged files (figures, `.sty`) are stored once across all versions. |

---

## Live demo — for judges

**https://paper-studio.siruizou.com**

Open the URL and you can browse the pre-loaded projects, read the source and the compiled
PDFs, page through version history, and take the guided tour — no credentials needed.

The **AI features** (agent chat, companion-version generation) need a shared access token,
provided with the hackathon submission. Opening the site with it once stores it locally
and strips it from the URL. Health check, always open:

```bash
curl https://paper-studio.siruizou.com/api/health
# {"ok": true, "version": "2.0.0", "model": "gemini-3.7-flash"}
```

### What to try (with the access token)

| Try this | What you should see |
|---|---|
| Open the pre-loaded **"Insider Trading and Price Discovery"** project | English source, a Chinese companion, and a Japanese companion, each with its own compiled PDF |
| **Ask mode**: *"Walk me through the identification strategy in section 3"* | Read-only Q&A — the agent reads the relevant `.tex` and explains, no file edits |
| **Write mode**: *"Add a paragraph to the conclusion on external validity and cite two related papers"* | Tool calls stream in: `search_semantic_scholar` → `get_bibtex` → `EditFile`; then the compile loop runs; then a new version card with a diff |
| Generate a companion: **Settings → Languages → add French** | The agent translates content only; the engine adaptation (polyglossia etc.) is applied deterministically; the French PDF compiles |
| Open the **Versions** drawer | Every agent turn is a content-addressed snapshot you can diff or restore |

---

## Run it locally

### Prerequisites

- Python **3.11+**
- Node **18+** (for the frontend build)
- **TeX Live** with the CJK / European / Cyrillic / Arabic language packs and `xetex` +
  `luatex`. On Debian/Ubuntu:
  ```bash
  sudo apt-get install texlive-latex-recommended texlive-latex-extra texlive-fonts-recommended \
    texlive-science texlive-bibtex-extra biber texlive-xetex texlive-luatex \
    texlive-lang-cjk texlive-lang-japanese texlive-lang-korean texlive-lang-cyrillic \
    texlive-lang-arabic texlive-lang-european fonts-noto-cjk fonts-nanum poppler-utils
  ```
  On macOS: `brew install --cask mactex-no-gui` (or MacTeX).
- A **Google model credential** — Vertex AI (recommended) or a Gemini API key. See
  [step 3 below](#3-model-credentials).

### 1. Backend

```bash
python3 -m venv .venv
./.venv/bin/pip install -e ".[dev]"
cp .env.example .env          # then edit — see Configuration below
./.venv/bin/uvicorn server.app:app --port 8788 --reload
```

- API docs: http://localhost:8788/api/docs
- Health: http://localhost:8788/api/health

### 2. Frontend

```bash
cd web
npm install
npm run dev        # http://localhost:5181, proxies /api -> :8788
```

For a production-style run, build the SPA and let FastAPI serve it from the same origin:

```bash
cd web && npm run build && cd ..
./.venv/bin/uvicorn server.app:app --port 8788      # now serves web/dist at /
```

### 3. Model credentials

Put **one** of these in `.env`:

**A. Gemini API key** (simplest, works anywhere) — get one from Google AI Studio:
```dotenv
GOOGLE_GENAI_USE_VERTEXAI=false
GOOGLE_API_KEY=your-key
```

**B. Vertex AI with Application Default Credentials** (what the deployment uses):
```dotenv
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=your-project-id
GOOGLE_CLOUD_LOCATION=global
# then: gcloud auth application-default login
```

**C. Vertex AI with a service-account key:**
```dotenv
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=your-project-id
GOOGLE_CLOUD_LOCATION=global
GOOGLE_APPLICATION_CREDENTIALS=/absolute/path/to/sa-key.json
```

### 4. Verify the agent end to end

Compilation and the fix loop only exercise fully once the model can be reached:

```bash
./.venv/bin/paper-studio project new "Smoke Test" --preset plain-en-zh
# open http://localhost:5181, enter write mode, ask it to add a sentence and cite a paper,
# and confirm the compile loop + version snapshot fire.
```

### CLI

```bash
paper-studio langs                       # 12 language profiles
paper-studio skills                      # list skills (source tier · active mode · token cost)
paper-studio skills scan                 # scan ~/.claude, ~/.codex, ... for importable skills
paper-studio skills import DIR|ZIP       # import (normalised into ADK layout)
paper-studio skills export NAME -o x.zip
paper-studio presets
paper-studio project new "My Paper" --preset econ-en-zh
paper-studio project set ID --companion ja --skill econ-write=resident
```

---

## Configuration

All configuration is environment variables (loaded from `.env` at the repo root). Nothing
is required for a local run except a model credential.

| Variable | Default | Purpose |
|---|---|---|
| `GOOGLE_GENAI_USE_VERTEXAI` | `false` | `true` = route through Vertex AI; `false` = Gemini API. |
| `GOOGLE_CLOUD_PROJECT` | — | Vertex AI project id. |
| `GOOGLE_CLOUD_LOCATION` | — | Vertex AI region; use `global` for Gemini 3.x. |
| `GOOGLE_API_KEY` | — | Gemini API key (when not using Vertex AI). |
| `GOOGLE_APPLICATION_CREDENTIALS` | — | Path to a service-account JSON key (optional). |
| `PAPER_MODEL` | `gemini-3.7-flash` | Default model id for new projects. |
| `PAPER_STUDIO_TOKEN` | _(empty)_ | Shared token gating the model-invoking endpoints on a public deployment. Empty = no check (local dev). Browsing and `/api/health` are never gated. |
| `S2_API_KEY` | — | Semantic Scholar API key (optional; without it the public rate limit is easy to hit). |
| `PAPER_STUDIO_DATA` | `./data` | Runtime project store location. |
| `PAPER_STUDIO_HOME` | `~/.paper-studio` | User-level skills / presets / settings. |
| `PAPER_ANALYSIS_PYTHON` | `/opt/paper-studio/analysis-venv/bin/python` | Interpreter the agent uses for data analysis scripts. Set to your venv locally. |
| `LOG_LEVEL` | `INFO` | Standard logging level. |

---

## How the agent is built (Google ADK)

Everything routes through a single [`LlmAgent`](server/agent/runtime.py) wrapped in an ADK
`Runner`, with sessions persisted by `DatabaseSessionService` (SQLite via `aiosqlite`).

**Tools given to the agent:**

- **`EnvironmentToolset`** — ADK's file/shell tools (`ReadFile`, `WriteFile`, `EditFile`,
  `Execute`), backed by a custom [`ProjectEnvironment`](server/agent/environment.py) that
  is the sandbox boundary: writes are allowed *only* inside the project's `files/`
  directory, user-configured reference directories (data, code, results) are read-only,
  and terminal commands are gated per-command by an in-UI approval (or sandboxed
  auto-run, or disabled — a per-project setting). In **ask mode** the toolset is
  `tool_filter`-ed down to `ReadFile` only.
- **`SkillToolset`** — exposes on-demand writing-standard skills via `list_skills` /
  `load_skill`, plus a registry for `search_skills` and fallback loading.
- **`FunctionTool`s** — the literature tools (`search_semantic_scholar`, `search_arxiv`,
  `get_bibtex`, `paper_details`) and a `compile_paper` self-check tool (write mode only).

**Around the agent**, [`runtime.py`](server/agent/runtime.py) owns the Taskmaster loop:
detect a working-tree change by digest → compile all variants concurrently → up to
`MAX_FIX_ROUNDS` repair turns seeded with the extracted error list → citation audit →
content-addressed snapshot → SSE event stream. The **companion-translation** path
(`run_translate_init`) uses the same machinery with an instruction override, and pushes
engine adaptation (injecting `ctex` / `luatexja` / `polyglossia`, removing conflicting
packages) into deterministic code in [`core/latex.py`](server/core/latex.py) rather than
trusting the prompt.

The **system prompt** is assembled from data, not hard-coded
([`server/agent/prompts.py`](server/agent/prompts.py)): persona and writing guidance come
from the active skills' front-matter; language-specific typesetting rules come from the
language profiles. Adding a discipline or a language touches no Python.

---

## Personalization

### Language: four independent axes

A v1 prototype glued four decisions to the single word "Chinese". v2 separates them:

| Axis | Meaning |
|---|---|
| `languages.paper` | Main body language (main file `main.tex`) |
| `languages.companions[]` | Companion languages — **multiple at once** (`main.zh-Hans.tex` + `main.ja.tex`) |
| `languages.chat` | Assistant reply language (`auto` = follow the user) |
| UI language | Global setting (English / 简体中文) |

Each language is one YAML profile in
[`server/langs/profiles/`](server/langs/profiles/) declaring its engine, the packages to
inject, the conflicting packages to strip, and a glyph probe. **12 built in:** `en`
`zh-Hans` `zh-Hant` `ja` `ko` `es` `fr` `de` `pt` `ru` `ar` `he` (including `lualatex`
and RTL). Adding a language = adding a YAML file.

### Skills: three sources × three modes

```
builtin   <repo>/skills/            ships with the product, read-only
user      ~/.paper-studio/skills/   follows the person
project   <project>/.skills/        follows the paper, travels in the export ZIP
priority: project > user > builtin  (same-name shadowing)
```

Each skill has three activation modes: `off` / `on_demand` (enters `list_skills`, the
model decides whether to `load`) / `resident` (spliced straight into the system prompt
every turn). The UI shows the token cost of resident skills. The format is ADK's
`SKILL.md` (`name` + `description` + `references/`), interoperable with Claude / Codex
skills. Custom fields go under `metadata`:

```yaml
metadata:
  domain: economics
  persona: economics paper assistant
  translator: rigorous academic translator for economics
  guide: reader-first, triangular style, concrete over abstract
  default_mode: on_demand
```

Built-in skill: **`econ-write`** — an economics-paper writing standard synthesised from
50+ published guides (Cochrane, McCloskey, Shapiro, Head, Bellemare, and others). Adding a
discipline = adding a folder.

### Presets

A named bundle of (language combination + skill selection + model). Four built in
(`econ-en-zh`, `econ-en`, `plain-en-zh`, `plain-en`); any project can be saved as a new
preset.

---

## Repository layout

```
server/
  app.py            FastAPI entry (token guard / SPA hosting)
  config.py         paths & environment
  api/              projects · files · compile · versions · chat · skills · languages · settings
  core/
    store.py        project storage / file tree / workspace digest / main-file detection
    versions.py     content-addressed snapshots (sha256 dedup) · restore
    diff.py         line diff -> context hunks
    compile.py      multi-variant compile + SyncTeX reverse lookup + glyph check
    latex.py        preamble injection / package-conflict handling / macro extraction (pylatexenc)
    pdf.py          rasterise / text extract / glyph-coverage check (PyMuPDF)
    bib.py          citation-authenticity audit (bibtexparser + ledger)
    sync.py         bilingual scroll-sync anchors
    runs.py         background run centre + SSE replay
    approvals.py    human approval for terminal commands
  langs/            language profile registry
  skills/           three-tier registry · load / normalise / import-export / edit
  agent/
    runtime.py      ADK assembly + the Taskmaster loop
    prompts.py      data-driven system prompt assembly
    environment.py  sandbox (ProjectEnvironment over ADK LocalEnvironment)
    tools/papers.py Semantic Scholar / arXiv / Crossref tools
web/                React + TypeScript + Zustand SPA
skills/econ-write/  built-in writing standard
presets/            built-in presets
deploy/             Compute Engine deployment notes
```

---

## Data sources

Literature search and citation are backed by public scholarly APIs, never by the model's
memory:

- **Semantic Scholar Graph API** — keyword search across ~200M papers, citation counts,
  TLDRs, open-access PDFs, citation-graph traversal.
- **arXiv API** — preprints / working papers.
- **Crossref** — title lookup for older-journal DOIs that Semantic Scholar's DOI index
  misses.
- **DOI content negotiation** (Crossref / DataCite) and the **arXiv BibTeX endpoint** —
  authoritative BibTeX.

Every `\cite` must be preceded by a `get_bibtex` call; the returned entry keys are
recorded in a `CitationLedger`, and after the turn any `.bib` entry that appeared without
going through the ledger is flagged in the UI as possibly fabricated
([`server/core/bib.py`](server/core/bib.py)).

---

## Google Cloud deployment

The backend runs **entirely on Google Compute Engine** (`asia-east2-c`, Hong Kong; GCP
project `gen-lang-client-0072780516`), fronted by Caddy for automatic HTTPS. The model is
served by **Vertex AI** (Gemini 3.7 Flash, `global` endpoint). Full notes, the systemd
unit, the installed TeX Live set, and measured compile times for all three engines are in
[`deploy/README.md`](deploy/README.md).

Evidence for reviewers (shown in the demo video):

| Requirement | How it's met | Shown by |
|---|---|---|
| Gemini 3.5 or newer | `gemini-3.7-flash` | Settings panel model field |
| Google agent framework | Google ADK Python 2.8 (`LlmAgent` / `Runner` / `SkillToolset` / `EnvironmentToolset` / `DatabaseSessionService`) | Architecture diagram + source |
| Google Cloud infrastructure | Compute Engine (Hong Kong) | GCP console screenshot |
| Backend runs on Google Cloud | Whole backend on the VM | Console + `journalctl -u paper-studio -f` live logs during the demo + custom domain + automatic HTTPS |

---

## Built with / pre-existing code disclosure

**Frameworks & services:** Google ADK (Python), Google GenAI SDK, Gemini 3.7 Flash,
Vertex AI, Google Compute Engine.

**Backend:** FastAPI, Uvicorn, Pydantic, SQLAlchemy + aiosqlite, httpx, pylatexenc,
PyMuPDF, bibtexparser, PyYAML.

**Frontend:** React, TypeScript, Zustand, Vite, CodeMirror 6, pdf.js, KaTeX,
react-i18next, react-markdown.

**Typesetting:** TeX Live (`pdflatex` / `xelatex` / `lualatex`, biber/bibtex), Noto CJK
and Nanum fonts, poppler-utils. pdf.js standard fonts (Liberation, Foxit) are vendored
under `web/public/pdfjs/` under their respective licenses.

**External data:** Semantic Scholar, arXiv, and Crossref public APIs.

**Pre-existing code:** This is **v2**, a ground-up rewrite in Python on Google ADK. An
earlier prototype ("v1", Node.js) explored the same idea with a different, non-ADK agent
loop and a Chinese-only translation path; no v1 code is included in this repository.
Source comments mark where control flow was re-derived from v1 (e.g. `compile.js` →
`server/core/compile.py`). The `econ-write` skill's guidance text is synthesised from
published economics-writing guides, cited within the skill.

> _Authors: confirm the v1 timeline against the Devpost "project start date" field and
> adjust this paragraph if v1 predates the hackathon window._

---

## What we learned

- **`LoopAgent` is the wrong shape for a build loop.** ADK's loop primitive iterates an
  agent; it gives you no place to run a deterministic compile between iterations. Wrapping
  the `Runner` in plain Python and keeping the model's compile tool as an *optional*
  extra turned out cleaner and more predictable.
- **`pdf=true` is not `compiled successfully`.** `xelatex`/`lualatex` will happily emit a
  PDF with zero glyphs rendered and an empty `.log`. Re-checking non-ASCII coverage
  against the PDF's extractable text is the only reliable signal — on one run, a Japanese
  companion produced a PDF with 0 of 41 characters rendered.
- **Citation honesty needs to be a check, not a rule.** A prompt saying "don't fabricate
  BibTeX" doesn't hold. A ledger of what was actually fetched, diffed against the `.bib`
  after the turn, does.
- **Personalization belongs in data.** Moving engine selection and preamble rules into
  YAML language profiles turned "add a language" from a code change into a one-file
  change — and made 12 languages tractable instead of 1.
- **The sandbox is the interesting part of the agent.** Putting the path guard in a
  custom `Environment` subclass (writes can't escape `files/`, references are read-only,
  shell is approval-gated) means safety is structural, not a post-hoc hook.

---

## License

Not yet chosen — the authors will add a `LICENSE` file before the repository is made
public. Third-party components retain their own licenses (see above).
