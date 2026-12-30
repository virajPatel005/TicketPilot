"""Regression test for launching the Streamlit UI script as Streamlit does."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

UI_SCRIPT = Path(__file__).resolve().parent.parent / "ui" / "main.py"


def test_streamlit_runs_ui_script_without_import_error():
    """AppTest prepends ui/ to sys.path like `streamlit run ui/main.py`.

    If a module inside ui/ shadows the top-level `app` package, the script
    raises ModuleNotFoundError on import and this test fails.
    """
    at = AppTest.from_file(str(UI_SCRIPT), default_timeout=30).run()
    assert not at.exception, (
        "ui/main.py raised during Streamlit execution: "
        + "; ".join(str(e.value) for e in at.exception)
    )
