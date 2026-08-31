# Devpost submission — Paper Studio

Copy-paste source for the Devpost form. Track: **Taskmaster**.

---

## Project name

```
Paper Studio
```

## Elevator pitch (tagline — keep under ~200 characters)

```
Describe a paper revision in plain English; get back a build that compiles, verifies its own fonts, and audits every citation. Gemini 3.7 Flash + Google ADK, running on Google Compute Engine.
```

---

## About the project

### Inspiration

Anyone who writes papers in LaTeX knows the loop: make an edit, run the compiler, decode
an error forty lines deep in the log, fix, repeat. For multilingual work it is worse —
`xelatex` will happily emit a PDF with missing glyphs and say nothing about it. We wanted
an agent that owns that entire loop: you say what you want changed, and it comes back with
something that actually builds, not a diff you have to shepherd through `latexmk` yourself.

### What it does

Paper Studio is a LaTeX writing workbench with an agent that carries a revision request
from natural language all the way to a clean build.

- **Edits the sources directly** from a plain-language request — *"tighten the
  introduction"*, *"add a robustness-check paragraph and cite the relevant literature"*,
  *"make a Japanese companion version"*.
- **Runs a deterministic self-check loop**: compiles every language variant, feeds the
  LaTeX errors back to the model, and lets it fix them (up to 3 rounds).
- **Verifies the PDF for missing glyphs** by diffing the source's non-ASCII characters
  against the PDF's extractable text — the failure `xelatex` / `lualatex` never log. On
  one run a Japanese companion produced a PDF with 0 of 41 characters rendered; only this
  check caught it.
- **Audits every new citation** against a ledger of entries actually fetched from Semantic
  Scholar / arXiv / Crossref. Hand-written or hallucinated BibTeX gets flagged in the UI.
- **Snapshots a reviewable version** (content-addressed, sha256) only when the build is
  clean, and streams the diff, compile status and PDF back to the browser over SSE.

Around that, it has a **three-axis language model** (paper language, multiple companion
translations kept in sync, chat language — 12 built-in language profiles shipped as YAML,
including RTL and `lualatex`) and a **three-tier skill system** (builtin / user / project,
in ADK's `SKILL.md` format, interoperable with Claude and Codex skills) so a discipline's
writing standard travels with the paper.

### How we built it

- **Agent — Google ADK 2.8 (Python).** A single `LlmAgent` wrapped in a `Runner`, with
  sessions persisted in SQLite via `DatabaseSessionService`. Tools: `EnvironmentToolset`
  (file / shell) backed by a custom sandbox `Environment` that confines writes to the
  project directory and gates shell commands behind in-UI approval; `SkillToolset`; and
  `FunctionTool`s for literature search and a mid-turn compile self-check.
- **Model — Gemini 3.7 Flash** via Vertex AI (`global` endpoint).
- **The Taskmaster loop is plain Python around the `Runner`** — not an ADK `LoopAgent`
  (see Challenges).
- **Backend — FastAPI + Server-Sent Events**, running entirely on a **Google Compute
  Engine** VM (`asia-east2-c`) behind Caddy for automatic HTTPS on a custom domain.
- **LaTeX — TeX Live** (`pdflatex` / `xelatex` / `lualatex`), `pylatexenc` for preamble
  manipulation, `PyMuPDF` for the glyph check, `bibtexparser` for the citation audit,
  SyncTeX for click-to-source between the PDF and the editor.
- **Frontend — React + TypeScript + Zustand**, CodeMirror 6, pdf.js, react-i18next
  (English / 简体中文).

### Data sources

All literature and citations come from public scholarly APIs, never the model's memory:
the **Semantic Scholar Graph API** (keyword search, citation-graph traversal), the
**arXiv API** (preprints), **Crossref** (title lookup for older-journal DOIs Semantic
Scholar's index misses), and **DOI content negotiation** plus the **arXiv BibTeX
endpoint** for authoritative BibTeX. Every `\cite` must be preceded by a `get_bibtex`
call, and the returned keys are reconciled against the `.bib` file after the turn.

### Challenges we ran into

- **ADK's `LoopAgent` is the wrong shape for a build loop.** Its loop body is itself an
  agent, so there is no seam to run a deterministic compile between iterations. We moved
  the "edit → must compile → must fix → snapshot only if clean" invariant into plain
  Python around the `Runner`, and kept the model's compile tool as an *optional* extra.
- **`pdf=true` is not `compiled successfully`.** `xelatex` / `lualatex` will produce a PDF
  with zero glyphs rendered and an empty `.log`. Re-checking non-ASCII coverage against
  the PDF's text is the only reliable signal.
- **Prompt rules don't stop citation fabrication.** "Don't hand-write BibTeX" in the
  system prompt doesn't hold; a ledger diffed against the `.bib` after each turn does.
- **Making the sandbox structural**, by putting the path guard in a custom ADK
  `Environment` subclass rather than a post-hoc hook, so writes simply cannot escape the
  project directory.
- **Deploying onto a VM that already runs other services** — a resource-limited `systemd`
  unit, append-only Caddy config, atomic reload so a bad config can never take the box
  down.

### Accomplishments that we're proud of

- The agent returns **builds, not diffs to babysit** — the compile, glyph and citation
  gates all run before anything is saved.
- **12 languages, zero code per language**: engine selection and preamble rules live in
  YAML profiles, so adding a language is a one-file change.
- **Citation honesty is enforced by a check, not a hope.**
- Runs **entirely on Google Cloud** with a real domain and automatic HTTPS.

### What we learned

- Verification belongs in deterministic code *around* the agent, not in the prompt.
- Personalization belongs in data — moving typesetting rules into YAML turned "add a
  language" from a code change into a one-file change, and made 12 languages tractable
  instead of 1.
- A signal you can't trust (`pdf=true`) is worse than no signal.

### What's next for Paper Studio

- A structured reviewer-response mode: import a set of reviews, track which comments each
  revision addresses.
- Reference-manager import (Zotero / existing BibTeX libraries).
- Figure and table generation from data files already in the project.
- Cross-document consistency checks between a paper and its companion translations.

---

## Built With

```
python, fastapi, google-adk, gemini, vertex-ai, google-cloud, google-compute-engine,
react, typescript, zustand, codemirror, pdf.js, latex, texlive, pymupdf, bibtexparser,
sqlite, caddy, server-sent-events
```

## "Try it out" links

```
https://paper-studio.siruizou.com
https://github.com/siruizou2005/paper-studio
```

---

## Fields you still need to set yourself

| Field | Value |
|---|---|
| **Track** | Taskmaster |
| **Video** | ≤4 min, public YouTube/Vimeo, English narration or captions — add link |
| **Thumbnail** | a screenshot of the app, or `docs/architecture.html` rendered |
| **Architecture diagram** | screenshot of `docs/architecture.html` (light mode) → PNG upload |
| **Google SDK / tooling used** | Google ADK (Agent Development Kit), Python 2.8; Vertex AI |
| **Project start date** | confirm the real date; align with the pre-existing-code note in README |
| **Team** | confirm members / solo |
| **Testing instructions / access** | site is open for browsing; the access token that unlocks the AI features goes here (or in the organizers' private channel), **not** in the public README |
| **Pre-existing / third-party code** | see the "Built with / pre-existing code disclosure" section of the README |
