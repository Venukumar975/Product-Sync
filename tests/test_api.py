"""Tests for the FastAPI backend wrapper."""

from __future__ import annotations

from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

import api.server as server


def _make_cat_bytes(tmp_path: Path) -> bytes:
    p = tmp_path / "cat.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Products"
    ws.append(
        [
            "product_id",
            "parent_product_name",
            "child_product_name",
            "item_code",
            "price",
            "mrp_price",
            "stock",
            "quantity",
            "unit",
            "Category",
        ]
    )
    ws.append(["1", "Palak / Spinach - Natural", "-", "22004", 29, 30, 10, 1, "Bundle", "Veggies & Fruits"])
    ws.append(["2", "Papaya", "950 - 1050 gm", "22016", 55, 55, 3, 1, "Piece", "Veggies & Fruits"])
    wb.save(p)
    return p.read_bytes()


def _make_farmer_bytes(tmp_path: Path) -> bytes:
    p = tmp_path / "farmer.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Product Orders"
    ws.append(
        ["Product name", "Product Category", "Delivered Qnty", "Unit", "Pack Size", "Count of Pack", "Sale Price", "MRP"]
    )
    ws.append(["Palak", "Leafy Vegetables", 5, "Bundle", 1, 5, 31, 32])
    ws.append(["Papaya", "Fruits", 2, "kg", 1, 2, 50, 55])
    wb.save(p)
    return p.read_bytes()


def test_api_full_session_workflow(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(server, "OUTPUT_ROOT", tmp_path / "out")
    monkeypatch.setattr(server, "SESSIONS_DIR", tmp_path / "out" / "sessions")
    monkeypatch.setattr(server, "LEDGER_PATH", tmp_path / "out" / ".sync_ledger.json")
    server._SESSIONS.clear()

    client = TestClient(server.app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    cat_bytes = _make_cat_bytes(tmp_path)
    farm_bytes = _make_farmer_bytes(tmp_path)

    upload = client.post(
        "/api/sessions/upload",
        files={
            "catalogue": ("cat.xlsx", cat_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "farmer": ("farmer.xlsx", farm_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
    )
    assert upload.status_code == 200
    session_id = upload.json()["session_id"]
    assert upload.json()["catalogue_total_rows"] == 2
    assert upload.json()["farmer_total_rows"] == 2

    run = client.post(f"/api/sessions/{session_id}/run", json={"use_ai": False})
    assert run.status_code == 200
    plan = run.json()["plan"]
    assert len(plan["proposed_updates"]) == 1  # Palak
    assert len(plan["manual_review_records"]) == 1  # Papaya

    # Approve Papaya in Match Review
    review = client.post(
        f"/api/sessions/{session_id}/review",
        json={"farmer_excel_row": 3, "action": "approve", "note": "Verified weight"},
    )
    assert review.status_code == 200
    assert len(review.json()["plan"]["proposed_updates"]) == 2
    assert len(review.json()["plan"]["manual_review_records"]) == 0

    commit = client.post(f"/api/sessions/{session_id}/commit", json={"force": False})
    assert commit.status_code == 200
    assert commit.json()["execution"]["status"] == "completed"
    assert commit.json()["execution"]["updated_count"] == 2

    dl = client.get(f"/api/sessions/{session_id}/download/reconciliation_report")
    assert dl.status_code == 200
    assert len(dl.content) > 0

    overview = client.get("/api/overview")
    assert overview.status_code == 200
    assert overview.json()["has_history"] is True
    assert overview.json()["latest_run"]["updated_count"] == 2


def test_api_rules_and_preflight_suggestions(tmp_path: Path, monkeypatch) -> None:
    from src.ai_matcher import (
        AIMatcherProvider,
        AIMatchRequestItem,
        CategoryGroupSuggestionItem,
        CategoryGroupSuggestionResult,
        NoiseRuleSuggestion,
    )

    aliases_file = tmp_path / "aliases.json"
    aliases_file.write_text(
        '{"noise_words": ["natural"], "strip_symbols": ["/", "-"], "compatible_category_groups": {"fresh_produce": ["vegetables", "veggies & fruits"]}, "product_aliases": {}}',
        encoding="utf-8",
    )
    monkeypatch.setattr(server, "OUTPUT_ROOT", tmp_path / "out")
    monkeypatch.setattr(server, "SESSIONS_DIR", tmp_path / "out" / "sessions")
    monkeypatch.setattr(server, "LEDGER_PATH", tmp_path / "out" / ".sync_ledger.json")
    monkeypatch.setattr(server, "_ALIASES_PATH", aliases_file)
    monkeypatch.setattr(server, "_USAGE_PATH", tmp_path / "out" / ".ai_usage_stats.json")
    server._SESSIONS.clear()

    class _StubPreflightAI(AIMatcherProvider):
        def suggest_matches(self, items: list[AIMatchRequestItem]):
            return {}

        def suggest_noise_rules(self, candidate_words, candidate_symbols, existing_noise_words):
            return NoiseRuleSuggestion(
                suggested_noise_words=["farm"],
                suggested_strip_symbols=[],
                reason="Generic descriptor",
                api_calls_used=1,
            )

        def suggest_category_groups(self, unmapped_categories, existing_groups):
            return CategoryGroupSuggestionResult(
                mappings=[
                    CategoryGroupSuggestionItem(
                        category="Leafy Vegetables",
                        suggested_group="fresh_produce",
                        confidence=0.95,
                        reason="Produce",
                    )
                ],
                api_calls_used=1,
            )

    monkeypatch.setattr(server, "create_ai_matcher_from_env", lambda: _StubPreflightAI())

    client = TestClient(server.app)

    cat_bytes = _make_cat_bytes(tmp_path)
    farm_bytes = _make_farmer_bytes(tmp_path)
    upload = client.post(
        "/api/sessions/upload",
        files={
            "catalogue": ("cat.xlsx", cat_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "farmer": ("farmer.xlsx", farm_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
    )
    assert upload.status_code == 200
    sid = upload.json()["session_id"]
    assert "Leafy Vegetables" in upload.json()["preflight_unmapped_categories"]

    preflight = client.post(f"/api/sessions/{sid}/preflight/suggest", json={"target": "both"})
    assert preflight.status_code == 200
    data = preflight.json()
    assert data["noise_suggestion"]["suggested_noise_words"] == ["farm"]
    assert data["category_suggestion"]["mappings"][0]["suggested_group"] == "fresh_produce"
    assert data["session_api_calls"]["noise_rules"] == 1
    assert data["session_api_calls"]["category_groups"] == 1
    assert data["cumulative_api_calls"]["noise_rules"] == 1

    # Add 1-click alias
    alias_res = client.post(
        "/api/rules/aliases/add",
        json={"canonical_name": "Lady Finger - Natural", "alias_name": "Bhindi"},
    )
    assert alias_res.status_code == 200
    assert "bhindi" in alias_res.json()["product_aliases"]["lady finger"]
