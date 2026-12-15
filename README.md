# Perfume Advisor

A Persian-language Streamlit application that recommends perfumes from a PostgreSQL catalog. It combines multilingual sentence embeddings with fragrance-note matching, price filters, and side-by-side comparisons.

## What it does

| Workflow | How to use it | How results are ranked |
| --- | --- | --- |
| Budget-aware recommendations | Describe a scent, season, occasion, or style. Enter a ceiling in the description or use the slider. | Ranks semantic matches using note matches and how close the price is to 85% of the budget. A PostgreSQL price query fills unused result slots when possible. |
| Compare similar perfumes | Search by name and select a reference from the catalog. | Combines semantic proximity with notes and accords shared with the reference. Cards show the two profiles and a heuristic similarity percentage. |
| Search by scent description | Describe notes, accords, or the general feel of a fragrance. | Retrieves semantically similar perfumes and prioritizes candidates with recognized requested notes. This UI has no budget control. |
| Guided consultation | Answer five questions about wearer, occasion, season, scent preference, and budget. Choose a result count after reviewing the summary. | Converts the answers into a search description and runs the budget-aware recommender. Buttons and recognized short free-text answers drive the conversation. |

Prices are displayed in Iranian tomans and volumes in milliliters. Result cards include product links using the configured storefront base URL.

## Architecture

```mermaid
flowchart LR
    UI["Streamlit · app.py"] --> Engine["Query expansion and ranking · perfume_engine.py"]
    UI --> DB["Read-only catalog adapter · db.py"]
    DB --> PG[("PostgreSQL")]
    Engine --> DB
    DB --> Docs["Catalog documents · one SKU per perfume"]
    Docs --> Encoder["Local multilingual SentenceTransformer"]
    Engine --> Encoder
    Encoder --> Index["FAISS · flat squared L2 search"]
    Index --> Engine
    Index -. optional local snapshot .-> Cache[".cache/faiss/catalog-v1.npz"]
```

1. **Read the catalog.** The app reads published, non-deleted perfumes, volumes, prices, notes, and accords. Valid, positive discounts within their configured date window take precedence over the listed price. The index represents each perfume with one positively priced SKU. It prefers a volume of at least 30 mL, then the largest bottle, then the lower price for the same volume.
2. **Embed the documents.** Each document combines the name, descriptions, notes, accords, volume, and effective price. Hugging Face's multilingual MiniLM SentenceTransformer encodes these documents on the app host. Embeddings are normalized and stored in a CPU FAISS flat index. The app can reuse a local snapshot containing vectors and document metadata.
3. **Retrieve candidates.** The engine expands phrases using Persian and English scent vocabulary, recognizes notes using aliases and catalog names, and embeds the resulting query with the same model. FAISS returns a bounded set of candidates by squared Euclidean distance.
4. **Rerank and display.** The engine converts distance to a proximity score, then applies the workflow's note and accord signals, price filters, or price-fit score. Reference comparisons use Jaccard overlap of normalized note and accord labels. Explanations and chat replies use templates and rules. The app requires no hosted chat model or AI API key.

## Installation

The dependency set was checked on Windows x64 with Python 3.14.2. Use a virtual environment and a development PostgreSQL catalog you are authorized to use.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

In PowerShell, activate with `.\.venv\Scripts\Activate.ps1` and copy the template with `Copy-Item .env.example .env`.

The model files must already be cached on the host for offline startup. A first run with an uncached model can download them from Hugging Face. The UI also references a Google Fonts stylesheet loaded by the browser.

## Configuration

Fill in `.env` using [the example](.env.example). Use a read-only PostgreSQL role with SELECT access to the relevant catalog tables. Keep local credentials, catalog exports, and generated indexes outside version control.

| Setting | Purpose |
| --- | --- |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Development PostgreSQL connection. All five values are required. |
| `DB_TABLE` | Perfume table name, optionally qualified as `schema.table`. Other table names are fixed and resolved using the PostgreSQL search path. |
| `DB_SSLMODE` | PostgreSQL TLS mode. The example uses `verify-full`, which requires a trusted server certificate matching the hostname. The code defaults to `prefer` when this setting is absent. |
| `SITE_BASE_URL` | Base URL for appending catalog product slugs. Set this to your development storefront. |
| `EMBEDDING_BACKEND` | Supported backend is `local`. |
| `LOCAL_EMBEDDING_MODEL` | Defaults to `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`. |
| `EMBEDDING_DEVICE`, `EMBEDDING_BATCH_SIZE` | Defaults are `auto` and `24`. Automatic selection uses CUDA when available and CPU otherwise. |
| `MIN_PERFUMES` | Default result count for engine callers that omit a limit. The Streamlit workflows use the count chosen in the UI. |
| `USE_LOCAL_CACHE`, `REBUILD_VECTORS` | Cache reuse is enabled by default. To refresh after a catalog or pricing change, set `REBUILD_VECTORS=true` before restarting. Reset it afterward to reuse the new snapshot on later restarts. |

### PostgreSQL schema contract

The project expects an existing catalog schema. It contains no migration or catalog export. The table names and columns below describe the read queries in [db.py](db.py).

| Table | Columns read or used in filters |
| --- | --- |
| Configured perfume table | `id`, `name`, `short_description`, `description`, `slug`, `status`, `deleted_at` |
| `shop_perfumevolume` | `perfume_id`, `volume_id`, `price`, `discount_price`, `discount_start_at`, `discount_end_at`, `deleted_at` |
| `shop_volume` | `id`, `value_ml`, `deleted_at` |
| `shop_perfumenote` and `shop_note` | Association uses `perfume_id`, `note_id`, `note_type`, `deleted_at`. Note records use `id`, `name`, `deleted_at`. |
| `shop_perfumeaccord` and `shop_accord` | Association uses `perfume_id`, `accord_id`, `percentage`, `deleted_at`. Accord records use `id`, `name`, `deleted_at`. |

Use the status value `published` for visible perfumes and store prices in tomans. The note query sorts recognized note types in `top`, `middle`, `base` order.

## Usage

```bash
python -m streamlit run app.py
```

For the budget-aware workflow, try `عطر خنک و مرکباتی برای تابستان تا ۸ میلیون تومان` (a cool, citrusy summer fragrance up to 8 million tomans). Open the comparison workflow to choose a reference from your own catalog, or use the guided consultation for an interactive walkthrough.

The application loads `.cache/faiss/catalog-v1.npz` with pickle disabled. It rebuilds from the configured database if the NPZ is missing or invalid, even if a legacy cache is present. The cache includes catalog descriptions, product links, and prices, so keep it private.

### One-time migration of a local FAISS cache

Use the migration for the `index.faiss` and `index.pkl` pair you generated locally. A malicious pickle can execute code with your account's permissions during deserialization. The converter limits which classes can be loaded and requires explicit approval. Approve only files whose origin and integrity you trust.

From the project directory, specify the model originally used to build the legacy cache. The example uses the project's default model. The same model must be configured locally and its files must already be available offline.

```powershell
python migrate_faiss_cache.py --source-model sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 --approve-legacy-pickle
```

The legacy files contain no model identifier. The converter checks the declared model against local configuration and compares sampled document embeddings against the original vectors. It verifies every document, document ID, row mapping, and float32 vector through the application loader before publishing the NPZ. It preserves both legacy files, refuses to overwrite an existing NPZ, and runs without a database connection. Set `USE_LOCAL_CACHE=true` and `REBUILD_VECTORS=false` to reuse the NPZ on restart. Live catalog features may still query PostgreSQL.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests use synthetic documents and embeddings, mocked PostgreSQL reads, a real FAISS index, and Streamlit's app test runner. They cover budget parsing, note-aware ranking, the price fallback, reference similarity, cache loading, database retry behavior, and guided-chat budgets. Production data and model downloads are unnecessary for the test suite.

## Limitations

- The app requires a compatible PostgreSQL catalog for normal use. There is no bundled standalone catalog or hosted demo.
- Ranking is heuristic. The similarity percentage is a display score derived from the blended similarity and has no calibration against user judgments. Exact note requests act as ranking preferences.
- The index holds one SKU per perfume, and budget filtering happens after bounded retrieval. A smaller in-budget bottle or a lower-ranked match can be missed. Price-only fallback results can have a weaker scent match.
- Cached prices and profiles can become stale, including after a discount expires. Rebuild the index to refresh the snapshot. Reference comparisons refresh available profiles for display after ranking.
- The chat interface follows a fixed questionnaire. It accepts known options and keyword patterns, with coverage depending on the phrasing. The interface is currently Persian.
- FAISS integration currently uses `langchain-community`, which its maintainers have archived. [Maintainer announcement](https://github.com/langchain-ai/langchain-community/issues/674)
