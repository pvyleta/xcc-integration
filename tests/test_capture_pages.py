"""tools/capture_pages.py against a controller served from sample_data/live."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_LIVE = _ROOT / "tests" / "sample_data" / "live"


def _load_tool():
    spec = importlib.util.spec_from_file_location(
        "capture_pages", _ROOT / "tools" / "capture_pages.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeController:
    """Answers like the controller; instances without a capture get a stub page."""

    def __init__(self, host: str) -> None:
        pass

    def login(self, user: str, password: str) -> None:
        pass

    def logout(self) -> None:
        pass

    def request(self, method: str, path: str):
        page = _LIVE / path.partition("?")[0]
        return 200, page.read_bytes() if page.exists() else b"<PAGE/>"


def test_every_listed_circuit_and_zone_is_captured(monkeypatch):
    tool = _load_tool()
    monkeypatch.setattr(tool, "Controller", _FakeController)

    files, _ = tool.capture("controller", "xcc", "xcc")

    menu = (_LIVE / "main.xml").read_bytes()
    for descriptor, block in ((b"okruh", "OKRUH1"), (b"mzona", "MZONA1")):
        listed = re.findall(rb'U="' + descriptor + rb'\.xml\?\w+=(\d+)"', menu)
        assert len(listed) > 3
        missing = {f"{block}{int(i)}.XML" for i in listed} - files.keys()
        assert not missing
