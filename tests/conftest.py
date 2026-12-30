"""Isolate the test suite from the developer's local .env file."""
import os
import sys

import dotenv
import dotenv.main
import pytest

# Demo/auth/contact settings that tests must control explicitly.
_LOCAL_ENV_VARS = (
    "APP_API_TOKEN",
    "DEMO_MODE",
    "DEMO_DAILY_TICKET_CAP",
    "CONTACT_EMAIL",
    "CONTACT_LINKEDIN",
    "RATE_LIMIT_PER_MIN",
)


def _no_load_dotenv(*args, **kwargs):
    """No-op stand-in for dotenv.load_dotenv during tests."""
    return False


# App modules (app.main, ui.main) call load_dotenv() and read settings at import
# time, which happens during pytest collection before any fixture can execute.
# Patch dotenv and clear these variables at conftest import time so neither .env
# nor an exported copy of it can leak into module-level settings.
dotenv.load_dotenv = _no_load_dotenv
dotenv.main.load_dotenv = _no_load_dotenv
_SAVED_ENV = {name: os.environ.pop(name, None) for name in _LOCAL_ENV_VARS}


@pytest.fixture(scope="session", autouse=True)
def _restore_local_env_after_session():
    """Put back the original shell values (if any) once the suite finishes."""
    yield
    for name, value in _SAVED_ENV.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


@pytest.fixture(autouse=True)
def _isolate_from_local_env(monkeypatch):
    """Clear local demo settings and prevent python-dotenv from reading .env.

    Tests that need any of these values set them explicitly (e.g. via
    monkeypatch.setenv or Settings(...)).
    """
    monkeypatch.setattr(dotenv, "load_dotenv", _no_load_dotenv)
    monkeypatch.setattr(dotenv.main, "load_dotenv", _no_load_dotenv)
    config = sys.modules.get("app.config")
    if config is not None:
        monkeypatch.setattr(config, "load_dotenv", _no_load_dotenv,
                            raising=False)
    for name in _LOCAL_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
