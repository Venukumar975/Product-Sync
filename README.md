# Product Sync — Intelligent E-commerce Catalogue Synchronization

An auditable, reusable Python CLI application for synchronizing a master e-commerce Product Catalogue Excel workbook with incoming Farmer/Supplier Extract workbooks.

## 1. Problem Statement

Operations teams receive supplier delivery extracts containing updated Sale Price, MRP, and Delivered Quantity, often with naming variations, bilingual labels, or different unit representations. **Product Sync** matches incoming rows against the master catalogue using staged deterministic, variant-aware, and AI-assisted matching, validates business constraints, applies formatting-preserving updates to a copy of the catalogue, and generates a multi-sheet reconciliation report.

## 2. Architecture & Stage-Wise Matching Workflow

### Stage-Wise Decision & Branching Flow

Every incoming row from the Farmer Extract (`Product name`, `Product Category`, `Pack Size`, `Unit`) passes through the following deterministic and AI-assisted stages:

```mermaid
flowchart TD
    Start(["Incoming Farmer Row"]) --> S1

    subgraph Pipeline["Deterministic & Variant Pipeline"]
        S1["Stage 1: Name Score<br/>Exact (1.00) · Normalized (0.98)<br/>Word-Order (0.97) · Alias (0.94)<br/>Fuzzy token_sort_ratio (0.00–0.99)"]
        S2["Stage 2: Category Check<br/>Farmer vs Catalogue Group"]
        S3["Stage 3: Unit & Pack Size<br/>kg -> gm · ltr -> ml (±10%)"]
        S4{"Stage 4: Safety Gates<br/>Unique item_code?<br/>Single winner (no 0.03 tie)?<br/>Score >= 0.88?"}
    end

    S1 -- "Score < 0.65" --> Leftover
    S1 -- "Score >= 0.65" --> S2

    S2 -- "Incompatible" --> Leftover
    S2 -- "Compatible" --> S3

    S3 -- "Size / Unit Mismatch" --> Leftover
    S3 -- "kg vs Piece<br/>(child_product_name hint)" --> MR
    S3 -- "Unit & Size Match" --> S4

    S4 -- "Yes (All Pass)" --> AM(["AUTO-MATCHED"])
    S4 -- "No (0.65–0.87, Tie,<br/>or Duplicate SKU)" --> MR(["MANUAL REVIEW"])

    Leftover{"Any compatible<br/>candidate left?"}
    Leftover -- "No + AI Off" --> UN(["UNMATCHED"])
    Leftover -- "No + AI On" --> S5

    subgraph AIStage["Stage 5: AI Semantic Fallback"]
        S5["Batched Gemini / OpenAI<br/>+ Independent Re-Validation"]
    end

    S5 -- "No Match (null)" --> UN
    S5 -- "Low Conf / Fails Check / Error" --> MR
    S5 -- "Valid + Conf >= 0.90" --> AM

    style AM fill:#d8f3dc,stroke:#1b4332,color:#1b4332,stroke-width:2px
    style MR fill:#fef3c7,stroke:#d97706,color:#92400e,stroke-width:2px
    style UN fill:#fee2e2,stroke:#dc2626,color:#991b1b,stroke-width:2px
```

### Component Summary

1. **Workbook Ingestion & Validation ([`src/excel_reader.py`](src/excel_reader.py)):**
   - Detects OOXML format by magic bytes (safely handling `.xlsx` workbooks saved with `.xls` extensions).
   - Validates sheets, required columns, numeric fields, missing product names, and duplicate keys.
2. **Staged Matching Engine ([`src/matcher.py`](src/matcher.py), [`src/normalizer.py`](src/normalizer.py), [`src/variant_resolver.py`](src/variant_resolver.py)):**
   - **Stage 1 (Name Scoring):** Exact (`1.00`), 1-pass normalized + `/` bilingual split (`0.98`), word-order invariant (`0.97`), configurable aliases in `config/aliases.json` (`0.94`), and RapidFuzz `token_sort_ratio` (`0.00–0.99`).
   - **Stage 2 (Category Gate):** Hard check against `compatible_category_groups` in `config/aliases.json` (pass or reject; no manual review).
   - **Stage 3 (Unit & Pack Size Gate):** Metric conversion (`kg → gm`, `ltr → ml`) with `±10%` tolerance, plus `child_product_name` weight-hint fallback (`kg` vs `Piece` → `Manual Review`).
   - **Stage 4 (Safety Gates):** Blocks auto-match on duplicate `item_code`, multi-candidate ties within `0.03`, or scores `0.65–0.87` (routing to `Manual Review`).
   - **Stage 5 (AI-Assisted Semantic Matching, [`src/ai_matcher.py`](src/ai_matcher.py), [`src/model_manager.py`](src/model_manager.py)):** Batches only unresolved leftovers to Gemini/OpenAI with self-healing model discovery, 7-day TTL cache, `404`/`429` failover, Pydantic-validated JSON output, and independent constraint re-verification.
3. **Validation & Safe Updating ([`src/validator.py`](src/validator.py), [`src/catalogue_updater.py`](src/catalogue_updater.py)):**
   - Blocks `Sale Price > MRP`, inconsistent pack counts, and conflicting duplicate supplier rows.
   - Aggregates consistent duplicate deliveries for the same SKU.
   - Modifies only target cells in a copy of the workbook using `openpyxl` + atomic temp-file writes, preserving unrelated columns and formatting.
   - Enforces **idempotency** via SHA-256 file hashes in `.sync_ledger.json` so repeated runs do not double-increment stock.
4. **Reporting & Web UI ([`src/report_generator.py`](src/report_generator.py), [`api/server.py`](api/server.py), `frontend/`):**
   - Produces `reconciliation_report.xlsx` with 6 worksheets (`Execution Summary`, `Automatically Matched`, `AI-Assisted Matches`, `Manual Review Required`, `Unmatched Products`, `Invalid & Inconsistent`).
   - Provides a FastAPI + React/TypeScript operations dashboard for upload, preview, manual match review, before/after update preview, and downloads.

## 3. Technology Stack

- **Python 3.11+**
- **OpenPyXL** & **Pandas**
- **RapidFuzz**
- **Pydantic**
- **HTTPX** (provider-agnostic AI REST adapters)
- **Pytest**
- **python-dotenv**

## 4. Stock-Unit Assumptions

- Master catalogue `stock` represents **sellable pack count** (`STOCK_UNIT_CONVENTION=pack_count`).
- For example, `2.0 kg` delivered in `0.25 kg` (`250 gm`) packs increments catalogue `stock` by `Count of Pack` = `8`.
- Configurable via `--stock-convention base_unit` or `.env`.

## 5. Installation & Configuration

```bash
pip install -r requirements.txt
cp .env.example .env
```

Environment variables (`.env`):
- `AI_PROVIDER`: `gemini` or `openai`
- `AI_MODEL`: e.g., `gemini-2.5-flash` or `gpt-4o-mini`
- `GEMINI_API_KEY` / `OPENAI_API_KEY`: API credential (never committed or logged)
- `MATCH_AUTO_THRESHOLD`: Default `0.88`
- `MATCH_REVIEW_THRESHOLD`: Default `0.65`
- `STOCK_UNIT_CONVENTION`: `pack_count` (default) or `base_unit`

## 6. Execution

```bash
python main.py --products "C:\path\to\Product Details XL.xls" --farmer "C:\path\to\Farmer Extract XL.xls" --output output/
```

Useful flags:
- `--no-ai`: Run deterministic & fuzzy matching only without calling an AI provider.
- `--force`: Re-apply updates even if the exact input files were already processed.
- `--stock-convention pack_count|base_unit`: Override stock increment convention.

## 7. Output Files

- `<output>/<catalogue_stem>_updated.xlsx`: Updated copy of the catalogue with unrelated columns and formatting preserved.
- `<output>/reconciliation_report.xlsx`: 6-tab audit and manual-review workbook.
- `<output>/.sync_ledger.json`: SHA-256 run history used for idempotency.

## 8. Running Tests

```bash
pytest -v
```

All unit and integration tests run offline using mocked AI responses.

## 9. Known Limitations

- Legacy binary BIFF8 `.xls` files (non-OOXML) are not supported without converting to `.xlsx` or adding `xlrd`.
- New unmatched products are reported in `Unmatched Products` rather than auto-inserted into the master catalogue (by design, to prevent unreviewed SKU creation).
- Duplicate `item_code` entries in the master catalogue are routed to `Manual Review Required` rather than auto-updated.
