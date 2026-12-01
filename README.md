---
title: AI ML Knowledge Assistant
emoji: 📚
colorFrom: blue
colorTo: indigo
sdk: gradio
sdk_version: 6.32.0
python_version: "3.12.12"
app_file: app.py
pinned: false
preload_from_hub:
  - sentence-transformers/all-MiniLM-L6-v2
---

# AI & Machine Learning Knowledge Assistant

A Retrieval-Augmented Generation (RAG) assistant that answers AI and machine learning
questions using only the documents you ingest.

```
PDF / DOCX / TXT-MD / CSV -> Load -> Chunk + Embed -> ChromaDB -> Retrieval
    -> System prompt (Gemini) -> Banned words -> Gradio app
```

The question is checked against the banned words **before** retrieval, and the answer
is checked **after** the model replies.

## Requirements

- Python 3.12
- A [Gemini API key](https://aistudio.google.com/apikey)
- Internet access for installation, the first download of the embedding model, and Gemini
- Several GB of free disk space is a sensible allowance (PyTorch is large)

## Setup on macOS

Open a terminal in the project folder. If the `ragenv` folder already exists, skip
the first command and keep using it.

```bash
python3.12 -m venv ragenv
source ragenv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

Put your key after `GEMINI_API_KEY=` in `.env`, then run:

```bash
python app.py
```

Open the address shown in the terminal (normally http://127.0.0.1:7860).

## Setup on Windows (PowerShell)

A virtual environment can't be copied between computers, so create `ragenv` on the
Windows machine.

```powershell
py -3.12 -m venv ragenv
.\ragenv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
python app.py
```

If PowerShell blocks activation, run
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned` and activate again.
In Command Prompt, activate with `ragenv\Scripts\activate.bat`.

Put the key only in `.env`. **Never put it in `.env.example`**, which is part of the
submission. The ZIP builder stops if it finds a key in a file it would package.

## Using the app

The interface is called **Cortexa**. The sidebar has five views (an icon rail on
tablets, a menu on phones).

1. **Knowledge Base:** drag in the four files in `sample_docs/` (or your own) and press
   **Ingest documents**. Each file is reported as indexed, skipped, needing attention or
   failed, and indexed files appear in the table. **Remove** deletes a document after
   a confirmation.
2. **AI Chat:** ask a question or pick a suggested one. Suggestions come from your
   documents' headings and terms and are matched locally, without calling Gemini.
3. **Retrieved Sources:** click a citation to open the passage behind the latest answer.
4. **Overview** shows live counts; **Settings** shows the configuration (read-only).

"Questions Asked" counts the current browser session. The Gemini status reflects real
requests only: the app never sends a test request, so it shows "not tested yet" until
your first answer.

| Try | Expected |
|---|---|
| What is overfitting? | Short answer citing `ml_fundamentals.pdf` |
| What is the capital of France? | "I couldn't find the answer in the documents." |
| A question containing a word from `banned_words.txt` | Polite refusal |
| Upload a changed file with the same name, with Replace off | Not stored, with an explanation |
| Ingest the same files again | Each is reported as skipped |

## How it works

| Step | Details |
|---|---|
| Loaders | One each for PDF, DOCX, TXT/MD and CSV. Each piece keeps its file name and page or row number. The DOCX loader reads paragraphs, tables (including nested ones), content controls, headers and footers. CSV files may use commas, semicolons or tabs. |
| Chunking | Target 800 characters with about 120 overlap; a final piece may be up to 1,000. A chunk never crosses a PDF or DOCX page. CSV rows are grouped, with one row of overlap when it fits, and the row range is kept. Very short files or pages give shorter chunks. Dense text is split further to fit the model's 256-token limit. |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2`, run locally on the CPU. |
| Storage | Persistent ChromaDB in `chroma_db/`. The `knowledge_base` collection holds chunks, embeddings and metadata. |
| Duplicates | Detected by a SHA-256 hash of the file content, so a renamed copy is also skipped. |
| Updates | A file with a stored name but different content (ignoring letter case in the name) is refused unless **Replace stored files that have the same name** is switched on. It applies to one upload. If the new content is already stored under another name, switching it on removes the old version. The new version is stored before the old one is deleted, and leftovers from an interrupted write are cleaned up at the next start or ingestion. |
| Retrieval | Top 4 chunks with cosine similarity of at least 0.35. If none qualify, Gemini isn't called. |
| Sentence matching | A second collection, `knowledge_base_units`, holds an embedding for each sentence or CSV row. A chunk's score is its best match among the chunk and those parts. Chunk-only search missed facts that shared a chunk with other topics. |
| Prompt | Answer only from the context, stay short, say "I don't know". Each chunk is sent as a numbered source (`S1`, `S2`, ...) with its file name and location. File names, document text and the question are escaped. |
| Citations | The model cites source ids; the app replaces them with the retrieved file name and page or rows. An answer with no citation, an unknown id, a wrong page or an unretrieved file name is withheld. Any reply beginning "I don't know" is shown as exactly that. |
| Banned words | `banned_words.txt`, one word or phrase per line. The question, the raw reply and the final text with its source names are checked. Matching ignores case, accents, HTML, Markdown, common look-alike letters and digit substitutions, punctuation or spaces between letters, and repeated letters. It matches whole words, so list plurals separately. Files with a blocked name are rejected, and blocked text in the tables is hidden. Edits apply to the next action. If the file is missing, nothing is answered or ingested. |
| Safe display | The interface builds its own HTML and escapes every value from users, documents, file names and the model, so replies and documents can't create images, links or scripts. Replies over 4,000 characters aren't shown. |

## Interface code

| Path | Contents |
|---|---|
| `app.py` | Startup only |
| `ui/layout.py` | Gradio layout and events (kept private, not offered as a public API) |
| `ui/components.py` | HTML for each section |
| `ui/services.py` | Reads from the pipeline: statistics, results, suggestions, status |
| `ui/assets/` | Stylesheet and the small script for navigation, copy and source cards |
| `ui/theme.py` | Gradio theme; styles and script are added to the page head |

Icons are inline SVG in the Lucide style. System fonts are used, so nothing is loaded
from other sites. The stylesheet targets Gradio 6.32.0 markup: if you upgrade Gradio,
check the screens again.

## Settings

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | none | Required for answers |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Change if the model is unavailable to your key |
| `MIN_SIMILARITY` | `0.35` | Retrieval cutoff |
| `CHROMA_DIR` | `chroma_db/` | Database location |

## Tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
python scripts/check_gemini.py   # live check; needs your key and uses your quota
```

The pytest suite replaces Gemini with a stand-in. Only `check_gemini.py` tests real
answers. `python scripts/make_samples.py` regenerates the sample documents.

## Deploy to Hugging Face Spaces

As of November 2026, the
[Spaces documentation](https://huggingface.co/docs/hub/spaces-overview) says Gradio
Spaces need a paid plan to create, except that free personal accounts in good standing
can host up to 2 on **ZeroGPU**. The
[ZeroGPU page](https://huggingface.co/docs/hub/spaces-zerogpu) defines good standing as a
verified email and an account older than 30 days. Check both pages for current rules.

1. Create a Space with the **Gradio** SDK and **ZeroGPU** hardware.
2. In **Settings > Variables and secrets**, add a **Secret** named `GEMINI_API_KEY`.
3. Upload the **contents** of the unzipped submission folder, using the web uploader
   or `hf upload <user>/<space> . --repo-type space`. Upload from the unzipped copy:
   your working folder may contain `.env`, `ragenv/` and `chroma_db/`.
   A plain `git push` may reject the PDF and DOCX unless they're tracked with Git LFS or Xet.
4. Wait for the build, then ingest the sample files and test a question.

The YAML block at the top of this file configures the Space. The app embeds on the CPU.
`app.py` registers an unused `@spaces.GPU` placeholder for ZeroGPU.

## Limitations

- **Word page numbers** come from the page-break markers Word saves, or else from manual
  page breaks and section breaks. Files made by other programs with automatic pagination
  may show everything as page 1. Each distinct header or footer is stored once, with the
  first page of its section. Footnotes, endnotes and comments aren't read.
- **TXT and Markdown** have no pages, so they count as page 1 unless they contain form feeds.
- **Scanned PDFs** need OCR first.
- **CSV files:** the first row is always treated as the header. A file without one can't
  be detected reliably, so its first data row would be used as column names.
- **Citation checks** confirm that a cited chunk was retrieved, not that it supports the
  sentence. Page or row numbers written outside brackets aren't checked. A correct answer
  with badly formatted citations is withheld. A grouped CSV chunk is cited by its row range.
- **Upload limits:** 10 MB per file, 2,000,000 characters of extracted text, and 100 MB for
  an uncompressed Word file. These don't cap the total number of files.
- **One app process** should use a database folder at a time.
- **No access control:** anyone who can open a deployed app can upload files, replace
  or remove documents, and use your Gemini quota. Keep a Space private unless
  you add protection.
- **Similarity cutoff:** 0.35 was chosen using a small set of questions about the sample
  documents, and the gap between relevant and unrelated questions was narrow. A related
  question may pass even when the answer is missing; the system prompt then asks the model
  to say "I don't know". Some valid questions may be rejected. Retest with your own documents.
- **No chat memory:** ask complete questions rather than follow-ups such as "why?".
- **Shared knowledge base:** all users of a deployed app see the same data.
- **Hosted storage** on a Space may be erased on restart. Ingest again, or use persistent
  storage and point `CHROMA_DIR` to it.
- **Privacy:** questions and retrieved text are sent to Google. Google's free-tier terms
  may allow it to use that data, so don't upload anything private or confidential.
- **Banned words** are a word filter, not content moderation. It can't catch every
  disguise, such as misspellings, missing letters, unlisted word forms or other languages,
  and its disguise matching can occasionally block harmless text.

The sample documents are original text written for this project.
