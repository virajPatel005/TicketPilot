"""Demo mode, startup KB loading, and behind-Streamlit rate limiting.

All LLM/KB/Langfuse calls are mocked; the audit DB is redirected to tmp_path.
"""
import logging

import pytest
from fastapi.testclient import TestClient

from app import audit, main as main_module
from app.config import Settings
from ui import main as ui_app


@pytest.fixture(autouse=True)
def _restore_main_state():
    saved = {
        "settings": main_module.settings,
        "API_TOKEN": main_module.API_TOKEN,
        "RATE_LIMIT_PER_MIN": main_module.RATE_LIMIT_PER_MIN,
        "DEMO_DAILY_TICKET_CAP": main_module.DEMO_DAILY_TICKET_CAP,
        "KB_READY": main_module.KB_READY,
        "rate_windows": dict(main_module._rate_windows),
        "daily_count": dict(main_module._daily_count),
    }
    yield
    main_module.settings = saved["settings"]
    main_module.API_TOKEN = saved["API_TOKEN"]
    main_module.RATE_LIMIT_PER_MIN = saved["RATE_LIMIT_PER_MIN"]
    main_module.DEMO_DAILY_TICKET_CAP = saved["DEMO_DAILY_TICKET_CAP"]
    main_module.KB_READY = saved["KB_READY"]
    main_module._rate_windows.clear()
    main_module._rate_windows.update(saved["rate_windows"])
    main_module._daily_count.clear()
    main_module._daily_count.update(saved["daily_count"])


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    """Point the audit log at a temporary DB (never touch data/audit.db)."""
    path = str(tmp_path / "audit.db")
    real_connect = audit._connect
    monkeypatch.setattr(main_module.audit, "_connect",
                        lambda db_path=None: real_connect(path))
    return path


@pytest.fixture()
def mock_triage(monkeypatch):
    """Mock triage, RAG fix, and Langfuse tracing (no LLM or network)."""
    from app.schemas import TriageOut
    meta = {"provider": "groq", "key_label": "GROQ_API_KEY_1", "model": "m",
            "prompt_tokens": 1, "completion_tokens": 1, "latency_ms": 1,
            "status": "ok"}
    out = TriageOut(category="Network/VPN", sub_category="VPN",
                    priority="Medium", team="Network Team",
                    sensitivity="normal", confidence=0.95,
                    needs_human_approval=False, reason="vpn")
    monkeypatch.setattr(main_module, "triage_ticket",
                        lambda ticket, settings=None, key_manager=None:
                        (out, meta))
    monkeypatch.setattr(
        main_module, "suggest_fix",
        lambda ticket, out, settings=None, key_manager=None:
        {"answer": "steps", "doc_ids": ["kb-004"], "found": True})
    monkeypatch.setattr(main_module.tracing, "enabled", lambda: False)


class FakeCollection:
    """Minimal Chroma collection stub for startup ingestion tests."""

    def __init__(self, count=0):
        self._count = count

    def count(self):
        return self._count


def ticket_body(ticket_id):
    return {"ticket_id": ticket_id, "subject": "VPN",
            "description": "VPN keeps disconnecting"}


# --- 1. Startup KB loading ---

def test_startup_ingests_when_collection_empty(caplog):
    calls = []

    def fake_ingest(collection=None):
        calls.append(collection)
        return 15

    collection = FakeCollection(0)
    with caplog.at_level(logging.INFO, logger="ticketpilot"):
        main_module.ensure_kb_loaded(collection=collection,
                                     ingest_fn=fake_ingest)
    assert len(calls) == 1 and calls[0] is collection
    assert main_module.KB_READY is True
    kb_logs = [r for r in caplog.records if r.getMessage() == "kb_startup"]
    assert len(kb_logs) == 1
    assert kb_logs[0].action == "ingested"


def test_startup_does_nothing_when_collection_has_docs(caplog):
    def fail_if_called(**kwargs):
        raise AssertionError("ingest must not run when KB is populated")

    with caplog.at_level(logging.INFO, logger="ticketpilot"):
        main_module.ensure_kb_loaded(collection=FakeCollection(15),
                                     ingest_fn=fail_if_called)
    assert main_module.KB_READY is True
    kb_logs = [r for r in caplog.records if r.getMessage() == "kb_startup"]
    assert len(kb_logs) == 1
    assert kb_logs[0].action == "already_loaded"


def test_startup_ingestion_failure_keeps_api_up_and_health_reports_it():
    class BrokenCollection(FakeCollection):
        def count(self):
            raise RuntimeError("chroma unavailable")

    main_module.ensure_kb_loaded(collection=BrokenCollection(),
                                 ingest_fn=lambda **kw: 0)
    assert main_module.KB_READY is False
    resp = TestClient(main_module.app).get("/health")
    assert resp.status_code == 200
    assert resp.json()["kb_ready"] is False


# --- 2. DEMO_MODE ---

def test_demo_mode_refuses_start_without_token():
    main_module.settings = Settings(demo_mode=True)
    main_module.API_TOKEN = ""
    with pytest.raises(RuntimeError, match="APP_API_TOKEN"):
        with TestClient(main_module.app):
            pass


def test_demo_mode_starts_with_token(monkeypatch):
    main_module.settings = Settings(demo_mode=True)
    main_module.API_TOKEN = "secret"
    monkeypatch.setattr(main_module, "ensure_kb_loaded", lambda: None)
    with TestClient(main_module.app) as client:
        assert client.get("/health").status_code == 200


def test_keys_status_returns_404_in_demo_mode():
    main_module.settings = Settings(demo_mode=True)
    main_module.API_TOKEN = "secret"
    client = TestClient(main_module.app)
    headers = {"X-API-Token": "secret"}
    assert client.get("/keys/status", headers=headers).status_code == 404
    assert client.get("/keys/status").status_code == 404


def test_demo_ui_hides_pages_and_shows_banner_and_footer(monkeypatch):
    monkeypatch.setattr(ui_app, "DEMO_MODE", True)
    labels = [label for _, items in ui_app.visible_nav_pages()
              for label, _ in items]
    assert "Key Usage" not in labels
    assert "Eval Report" not in labels
    assert "Submit Ticket" in labels
    assert ui_app.DEMO_BANNER == (
        "Shared demo: tickets are visible to all visitors. "
        "Please don't enter personal or confidential data.")

    monkeypatch.setenv("CONTACT_EMAIL", "me@example.com")
    monkeypatch.delenv("CONTACT_LINKEDIN", raising=False)
    assert ui_app.demo_footer_links() == [(
        "Email",
        "https://mail.google.com/mail/?view=cm&fs=1"
        "&to=me%40example.com&su=TicketPilot%20demo%20enquiry")]
    monkeypatch.setenv("CONTACT_LINKEDIN", "https://linkedin.com/in/example")
    assert len(ui_app.demo_footer_links()) == 2
    monkeypatch.delenv("CONTACT_EMAIL")
    monkeypatch.delenv("CONTACT_LINKEDIN")
    assert ui_app.demo_footer_links() == []

    monkeypatch.setenv("CONTACT_EMAIL", "me@example.com")
    monkeypatch.setenv("CONTACT_LINKEDIN", "https://linkedin.com/in/example")
    warnings, markdowns = [], []
    monkeypatch.setattr(ui_app.st, "warning", lambda msg: warnings.append(msg))
    monkeypatch.setattr(ui_app.st, "markdown",
                        lambda msg, unsafe_allow_html=False:
                        markdowns.append(msg))
    ui_app._render_demo_warning()
    ui_app._render_demo_footer()
    assert warnings == [ui_app.DEMO_BANNER]
    assert len(markdowns) == 1
    assert ("Want this for your support team? TicketPilot is a working "
            "prototype. Contact me: ") in markdowns[0]
    assert (
        '<a href="https://mail.google.com/mail/?view=cm&amp;fs=1'
        '&amp;to=me%40example.com&amp;su=TicketPilot%20demo%20enquiry" '
        'target="_blank" rel="noopener noreferrer">Email</a> '
        '(me@example.com)') in markdowns[0]
    assert '<a href="https://linkedin.com/in/example">LinkedIn</a>' \
        in markdowns[0]
    assert "mailto:" not in markdowns[0]


def test_demo_footer_escapes_values_and_hides_unset_items(monkeypatch):
    monkeypatch.setattr(ui_app, "DEMO_MODE", True)
    markdowns = []
    monkeypatch.setattr(ui_app.st, "markdown",
                        lambda msg, unsafe_allow_html=False:
                        markdowns.append(msg))

    monkeypatch.setenv("CONTACT_EMAIL", "a&b@example.com")
    monkeypatch.delenv("CONTACT_LINKEDIN", raising=False)
    ui_app._render_demo_footer()
    assert len(markdowns) == 1
    assert "to=a%26b%40example.com" in markdowns[0]
    assert "(a&amp;b@example.com)" in markdowns[0]
    assert "LinkedIn" not in markdowns[0]

    monkeypatch.delenv("CONTACT_EMAIL")
    monkeypatch.setenv("CONTACT_LINKEDIN", "https://linkedin.com/in/example")
    markdowns.clear()
    ui_app._render_demo_footer()
    assert "Email" not in markdowns[0]
    assert '<a href="https://linkedin.com/in/example">LinkedIn</a>' \
        in markdowns[0]


# --- 3. Rate limiting behind Streamlit ---

def test_per_visitor_rate_limit_uses_header(tmp_db, mock_triage):
    main_module.RATE_LIMIT_PER_MIN = 2
    main_module.DEMO_DAILY_TICKET_CAP = 0
    main_module._rate_windows.clear()
    client = TestClient(main_module.app)

    r1 = client.post("/triage", json=ticket_body("V-A1"),
                     headers={"X-Visitor-Id": "visitor-a"})
    r2 = client.post("/triage", json=ticket_body("V-A2"),
                     headers={"X-Visitor-Id": "visitor-a"})
    r3 = client.post("/triage", json=ticket_body("V-A3"),
                     headers={"X-Visitor-Id": "visitor-a"})
    assert r1.status_code == r2.status_code == 200
    assert r3.status_code == 429

    # A different visitor is unaffected.
    r4 = client.post("/triage", json=ticket_body("V-B1"),
                     headers={"X-Visitor-Id": "visitor-b"})
    assert r4.status_code == 200
    assert "visitor-a" in main_module._rate_windows
    assert "visitor-b" in main_module._rate_windows

    # Missing header falls back to client address.
    r5 = client.post("/triage", json=ticket_body("V-IP1"))
    r6 = client.post("/triage", json=ticket_body("V-IP2"))
    r7 = client.post("/triage", json=ticket_body("V-IP3"))
    assert r5.status_code == r6.status_code == 200
    assert r7.status_code == 429


def test_global_daily_cap_returns_429(tmp_db, mock_triage):
    main_module.RATE_LIMIT_PER_MIN = 0
    main_module.DEMO_DAILY_TICKET_CAP = 2
    main_module._daily_count.clear()
    main_module._rate_windows.clear()
    client = TestClient(main_module.app)

    r1 = client.post("/triage", json=ticket_body("D-1"),
                     headers={"X-Visitor-Id": "v1"})
    r2 = client.post("/triage", json=ticket_body("D-2"),
                     headers={"X-Visitor-Id": "v2"})
    r3 = client.post("/triage", json=ticket_body("D-3"),
                     headers={"X-Visitor-Id": "v3"})
    assert r1.status_code == r2.status_code == 200
    assert r3.status_code == 429
    assert "daily" in r3.json()["detail"].lower()


def test_ui_sends_session_visitor_id_and_api_token(monkeypatch):
    """The UI attaches both headers to /triage calls."""
    import requests
    monkeypatch.setattr(ui_app, "API_TOKEN", "secret")
    monkeypatch.setattr(ui_app, "API_BASE", "http://api.test")
    if "visitor_id" in ui_app.st.session_state:
        del ui_app.st.session_state["visitor_id"]
    seen = {}

    def fake_request(method, url, timeout=None, **kwargs):
        seen["url"] = url
        seen["headers"] = kwargs.get("headers", {})
        return type("Resp", (), {
            "status_code": 200,
            "json": lambda self: {"detail": "ok"},
        })()

    monkeypatch.setattr(requests, "request", fake_request)
    code, _ = ui_app.api("POST", "/triage", json=ticket_body("U-1"))
    assert code == 200
    assert seen["url"] == "http://api.test/triage"
    first_id = seen["headers"]["X-Visitor-Id"]
    assert first_id and seen["headers"]["X-API-Token"] == "secret"
    ui_app.api("POST", "/triage", json=ticket_body("U-2"))
    assert seen["headers"]["X-Visitor-Id"] == first_id


def test_ui_shows_429_politely(monkeypatch):
    warnings = []
    monkeypatch.setattr(ui_app.st, "warning",
                        lambda msg: warnings.append(msg))
    monkeypatch.setattr(ui_app, "api", lambda method, path, **kw:
                        (429, {"detail": "daily demo ticket limit reached"}))
    ui_app._show_result("U-429", "VPN", "VPN down", "", "", "")
    assert warnings and "daily demo ticket limit reached" in warnings[0]
    assert len(warnings) == 1


# --- 4. Small fixes + unchanged behaviour with DEMO_MODE=false ---

def test_approval_reason_uses_confidence_threshold(monkeypatch):
    monkeypatch.setenv("CONFIDENCE_THRESHOLD", "0.85")
    row = {"input": {"subject": "VPN", "description": "VPN down"},
           "ai_output": {"triage": {"sensitivity": "normal",
                                    "confidence": 0.8,
                                    "category": "Network/VPN"}}}
    assert "low confidence" in ui_app._approval_reason(row)
    row["ai_output"]["triage"]["confidence"] = 0.9
    assert "low confidence" not in ui_app._approval_reason(row)


def test_demo_mode_false_keeps_existing_behaviour(tmp_db, mock_triage,
                                                  monkeypatch):
    main_module.settings = Settings(demo_mode=False,
                                    demo_daily_ticket_cap=300)
    main_module.API_TOKEN = ""
    main_module.RATE_LIMIT_PER_MIN = 30
    main_module._rate_windows.clear()
    main_module._daily_count.clear()
    monkeypatch.setattr(main_module, "ensure_kb_loaded", lambda: None)
    monkeypatch.setattr(ui_app, "DEMO_MODE", False)
    with TestClient(main_module.app) as client:
        # Startup succeeds without a token; /keys/status is still reachable.
        assert client.get("/health").status_code == 200
        assert client.get("/keys/status").status_code == 200
        # /triage works without X-Visitor-Id or X-API-Token.
        resp = client.post("/triage", json=ticket_body("N-1"))
        assert resp.status_code == 200

    labels = [label for _, items in ui_app.visible_nav_pages()
              for label, _ in items]
    assert "Key Usage" in labels and "Eval Report" in labels
    monkeypatch.delenv("CONTACT_EMAIL", raising=False)
    monkeypatch.delenv("CONTACT_LINKEDIN", raising=False)
    assert ui_app.demo_footer_links() == []
