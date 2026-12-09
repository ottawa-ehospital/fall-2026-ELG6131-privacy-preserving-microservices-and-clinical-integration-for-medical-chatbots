# Group 7 / Project 12 — V4 Expanded MedlinePlus RAG

Synthetic classroom demonstration, NOT a clinical product. This release retains  authorization/consent chain, privacy filtering, Mock/Groq engines, technical/LLM validation, one bounded semantic revision, and PostgreSQL audit support. It adds a **local import of the official English MedlinePlus health-topic catalog**, topic/alias matching and safe educational intent routing.

## Windows / Docker Desktop / VS Code PowerShell

1. In the directory: `docker compose down` (without `-v` to retain its audit volume).
2. Open the  directory in VS Code. Start Docker Desktop. Set your Groq key in that same PowerShell session:

```powershell
$env:GROQ_API_KEY = Read-Host "Enter Groq API Key"
```


3. Download and import official data (one-time; requires internet):

```powershell
docker compose run --build --rm kb-import
```

If download fails: open https://medlineplus.gov/xml.html, download the newest **MedlinePlus Compressed Health Topic XML** (not the group XML), save it as `data/medlineplus.zip` under this project, then run:

```powershell
docker compose run --rm kb-import python import_medlineplus.py --file /app/data/medlineplus.zip
```

Alternatively save the uncompressed official XML as `data/medlineplus.xml` and replace the file name in that command. Only use official source files, not arbitrary third-party XML. The importer is not a live web search; no user queries are sent to the source website. Health-topic summaries are from MedlinePlus.gov (U.S. National Library of Medicine); see https://medlineplus.gov/about/using/usingcontent/. The importer does not crawl external linked articles, copyrighted drug monographs, encyclopedias, or images. NLM does not endorse this project.

4. Start the normal seven containers:

```powershell
docker compose up --build -d
docker compose ps
```

Open http://127.0.0.1:8100/ and hard-refresh (Ctrl+F5). Confirm the **MedlinePlus catalog** count above the form is nonzero. If you import/refresh after containers are running, restart `gateway retrieval generation validation` to reload the catalog (`docker compose restart gateway retrieval generation validation`). This project uses a separate Compose audit volume from V3. Existing V3 records stay in that older volume.

## Demonstration

Choose Groq + General education. Type `skin cancer?`, `What are the symptoms of asthma?`, or `What causes skin cancer?`. The local catalog matches trusted titles/synonyms and picks up to four chunks. General educational questions are converted to one of five fixed intents (overview, symptoms, causes/risk factors, comparison, prevention) plus trusted topic titles. Raw user text never leaves the local workflow. Exact original teaching examples still use the curated 8-topic data for backward-compatible demos. Inspect `Cloud question` and `Retrieved evidence`. For questions where the source is incomplete, the model should state limitations; a reply may still be withheld by rules or LLM validation. No automatic mock fallback. General education does not contact the hospital. Clinical mode retains synthetic patient fixtures and only the allowlisted fever observation. The UI still uses `HTTP 422 insufficient_evidence` for unmatched topics, intentionally; personal diagnosis/treatment requests are not supported. English title/alias lexical matching is not a semantic search engine; misspellings, complex multi-part questions, and topics missing from the catalog may not match. It does not support arbitrary medical advice or free-form cloud prompts.

## Tests

`python -m unittest test_llm test_retry test_broad_kb -v` runs offline tests with mocked model responses and a small synthetic XML fixture. `python test_demo.py` runs live HTTP checks against a running server; `python test_demo.py --groq` includes live model calls (requires key and host Python/httpx). Use `docker compose exec gateway python -c "import knowledge; print(knowledge.info())"` to verify imported corpus counts without exposing secrets. The test results packaged here distinguish offline tests from actual host/online testing. Full corpus import, real Groq responses for new topics, Docker/PostgreSQL execution, and clinical accuracy still require verification. No clinical deployment is claimed.
