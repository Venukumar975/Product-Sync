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
