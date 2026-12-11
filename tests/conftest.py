import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest


@pytest.fixture(autouse=True)
def _cfgdir(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSEFLOW_CONFIG_DIR", str(tmp_path / "cfg"))


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])
