# Product Sync — E-Commerce Catalogue Reconciliation System

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend_API-009688?style=flat-square&logo=fastapi&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas_%2B_OpenPyXL-Excel_Engine-150458?style=flat-square&logo=pandas&logoColor=white)
![RapidFuzz](https://img.shields.io/badge/RapidFuzz-Fuzzy_Matching-F59E0B?style=flat-square)
![Pydantic](https://img.shields.io/badge/Pydantic-Schema_Validation-E92063?style=flat-square&logo=pydantic&logoColor=white)
![React](https://img.shields.io/badge/React_%2B_TypeScript-Frontend-61DAFB?style=flat-square&logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite_%2B_Tailwind-UI_Build-646CFF?style=flat-square&logo=vite&logoColor=white)
![Gemini](https://img.shields.io/badge/Google_Gemini-Structured_JSON-8E75B2?style=flat-square&logo=googlegemini&logoColor=white)

**Product Sync** reconciles incoming supplier/farmer Excel extracts against a master e-commerce product catalogue, validates categories, pack sizes, units, and prices, routes uncertain items for human review, and generates an updated Excel workbook alongside audit reports.

---

## 📑 Table of Contents

1. [Core Mechanisms](#-1-core-mechanisms)
2. [Reconciliation & Branching Workflow](#-2-reconciliation--branching-workflow)
3. [AI Architecture, Batching & Prompts](#-3-ai-architecture-batching--prompts)
4. [Web Application Walkthrough](#-4-web-application-walkthrough)
5. [Quick Start (Clone, Install & Run)](#-5-quick-start-clone-install--run)
6. [Explore: Tuning, Rules & Future Uploads](#-6-explore-tuning-rules--future-uploads)
7. [Known Limitations](#-7-known-limitations)

---

## ⚙️ 1. Core Mechanisms

- **Staged Matching Pipeline:** Runs deterministic checks first (exact → normalized → word-order → saved aliases → RapidFuzz `token_sort_ratio`) and invokes AI semantic matching only on remaining unresolved rows.
- **Hard Variant & Category Gates:** Enforces category-group compatibility (`config/aliases.json`) and unit/pack-size compatibility (`±10%` default tolerance, `kg↔gm`, `ltr↔ml`, Hindi pack terms, and `child_product_name` weight-range fallbacks).
- **Guards Against Silent Mis-Updates:** Routes close ties (`ambiguity_margin = 0.03`), duplicate `item_code` rows, weight-vs-piece unit fallbacks, and mid-confidence matches (`0.65–0.87`) to **Manual Review**.
- **Human-in-the-Loop Controls:** Interactive **Pre-Flight Rules** popup, **Match Review** workspace, and **Product Update Preview** before committing any changes.
- **Cell-Level Workbook Updates & Idempotency:** Uses OpenPyXL to update only `price`, `mrp_price`, and `stock` cells in a copy of the original workbook, while `.sync_ledger.json` records SHA-256 file hashes to prevent duplicate stock increments.

---

## 🔀 2. Reconciliation & Branching Workflow

```mermaid
%%{init: {'flowchart': {'wrappingWidth': 520, 'nodeSpacing': 40, 'rankSpacing': 55}}}%%
flowchart TD
    A["Incoming Farmer Row (Product Name, Category, Pack Size, Unit, Price, MRP)"] --> B["Stage 1: Name Scoring<br/>1. Exact product name match found (1.00)<br/>2. Matched after normalization and symbol stripping (0.98)<br/>3. Matched after word-order sorting (0.97)<br/>4. Matched via saved product aliases (0.94)<br/>5. Fuzzy token_sort_ratio similarity (0.00 to 0.99)"]

    B -->|"Score &lt; 0.65<br/>(No Name Match)"| U1["Unmatched<br/>(No Name Match)"]
    B -->|"Score 0.65 to 0.87<br/>(Needs Review)"| C1["Stage 2 &amp; 3: Check Category Group &amp; Unit/Pack Size"]
    B -->|"Score &gt;= 0.88<br/>(Strong Name Match)"| C2["Stage 2 &amp; 3: Check Category Group &amp; Unit/Pack Size"]

    C1 -->|"Category or Unit Mismatch"| U2["Unmatched<br/>(Blocked at Category / Unit)"]
    C1 -->|"Category &amp; Unit Compatible"| M1["Manual Review<br/>(Low Name Confidence)"]

    C2 -->|"Category Mismatch"| U2
    C2 -->|"Unit / Pack Mismatch (No Fallback)"| U2
    C2 -->|"Weight vs Piece Range Hint Match"| M2["Manual Review<br/>(Fallback Unit)"]
    C2 -->|"Exact or Converted Unit Match"| S4["Stage 4: Final Safety Gates<br/>• Multiple candidates within 0.03 tie margin?<br/>• Duplicate item_code in catalogue?"]

    S4 -->|"Yes (Tie or Duplicate SKU)"| M3["Manual Review<br/>(Select Correct Candidate)"]
    S4 -->|"No (Unique Clear Winner)"| OK["Auto-Matched<br/>(Ready for Update)"]

    U1 -->|"If AI Enabled &amp; Compatible Pool Exists"| AI["Stage 5: AI Semantic Matching<br/>• Sends pre-filtered compatible pool<br/>• Validates JSON with Pydantic + re-checks variant"]
    AI -->|"Validated &amp; Confidence &gt;= 0.90"| OK
    AI -->|"Confidence &lt; 0.90, Requires Review, or Rejected"| M4["Manual Review<br/>(AI Suggestion)"]
    AI -->|"No Semantic Match Found"| U3["Unmatched<br/>(Includes 1-Line AI Note)"]

    style A fill:#E2E8F0,stroke:#475569,color:#0F172A
    style B fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
    style C1 fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
    style C2 fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
    style S4 fill:#E0E7FF,stroke:#4F46E5,color:#1E1B4B
    style AI fill:#EDE9FE,stroke:#7C3AED,color:#2E1065
    style OK fill:#DCFCE7,stroke:#16A34A,color:#14532D
    style M1 fill:#FEF3C7,stroke:#D97706,color:#78350F
    style M2 fill:#FEF3C7,stroke:#D97706,color:#78350F
    style M3 fill:#FEF3C7,stroke:#D97706,color:#78350F
    style M4 fill:#FEF3C7,stroke:#D97706,color:#78350F
    style U1 fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
    style U2 fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
    style U3 fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
```

---

## 🤖 3. AI Architecture, Batching & Prompts

All AI calls use structured JSON output (`responseMimeType: "application/json"`), Pydantic validation, short fixed retries (`2s`, `4s` — max 2 retries), and automatic failover across a 7-day TTL cache of verified Gemini models (`src/model_manager.py`).

| AI Task | Trigger | Execution & Batch Size | Purpose |
| :--- | :--- | :--- | :--- |
| **1. Noise Words & Symbols** | Pre-Flight (`Pre-Flight Rules`) | **Parallel** (`ThreadPoolExecutor`), `40` words/batch (`count >= noise_min_frequency`) | Extracts generic filler/marketing words & separators without touching product identity nouns |
| **2. Category Grouping** | Pre-Flight (`Pre-Flight Rules`) | **Sequential**, up to `10–15` unmapped categories/batch | Maps new categories into saved group keys (or proposes new `snake_case` keys when needed) |
| **3. Semantic Product Matching** | Stage 5 (only when enabled) | **Parallel** (for multi-batch), `ai_batch_size` `3–10` (default `5`) with dynamic `600 // batch_size` candidates/row | Resolves regional/bilingual synonyms (`Kachcha Kela` ↔ `Raw Banana`, `Suran` ↔ `Elephant Foot Yam`) and writes plain-English unmatched notes |

<details>
<summary><strong>View exact AI prompt structures used in <code>src/ai_matcher.py</code></strong></summary>

1. **Noise Words & Symbols Prompt (`suggest_noise_rules`):**
   - Passes `existing_noise_words`, `batch_words` (sorted most-frequent first), `candidate_symbols`, and the batch's `min_count–max_count` frequency range.
   - Instructs the model to return only generic filler/marketing words and separators while excluding real product nouns (`mango`, `apple`, `milk`, `oil`, etc.).
2. **Category Grouping Prompt (`suggest_category_groups`):**
   - Passes `persisted_saved_groups` (marked immutable), `newly_generated_groups_in_session` (accumulated across sequential batches), and the current `unmapped_categories_batch`.
   - Instructs the model to map into existing/session groups first and only create a new `snake_case` group key when necessary.
3. **Semantic Product Matching Prompt (`_build_prompt`):**
   - Passes each unresolved incoming item (`source_product`, `incoming_category`, `incoming_pack`) along with its pre-filtered compatible `candidates` pool (`candidate_id`, `name`, `variant`, `quantity`, `unit`, `category`).
   - Returns `{source_product, suggested_match, candidate_id, confidence, reason, requires_review}`. Every suggested match is re-validated deterministically by `check_variant_compatibility` before updating.

</details>

---

## 🖥️ 4. Web Application Walkthrough

### Step 2 — Preview & Validate
Inspect dataset summaries (unique SKUs, categories, units, total packs), override auto-detected column mappings in a modal popup, toggle AI semantic matching, or run **Pre-Flight Rules**.

![Preview and Validate](docs/screenshots/01_preview_validate.png)

### Pre-Flight Rules Review Popup
Review AI-suggested noise words (grouped by frequency batch) and category mappings (with live merged preview and editable group assignments) before saving to `config/aliases.json`.

![Pre-Flight Rules Popup](docs/screenshots/02_preflight_popup.png)

### Step 4 — Reconciliation Results
Filter across **All Incoming**, **Auto-Matched**, **Manual Review**, **Unmatched**, and **Invalid / Conflict** inside a scrollable table with per-stage check indicators (`Name Check`, `Category Check`, `Unit & Pack Check`, `Stock / Gate`) and AI notes on unmatched rows.

![Reconciliation Results](docs/screenshots/03_reconciliation_results.png)

### Match Review (Master–Detail Workspace)
Select uncertain items from the queue on the left, compare incoming vs. suggested catalogue details side by side on the right, inspect candidate alternatives, and **Approve**, **Approve & Save Alias**, or **Mark Unmatched**.

![Match Review](docs/screenshots/04_match_review.png)

### Product Update Preview
Verify exact before-and-after **Sale Price**, **MRP**, and **Stock** increments before writing the updated Excel workbook and reports.

![Product Update Preview](docs/screenshots/05_update_preview.png)

### Settings — API & Model Engine and Matching Thresholds
Configure and verify your Gemini API key, inspect the cached failover model queue and cumulative API call counters, and tune matching, variant, and AI batching thresholds.

![Settings API Engine](docs/screenshots/06_settings_api_engine.png)

![Settings Matching Thresholds](docs/screenshots/07_settings_thresholds.png)

---

## 🚀 5. Quick Start (Clone, Install & Run)

### Prerequisites
- **Python 3.11+**
- **Node.js 18+** & **npm**

### 1. Clone & Configure Environment
```bash
git clone https://github.com/Venukumar975/Product-Sync.git
cd Product-Sync
cp .env.example .env
```
Add your Gemini key in `.env` (or configure it later in the **Settings** tab of the web app):
```env
AI_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key_here
AI_MODEL=auto
```

### 2. Install & Run Backend (FastAPI)
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn api.server:app --host 127.0.0.1 --port 8000
```

### 3. Install & Run Frontend (React + Vite)
Open a second terminal:
```bash
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```
Open **`http://127.0.0.1:5173/`** in your browser.

### 4. CLI Execution (Optional, Headless)
```bash
python main.py --products "Product Details XL.xls" --farmer "Farmer Extract XL.xls" --output output/
```

### 5. Run Tests
```bash
pytest -v
```

---

## 🧭 6. Explore: Tuning, Rules & Future Uploads

Product Sync separates **matching code** from **thresholds and business rules**, so operations teams can tune behavior for new suppliers without editing Python code:

- **Tunable Behavior in Settings (`Matching Thresholds`):**
  - Raise **Auto-Match Threshold** (`0.88` → `0.95`) for stricter automatic updates, or adjust **Manual Review Threshold** (`0.65`) and **Ambiguity Tie Margin** (`0.03`) to control when close candidates pause for human selection.
  - Adjust **Pack Size Tolerance Ratio** (`0.10` = ±10%, or `0` for strict equality), **Stock Unit Convention** (`pack_count` vs `base_unit`), **AI Auto-Approve Confidence** (`0.90`), **AI Batch Size** (`3–10`, scaling candidate pool size dynamically), and **Noise Word Min Frequency** (`3`).
- **Reusable Rule Sets (`config/aliases.json` & Rules & JSONs):**
  - **Noise Words & Strip Symbols:** New supplier marketing tags and punctuation are filtered cleanly in Stage 1.
  - **Category Groups:** New incoming category names (e.g., `Orchard Fruits` vs `Veggies & Fruits`) can be grouped via **Pre-Flight Rules** and reviewed before saving.
  - **Product Aliases:** Regional/bilingual matches discovered by **Stage 5 AI** can be saved via **Review & Save AI Aliases** (or **Approve & Save Alias** in Match Review), turning future runs into deterministic Stage 1 matches without repeating AI calls.

---

## ⚠️ 7. Known Limitations

- **Per-call candidate pool cap:** Each unmatched row's AI candidate list is capped at `600 // ai_batch_size` (default `120` rows). If a single category + pack size exceeds that count, rows beyond the cap are not seen by AI.
- **Unmapped category blocking:** If an incoming workbook introduces a brand-new category name not yet saved in `config/aliases.json`, running **Pre-Flight Rules** first is needed so Stage 2 does not block it before matching.
- **Self-reported AI confidence:** The `0.90` `AI Auto-Approve Confidence` threshold uses the LLM's structured output score rather than calibrated token probabilities, which is why deterministic category, pack-size, and SKU checks always run afterward.
- **In-memory active sessions:** Uploaded session state in `api/server.py` is stored in memory; restarting `uvicorn` clears active unsaved sessions (though committed outputs and `.sync_ledger.json` persist on disk).
