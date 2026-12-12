"""FastAPI server exposing the Product Sync reconciliation pipeline."""

from __future__ import annotations

import csv
import inspect
import io
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from config.settings import (
    AppSettings,
    CatalogueColumnMapping,
    FarmerColumnMapping,
    MatchingSettings,
)
from src.ai_matcher import (
    AIMatchRunSummary,
    CategoryGroupSuggestionResult,
    DisabledAIMatcher,
    NoiseRuleSuggestion,
    create_ai_matcher_from_env,
)
from src.catalogue_updater import SyncLedger, apply_catalogue_updates
from src.config_manager import (
    CumulativeUsageStore,
    DEFAULT_ALIASES_PATH,
    DEFAULT_USAGE_PATH,
    extract_candidate_noise_tokens_with_counts,
    extract_unmapped_categories,
    save_rules_config,
)
from src.excel_reader import load_catalogue_workbook, load_farmer_workbook
from src.exceptions import ProductSyncError
from src.matcher import ProductMatcher
from src.model_manager import (
    CACHE_TTL_SECONDS,
    clear_model_cache,
    get_cached_models_entry,
    init_model_engine,
    test_gemini_api_key,
)
from src.models import (
    CatalogueProduct,
    DataQualityIssue,
    FarmerExtractRow,
    MatchResult,
    ReconciliationPlan,
    UpdateExecutionResult,
)
from src.normalizer import load_aliases_config, normalize_product_name
from src.report_generator import generate_reconciliation_report
from src.validator import build_reconciliation_plan

logger = logging.getLogger(__name__)

OUTPUT_ROOT = Path(os.getenv("PRODUCT_SYNC_OUTPUT_DIR", "output"))
SESSIONS_DIR = OUTPUT_ROOT / "sessions"
LEDGER_PATH = OUTPUT_ROOT / ".sync_ledger.json"

app = FastAPI(title="Product Sync API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class StageState(BaseModel):
    key: str
    label: str
    status: Literal["pending", "in_progress", "completed", "failed"] = "pending"
    detail: str = ""


class SyncSessionState(BaseModel):
    session_id: str
    created_at: str
    catalogue_filename: str
    farmer_filename: str
    catalogue_path: str
    farmer_path: str
    catalogue_columns: list[str]
    farmer_columns: list[str]
    catalogue_total_rows: int
    farmer_total_rows: int
    catalogue_sample_rows: list[dict[str, Any]]
    farmer_sample_rows: list[dict[str, Any]]
    catalogue_summary: dict[str, Any] = Field(default_factory=dict)
    farmer_summary: dict[str, Any] = Field(default_factory=dict)
    catalogue_issues: list[DataQualityIssue]
    farmer_issues: list[DataQualityIssue]
    catalogue_mapping: CatalogueColumnMapping
    farmer_mapping: FarmerColumnMapping
    status: Literal["uploaded", "running", "ready_for_review", "committed", "failed"] = "uploaded"
    stages: list[StageState] = Field(default_factory=list)
    matches: list[MatchResult] = Field(default_factory=list)
    plan: ReconciliationPlan | None = None
    execution: UpdateExecutionResult | None = None
    report_path: str | None = None
    error_message: str | None = None
    preflight_unmapped_categories: list[str] = Field(default_factory=list)
    preflight_candidate_words: list[str] = Field(default_factory=list)
    preflight_candidate_symbols: list[str] = Field(default_factory=list)
    preflight_word_counts: dict[str, int] = Field(default_factory=dict)
    session_api_calls: dict[str, int] = Field(
        default_factory=lambda: {
            "noise_rules": 0,
            "category_groups": 0,
            "product_aliases": 0,
            "product_matching": 0,
        }
    )
    ai_batch_summary: AIMatchRunSummary | None = None


class RulesConfigPayload(BaseModel):
    noise_words: list[str] = Field(default_factory=list)
    strip_symbols: list[str] = Field(default_factory=list)
    compatible_category_groups: dict[str, list[str]] = Field(default_factory=dict)
    product_aliases: dict[str, list[str]] = Field(default_factory=dict)


class AddAliasPayload(BaseModel):
    canonical_name: str
    alias_name: str


class PreflightSuggestRequest(BaseModel):
    target: Literal["noise_rules", "category_groups", "both"] = "both"


class PreflightSuggestResponse(BaseModel):
    noise_suggestion: NoiseRuleSuggestion | None = None
    category_suggestion: CategoryGroupSuggestionResult | None = None
    session_api_calls: dict[str, int]
    cumulative_api_calls: dict[str, int]


class RunMatchingRequest(BaseModel):
    use_ai: bool = False
    auto_threshold: float | None = None
    review_threshold: float | None = None
    stock_unit_convention: Literal["pack_count", "base_unit"] | None = None
    catalogue_mapping: CatalogueColumnMapping | None = None
    farmer_mapping: FarmerColumnMapping | None = None


class ReviewActionRequest(BaseModel):
    farmer_excel_row: int
    action: Literal["approve", "reject", "select_candidate", "mark_unmatched"]
    selected_item_code: str | None = None
    note: str = ""


class CommitRequest(BaseModel):
    force: bool = False


class SettingsUpdateRequest(BaseModel):
    auto_match_threshold: float = Field(ge=0.0, le=1.0)
    review_threshold: float = Field(ge=0.0, le=1.0)
    ai_auto_approve_threshold: float = Field(ge=0.0, le=1.0)
    size_tolerance_ratio: float = Field(default=0.10, ge=0.0, le=0.5)
    ambiguity_margin: float = Field(default=0.03, ge=0.0, le=0.25)
    noise_min_frequency: int = Field(default=3, ge=1, le=50)
    ai_batch_size: int = Field(default=5, ge=3, le=10)
    stock_unit_convention: Literal["pack_count", "base_unit"]


class ApiKeyRequest(BaseModel):
    api_key: str


_ENV_PATH = Path(".env")
_MODEL_CACHE_PATH = OUTPUT_ROOT / ".model_cache.json"
_ALIASES_PATH = DEFAULT_ALIASES_PATH
_USAGE_PATH = DEFAULT_USAGE_PATH


def _mask_key(key: str) -> str:
    clean = key.strip()
    if not clean:
        return ""
    if len(clean) <= 10:
        return "•" * len(clean)
    return f"{clean[:6]}••••{clean[-4:]}"


def _update_env_var(name: str, value: str) -> None:
    lines: list[str] = []
    if _ENV_PATH.exists():
        lines = _ENV_PATH.read_text(encoding="utf-8").splitlines()
    updated = False
    new_lines: list[str] = []
    for line in lines:
        if line.startswith(f"{name}="):
            if value:
                new_lines.append(f"{name}={value}")
            updated = True
        else:
            new_lines.append(line)
    if not updated and value:
        new_lines.append(f"{name}={value}")
    _ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    if value:
        os.environ[name] = value
    else:
        os.environ.pop(name, None)


_SESSIONS: dict[str, SyncSessionState] = {}
_CATALOGUE_CACHE: dict[str, list[CatalogueProduct]] = {}
_FARMER_CACHE: dict[str, list[FarmerExtractRow]] = {}
_RUNTIME_SETTINGS = AppSettings()


def _default_stages() -> list[StageState]:
    return [
        StageState(key="normalize", label="Data normalization", status="pending"),
        StageState(key="deterministic", label="Exact and alias matching", status="pending"),
        StageState(key="fuzzy", label="Fuzzy matching", status="pending"),
        StageState(key="ai", label="AI-assisted matching", status="pending"),
        StageState(key="validate", label="Validation & reconciliation", status="pending"),
    ]


def _get_session(session_id: str) -> SyncSessionState:
    session = _SESSIONS.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
    return session


def _write_csv_report(path: Path, headers: list[str], rows: list[list[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerows(rows)


@app.get("/api/health")
def health() -> dict[str, Any]:
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    ai_configured = bool(gemini_key or openai_key)
    active_model: str | None = None
    cached_count = 0
    if gemini_key:
        cached, _ = get_cached_models_entry(gemini_key, _MODEL_CACHE_PATH)
        cached_count = len(cached)
        active_model = cached[0] if cached else os.getenv("AI_MODEL", "auto")
    elif openai_key:
        active_model = os.getenv("AI_MODEL", "gpt-4o-mini")
    return {
        "status": "ok",
        "ai_provider": os.getenv("AI_PROVIDER", "gemini") if ai_configured else "disabled",
        "ai_configured": ai_configured,
        "active_model": active_model,
        "cached_models_count": cached_count,
    }


@app.get("/api/overview")
def get_overview() -> dict[str, Any]:
    ledger = SyncLedger(LEDGER_PATH)
    entries = ledger._load() if LEDGER_PATH.exists() else []
    latest = entries[-1] if entries else None

    return {
        "has_history": bool(entries),
        "latest_run": latest,
        "recent_runs": list(reversed(entries[-10:])),
        "total_runs": len(entries),
    }


@app.get("/api/history")
def get_history() -> dict[str, Any]:
    ledger = SyncLedger(LEDGER_PATH)
    entries = ledger._load() if LEDGER_PATH.exists() else []
    return {"runs": list(reversed(entries))}


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    cached_models, cache_ts = (
        get_cached_models_entry(gemini_key, _MODEL_CACHE_PATH) if gemini_key else ([], None)
    )
    active_model = cached_models[0] if cached_models else (
        os.getenv("AI_MODEL", "auto") if gemini_key else None
    )
    expires_at = (
        datetime.fromtimestamp(cache_ts + CACHE_TTL_SECONDS, tz=timezone.utc).isoformat()
        if cache_ts
        else None
    )
    return {
        "auto_match_threshold": _RUNTIME_SETTINGS.matching.auto_match_threshold,
        "review_threshold": _RUNTIME_SETTINGS.matching.review_threshold,
        "ai_auto_approve_threshold": _RUNTIME_SETTINGS.matching.ai_auto_approve_threshold,
        "size_tolerance_ratio": _RUNTIME_SETTINGS.matching.size_tolerance_ratio,
        "ambiguity_margin": _RUNTIME_SETTINGS.matching.ambiguity_margin,
        "noise_min_frequency": _RUNTIME_SETTINGS.matching.noise_min_frequency,
        "ai_batch_size": _RUNTIME_SETTINGS.matching.ai_batch_size,
        "stock_unit_convention": _RUNTIME_SETTINGS.stock_unit_convention,
        "ai_provider": os.getenv("AI_PROVIDER", "gemini"),
        "ai_model": active_model or os.getenv("AI_MODEL", "auto"),
        "active_model": active_model,
        "cached_models": cached_models,
        "cache_expires_at": expires_at,
        "masked_api_key": _mask_key(gemini_key),
        "ai_configured": bool(gemini_key or os.getenv("OPENAI_API_KEY")),
    }


@app.post("/api/settings/api-key")
def save_and_verify_api_key(payload: ApiKeyRequest) -> dict[str, Any]:
    clean_key = payload.api_key.strip()
    try:
        test_gemini_api_key(clean_key)
        models = init_model_engine(clean_key, cache_path=_MODEL_CACHE_PATH, force_refresh=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _update_env_var("AI_PROVIDER", "gemini")
    _update_env_var("AI_MODEL", "auto")
    _update_env_var("GEMINI_API_KEY", clean_key)
    logger.info("Verified Gemini API key and cached %d live model(s).", len(models))
    return get_settings()


@app.delete("/api/settings/api-key")
def remove_api_key() -> dict[str, Any]:
    _update_env_var("GEMINI_API_KEY", "")
    clear_model_cache(_MODEL_CACHE_PATH)
    return get_settings()


@app.post("/api/settings/models/refresh")
def refresh_models() -> dict[str, Any]:
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        raise HTTPException(status_code=400, detail="No Gemini API key configured.")
    try:
        init_model_engine(gemini_key, cache_path=_MODEL_CACHE_PATH, force_refresh=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_settings()


@app.put("/api/settings")
def update_settings(payload: SettingsUpdateRequest) -> dict[str, Any]:
    if payload.review_threshold > payload.auto_match_threshold:
        raise HTTPException(
            status_code=400,
            detail="Manual review threshold cannot exceed auto-match threshold.",
        )
    _RUNTIME_SETTINGS.matching = MatchingSettings(
        auto_match_threshold=payload.auto_match_threshold,
        review_threshold=payload.review_threshold,
        ai_auto_approve_threshold=payload.ai_auto_approve_threshold,
        size_tolerance_ratio=payload.size_tolerance_ratio,
        ambiguity_margin=payload.ambiguity_margin,
        noise_min_frequency=payload.noise_min_frequency,
        ai_batch_size=payload.ai_batch_size,
    )
    _RUNTIME_SETTINGS.stock_unit_convention = payload.stock_unit_convention
    return get_settings()


@app.post("/api/sessions/upload", response_model=SyncSessionState)
async def upload_workbooks(
    catalogue: UploadFile = File(...),
    farmer: UploadFile = File(...),
) -> SyncSessionState:
    session_id = uuid.uuid4().hex[:12]
    session_dir = SESSIONS_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    cat_name = Path(catalogue.filename or "catalogue.xlsx").name
    farm_name = Path(farmer.filename or "farmer.xlsx").name
    cat_path = session_dir / cat_name
    farm_path = session_dir / farm_name

    cat_bytes = await catalogue.read()
    farm_bytes = await farmer.read()
    cat_path.write_bytes(cat_bytes)
    farm_path.write_bytes(farm_bytes)

    cat_mapping = _RUNTIME_SETTINGS.catalogue_columns.model_copy()
    farm_mapping = _RUNTIME_SETTINGS.farmer_columns.model_copy()

    try:
        cat_load = load_catalogue_workbook(cat_path, mapping=cat_mapping)
        farm_load = load_farmer_workbook(farm_path, mapping=farm_mapping)
    except ProductSyncError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _CATALOGUE_CACHE[session_id] = cat_load.valid_records
    _FARMER_CACHE[session_id] = farm_load.valid_records

    aliases_cfg = load_aliases_config(_ALIASES_PATH)
    unmapped_cats = extract_unmapped_categories(farm_load.valid_records, cat_load.valid_records, aliases_cfg)
    cand_words, cand_syms, cand_counts = extract_candidate_noise_tokens_with_counts(
        farm_load.valid_records,
        cat_load.valid_records,
        aliases_cfg,
        min_frequency=_RUNTIME_SETTINGS.matching.noise_min_frequency,
    )

    # Pick up to 5 diverse active catalogue products for Step 2 preview
    diverse_cat_rows: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for r in cat_load.valid_records:
        if r.category.strip().lower() == "not used":
            continue
        key = r.parent_product_name.strip().lower()
        if key not in seen_names:
            seen_names.add(key)
            diverse_cat_rows.append(r.model_dump())
            if len(diverse_cat_rows) >= 5:
                break
    if len(diverse_cat_rows) < 5:
        for r in cat_load.valid_records:
            d = r.model_dump()
            if d not in diverse_cat_rows:
                diverse_cat_rows.append(d)
                if len(diverse_cat_rows) >= 5:
                    break

    cat_summary = {
        "unique_skus": len({r.item_code for r in cat_load.valid_records if r.item_code}),
        "categories_count": len({r.category.strip() for r in cat_load.valid_records if r.category.strip() and r.category.strip().lower() != "not used"}),
        "units": sorted({r.unit.strip() for r in cat_load.valid_records if r.unit.strip()})[:6],
    }
    farm_summary = {
        "total_packs": sum(r.count_of_pack for r in farm_load.valid_records),
        "categories_count": len({r.product_category.strip() for r in farm_load.valid_records if r.product_category.strip()}),
        "units": sorted({r.unit.strip() for r in farm_load.valid_records if r.unit.strip()})[:6],
    }

    state = SyncSessionState(
        session_id=session_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        catalogue_filename=cat_name,
        farmer_filename=farm_name,
        catalogue_path=str(cat_path),
        farmer_path=str(farm_path),
        catalogue_columns=cat_load.columns_found,
        farmer_columns=farm_load.columns_found,
        catalogue_total_rows=cat_load.total_raw_rows,
        farmer_total_rows=farm_load.total_raw_rows,
        catalogue_sample_rows=diverse_cat_rows,
        farmer_sample_rows=[r.model_dump() for r in farm_load.valid_records[:10]],
        catalogue_summary=cat_summary,
        farmer_summary=farm_summary,
        catalogue_issues=cat_load.issues,
        farmer_issues=farm_load.issues,
        catalogue_mapping=cat_mapping,
        farmer_mapping=farm_mapping,
        stages=_default_stages(),
        preflight_unmapped_categories=unmapped_cats,
        preflight_candidate_words=cand_words,
        preflight_candidate_symbols=cand_syms,
        preflight_word_counts=cand_counts,
    )
    _SESSIONS[session_id] = state
    return state


@app.get("/api/sessions/{session_id}/status", response_model=SyncSessionState)
def get_session_status(session_id: str) -> SyncSessionState:
    return _get_session(session_id)


@app.post("/api/sessions/{session_id}/run", response_model=SyncSessionState)
def run_matching(session_id: str, req: RunMatchingRequest) -> SyncSessionState:
    session = _get_session(session_id)

    cat_mapping = req.catalogue_mapping or session.catalogue_mapping
    farm_mapping = req.farmer_mapping or session.farmer_mapping
    session.catalogue_mapping = cat_mapping
    session.farmer_mapping = farm_mapping

    # Reload if mappings changed or cache missing
    try:
        cat_load = load_catalogue_workbook(session.catalogue_path, mapping=cat_mapping)
        farm_load = load_farmer_workbook(session.farmer_path, mapping=farm_mapping)
    except ProductSyncError as exc:
        session.status = "failed"
        session.error_message = str(exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _CATALOGUE_CACHE[session_id] = cat_load.valid_records
    _FARMER_CACHE[session_id] = farm_load.valid_records

    cfg = _RUNTIME_SETTINGS.model_copy(deep=True)
    if req.auto_threshold is not None:
        cfg.matching.auto_match_threshold = req.auto_threshold
    if req.review_threshold is not None:
        cfg.matching.review_threshold = req.review_threshold
    if req.stock_unit_convention is not None:
        cfg.stock_unit_convention = req.stock_unit_convention

    stages = _default_stages()
    stages[0].status = "completed"
    stages[0].detail = f"Normalized {len(cat_load.valid_records)} catalogue & {len(farm_load.valid_records)} incoming rows."
    stages[1].status = "completed"
    stages[1].detail = "Exact, bilingual, and alias matching complete."
    stages[2].status = "completed"
    stages[2].detail = "RapidFuzz + hard pack/unit/category constraints applied."

    ai_provider = (
        create_ai_matcher_from_env(batch_size=cfg.matching.ai_batch_size)
        if req.use_ai
        else DisabledAIMatcher()
    )
    aliases_cfg = load_aliases_config(_ALIASES_PATH)
    matcher = ProductMatcher(
        cat_load.valid_records,
        settings=cfg,
        aliases_cfg=aliases_cfg,
        ai_matcher=ai_provider,
    )
    matches = matcher.match_all(farm_load.valid_records)

    ai_calls_used = ai_provider.last_run_summary.api_calls_used if ai_provider.is_enabled else 0
    session.session_api_calls["product_matching"] = ai_calls_used
    session.ai_batch_summary = ai_provider.last_run_summary if ai_provider.is_enabled else None
    if ai_calls_used > 0:
        CumulativeUsageStore(_USAGE_PATH).increment("product_matching", ai_calls_used)

    ai_count = sum(1 for m in matches if m.match_method == "ai_assisted")
    stages[3].status = "completed"
    stages[3].detail = (
        f"AI-assisted matching processed ({ai_count} suggestion(s))."
        if ai_provider.is_enabled
        else "AI matching skipped (disabled for this run)."
    )

    plan = build_reconciliation_plan(matches, stock_unit_convention=cfg.stock_unit_convention)
    stages[4].status = "completed"
    stages[4].detail = (
        f"{len(plan.proposed_updates)} auto-matched, {len(plan.manual_review_records)} review, "
        f"{len(plan.unmatched_records)} unmatched."
    )

    session.matches = matches
    session.plan = plan
    session.stages = stages
    session.status = "ready_for_review"
    session.error_message = None
    return session


@app.post("/api/sessions/{session_id}/review", response_model=SyncSessionState)
def review_match(session_id: str, req: ReviewActionRequest) -> SyncSessionState:
    session = _get_session(session_id)
    if not session.matches:
        raise HTTPException(status_code=400, detail="Matching has not been run for this session.")

    cat_records = _CATALOGUE_CACHE.get(session_id, [])
    by_sku = {c.item_code: c for c in cat_records}

    target_idx: int | None = None
    for idx, m in enumerate(session.matches):
        if m.farmer_row.excel_row == req.farmer_excel_row:
            target_idx = idx
            break

    if target_idx is None:
        raise HTTPException(
            status_code=404,
            detail=f"Farmer row {req.farmer_excel_row} not found in session matches.",
        )

    match = session.matches[target_idx]
    if req.action == "approve":
        if match.selected_catalogue_product is None:
            raise HTTPException(status_code=400, detail="No candidate product selected to approve.")
        match.review_status = "auto_matched"
        match.reason = f"Manually approved by operator. {req.note}".strip()
    elif req.action in ("reject", "mark_unmatched"):
        match.selected_catalogue_product = None
        match.product_identifier = None
        match.review_status = "unmatched"
        match.reason = (
            f"Marked unmatched by operator. {req.note}".strip()
            if req.action == "mark_unmatched"
            else f"Suggested match rejected by operator. {req.note}".strip()
        )
    elif req.action == "select_candidate":
        if not req.selected_item_code or req.selected_item_code not in by_sku:
            raise HTTPException(status_code=400, detail="Valid selected_item_code is required.")
        chosen = by_sku[req.selected_item_code]
        match.selected_catalogue_product = chosen
        match.product_identifier = chosen.item_code
        match.review_status = "auto_matched"
        match.reason = f"Operator selected SKU '{chosen.item_code}'. {req.note}".strip()

    session.matches[target_idx] = match
    session.plan = build_reconciliation_plan(
        session.matches,
        stock_unit_convention=_RUNTIME_SETTINGS.stock_unit_convention,
    )
    return session


@app.post("/api/sessions/{session_id}/commit", response_model=SyncSessionState)
def commit_updates(session_id: str, req: CommitRequest) -> SyncSessionState:
    session = _get_session(session_id)
    if session.plan is None:
        raise HTTPException(status_code=400, detail="No reconciliation plan available to commit.")

    out_dir = SESSIONS_DIR / session_id / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    updated_cat_path = out_dir / f"{Path(session.catalogue_filename).stem}_updated.xlsx"
    report_path = out_dir / "reconciliation_report.xlsx"

    execution = apply_catalogue_updates(
        catalogue_path=session.catalogue_path,
        farmer_path=session.farmer_path,
        output_path=updated_cat_path,
        updates=session.plan.proposed_updates,
        mapping=session.catalogue_mapping,
        ledger_path=LEDGER_PATH,
        force=req.force,
        raise_on_duplicate=False,
    )

    # Enrich latest ledger entry with summary stats for Overview & History
    if execution.status == "completed" and LEDGER_PATH.exists():
        entries = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
        if entries:
            entries[-1].update(
                {
                    "session_id": session_id,
                    "total_catalogue_products": session.catalogue_total_rows,
                    "total_incoming_records": session.farmer_total_rows,
                    "auto_matched_count": sum(1 for m in session.matches if m.review_status == "auto_matched"),
                    "manual_review_count": len(session.plan.manual_review_records),
                    "unmatched_count": len(session.plan.unmatched_records),
                    "invalid_count": len(session.plan.invalid_records),
                }
            )
            LEDGER_PATH.write_text(json.dumps(entries, indent=2), encoding="utf-8")

    generate_reconciliation_report(
        output_path=report_path,
        farmer_path=session.farmer_path,
        catalogue_path=session.catalogue_path,
        total_incoming_records=session.farmer_total_rows,
        matches=session.matches,
        plan=session.plan,
        execution=execution,
        loader_issues=[*session.farmer_issues, *[i for i in session.catalogue_issues if i.severity == "error"]],
    )

    _write_csv_report(
        out_dir / "manual_review_report.csv",
        ["Farmer Row", "Incoming Product", "Category", "Top Candidate SKU", "Method", "Confidence", "Reason"],
        [
            [
                m.farmer_row.excel_row,
                m.source_product,
                m.farmer_row.product_category,
                m.product_identifier or "",
                m.match_method,
                round(m.confidence_score, 4),
                m.reason,
            ]
            for m in session.plan.manual_review_records
        ],
    )
    _write_csv_report(
        out_dir / "unmatched_products_report.csv",
        ["Farmer Row", "Incoming Product", "Category", "Pack Size", "Unit", "Sale Price", "MRP", "Reason"],
        [
            [
                m.farmer_row.excel_row,
                m.source_product,
                m.farmer_row.product_category,
                m.farmer_row.pack_size,
                m.farmer_row.unit,
                m.farmer_row.sale_price,
                m.farmer_row.mrp,
                m.reason,
            ]
            for m in session.plan.unmatched_records
        ],
    )

    session.execution = execution
    session.report_path = str(report_path)
    session.status = "committed"
    return session


@app.get("/api/sessions/{session_id}/download/{artifact}")
def download_artifact(
    session_id: str,
    artifact: Literal["updated_catalogue", "reconciliation_report", "manual_review_csv", "unmatched_csv"],
) -> FileResponse:
    session = _get_session(session_id)
    out_dir = SESSIONS_DIR / session_id / "output"

    file_map = {
        "updated_catalogue": out_dir / f"{Path(session.catalogue_filename).stem}_updated.xlsx",
        "reconciliation_report": out_dir / "reconciliation_report.xlsx",
        "manual_review_csv": out_dir / "manual_review_report.csv",
        "unmatched_csv": out_dir / "unmatched_products_report.csv",
    }
    target = file_map[artifact]
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Artifact '{artifact}' not found for session '{session_id}'.")

    return FileResponse(path=target, filename=target.name)


@app.get("/api/rules")
def get_rules() -> dict[str, Any]:
    cfg = load_aliases_config(_ALIASES_PATH)
    usage = CumulativeUsageStore(_USAGE_PATH).load()
    return {
        "noise_words": cfg.get("noise_words", []),
        "strip_symbols": cfg.get("strip_symbols", []),
        "compatible_category_groups": cfg.get("compatible_category_groups", {}),
        "product_aliases": cfg.get("product_aliases", {}),
        "cumulative_api_calls": usage,
    }


@app.put("/api/rules")
def update_rules(payload: RulesConfigPayload) -> dict[str, Any]:
    cfg = load_aliases_config(_ALIASES_PATH)
    cfg["noise_words"] = sorted({w.strip().lower() for w in payload.noise_words if w.strip()})
    cfg["strip_symbols"] = [s for s in dict.fromkeys(payload.strip_symbols) if s]
    cfg["compatible_category_groups"] = {
        k.strip(): sorted({m.strip().lower() for m in v if m.strip()})
        for k, v in payload.compatible_category_groups.items()
        if k.strip()
    }
    cfg["product_aliases"] = {
        k.strip().lower(): sorted({a.strip().lower() for a in v if a.strip()})
        for k, v in payload.product_aliases.items()
        if k.strip()
    }
    save_rules_config(cfg, _ALIASES_PATH)
    return get_rules()


@app.post("/api/rules/aliases/add")
def add_product_alias(payload: AddAliasPayload) -> dict[str, Any]:
    cfg = load_aliases_config(_ALIASES_PATH)
    aliases: dict[str, list[str]] = cfg.get("product_aliases", {})
    noise = cfg.get("noise_words")
    syms = cfg.get("strip_symbols")

    canon = normalize_product_name(payload.canonical_name, noise_words=noise, strip_symbols=syms)
    alias = normalize_product_name(payload.alias_name, noise_words=noise, strip_symbols=syms)
    if not canon or not alias or canon == alias:
        return get_rules()

    existing_list = [a.lower() for a in aliases.get(canon, [])]
    if alias not in existing_list:
        existing_list.append(alias)
    aliases[canon] = sorted(set(existing_list))
    cfg["product_aliases"] = aliases
    save_rules_config(cfg, _ALIASES_PATH)
    return get_rules()


@app.post("/api/sessions/{session_id}/preflight/suggest", response_model=PreflightSuggestResponse)
def suggest_preflight_rules(session_id: str, req: PreflightSuggestRequest) -> PreflightSuggestResponse:
    session = _get_session(session_id)
    ai_provider = create_ai_matcher_from_env()
    if not ai_provider.is_enabled:
        raise HTTPException(status_code=400, detail="AI provider is not configured. Add an API key in Settings.")

    cfg = load_aliases_config(_ALIASES_PATH)
    cat_records = _CATALOGUE_CACHE.get(session_id)
    farm_records = _FARMER_CACHE.get(session_id)
    if cat_records is not None and farm_records is not None:
        session.preflight_unmapped_categories = extract_unmapped_categories(farm_records, cat_records, cfg)
        cand_words, cand_syms, cand_counts = extract_candidate_noise_tokens_with_counts(
            farm_records,
            cat_records,
            cfg,
            min_frequency=_RUNTIME_SETTINGS.matching.noise_min_frequency,
        )
        session.preflight_candidate_words = cand_words
        session.preflight_candidate_symbols = cand_syms
        session.preflight_word_counts = cand_counts

    usage_store = CumulativeUsageStore(_USAGE_PATH)
    noise_res: NoiseRuleSuggestion | None = None
    cat_res: CategoryGroupSuggestionResult | None = None

    if req.target in ("noise_rules", "both"):
        if "word_counts" in inspect.signature(ai_provider.suggest_noise_rules).parameters:
            noise_res = ai_provider.suggest_noise_rules(
                session.preflight_candidate_words,
                session.preflight_candidate_symbols,
                cfg.get("noise_words", []),
                word_counts=session.preflight_word_counts,
            )
        else:
            noise_res = ai_provider.suggest_noise_rules(
                session.preflight_candidate_words,
                session.preflight_candidate_symbols,
                cfg.get("noise_words", []),
            )
        session.session_api_calls["noise_rules"] += noise_res.api_calls_used
        usage_store.increment("noise_rules", noise_res.api_calls_used)

    if req.target in ("category_groups", "both"):
        cat_res = ai_provider.suggest_category_groups(
            session.preflight_unmapped_categories,
            cfg.get("compatible_category_groups", {}),
        )
        session.session_api_calls["category_groups"] += cat_res.api_calls_used
        usage_store.increment("category_groups", cat_res.api_calls_used)

    return PreflightSuggestResponse(
        noise_suggestion=noise_res,
        category_suggestion=cat_res,
        session_api_calls=session.session_api_calls,
        cumulative_api_calls=usage_store.load(),
    )
