"""Backward-compatible entry point for the Streamlit dashboard."""

import runpy
from pathlib import Path


app_path = Path(__file__).resolve().parent / "05_app" / "app.py"
runpy.run_path(str(app_path), run_name="__main__")
