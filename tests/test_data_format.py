"""Tests for the shared JSON data format (issues #4 and #6).

Both the command-line tool and the web page read and write the same file
format, using the standard field names "low_stock_threshold" and
"last_updated". Files written by older versions of the web page used
"threshold" and "lastUpdated"; those must still load without losing data,
and cmdline/convert_data.py rewrites them to the standard names.

All item data here is made up.
"""

import json
import re
import shutil
import subprocess
import sys
import urllib.request

import pytest

from conftest import CMDLINE_DIR, SERVICE_DIR

CONVERTER = CMDLINE_DIR / "convert_data.py"
INVENTORY_HTML = SERVICE_DIR / "inventory.html"


# The same two made-up items, once in the old web-page format and once in
# the standard format.
OLD_WEB_FORMAT = {
    "test lantern": {
        "name": "Test Lantern",
        "quantity": 2,
        "unit": "ea",
        "category": "tool",
        "location": "bin a",
        "threshold": 3,
        "lastUpdated": "2026-01-02T03:04:05.678Z",
    },
    "sample tape": {
        "name": "Sample Tape",
        "quantity": 10,
        "unit": "rolls",
        "category": "supply",
        "location": "shelf b",
        "threshold": 0,
        "lastUpdated": "2026-02-03T04:05:06",
    },
}

STANDARD_FORMAT = {
    "test lantern": {
        "name": "Test Lantern",
        "quantity": 2,
        "unit": "ea",
        "category": "tool",
        "location": "bin a",
        "low_stock_threshold": 3,
        "last_updated": "2026-01-02T03:04:05.678Z",
    },
    "sample tape": {
        "name": "Sample Tape",
        "quantity": 10,
        "unit": "rolls",
        "category": "supply",
        "location": "shelf b",
        "low_stock_threshold": 0,
        "last_updated": "2026-02-03T04:05:06",
    },
}


# ---------------------------------------------------------------------------
# Python side: cmdline/inventory.py
# ---------------------------------------------------------------------------

class TestNormalizeItem:
    def test_renames_old_web_field_names(self, inventory_module):
        assert inventory_module.normalize_inventory(OLD_WEB_FORMAT) == STANDARD_FORMAT

    def test_standard_format_is_unchanged(self, inventory_module):
        assert inventory_module.normalize_inventory(STANDARD_FORMAT) == STANDARD_FORMAT

    def test_standard_name_wins_when_both_present(self, inventory_module):
        item = {"name": "x", "threshold": 9, "low_stock_threshold": 4,
                "lastUpdated": "old", "last_updated": "new"}
        result = inventory_module.normalize_item(item)
        assert result["low_stock_threshold"] == 4
        assert result["last_updated"] == "new"
        assert "threshold" not in result and "lastUpdated" not in result

    def test_keeps_unknown_fields(self, inventory_module):
        result = inventory_module.normalize_item({"name": "x", "supplier_note": "call first"})
        assert result["supplier_note"] == "call first"

    def test_does_not_modify_input(self, inventory_module):
        original = json.loads(json.dumps(OLD_WEB_FORMAT))
        inventory_module.normalize_inventory(original)
        assert original == OLD_WEB_FORMAT


class TestCmdlineLoadsWebFile:
    def test_load_keeps_threshold_and_date_from_old_web_file(self, inventory_module, data_file_with):
        data_file_with(inventory_module, OLD_WEB_FORMAT)
        assert inventory_module.load_inventory() == STANDARD_FORMAT

    def test_low_stock_works_on_old_web_file(self, inventory_module, data_file_with):
        data_file_with(inventory_module, OLD_WEB_FORMAT)
        low = inventory_module.low_stock_items(inventory_module.load_inventory())
        assert [it["name"] for it in low] == ["Test Lantern"]

    def test_save_after_load_writes_standard_names(self, inventory_module, data_file_with):
        data_file_with(inventory_module, OLD_WEB_FORMAT)
        inventory_module.save_inventory(inventory_module.load_inventory())
        with open(inventory_module.DATA_FILE) as f:
            assert json.load(f) == STANDARD_FORMAT


# ---------------------------------------------------------------------------
# Converter: cmdline/convert_data.py
# ---------------------------------------------------------------------------

def _run_converter(*args):
    return subprocess.run(
        [sys.executable, str(CONVERTER), *map(str, args)],
        capture_output=True, text=True,
    )


class TestConverter:
    def test_converts_file_in_place(self, tmp_path):
        path = tmp_path / "inventory_data.json"
        path.write_text(json.dumps(OLD_WEB_FORMAT))
        result = _run_converter(path)
        assert result.returncode == 0, result.stderr
        assert json.loads(path.read_text()) == STANDARD_FORMAT

    def test_running_twice_changes_nothing(self, tmp_path):
        path = tmp_path / "inventory_data.json"
        path.write_text(json.dumps(OLD_WEB_FORMAT))
        _run_converter(path)
        first = path.read_text()
        result = _run_converter(path)
        assert result.returncode == 0
        assert "already standard" in result.stdout
        assert path.read_text() == first

    def test_output_option_leaves_input_alone(self, tmp_path):
        src = tmp_path / "old.json"
        dest = tmp_path / "new.json"
        src.write_text(json.dumps(OLD_WEB_FORMAT))
        result = _run_converter(src, "-o", dest)
        assert result.returncode == 0, result.stderr
        assert json.loads(src.read_text()) == OLD_WEB_FORMAT
        assert json.loads(dest.read_text()) == STANDARD_FORMAT

    def test_check_reports_without_writing(self, tmp_path):
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text(json.dumps(OLD_WEB_FORMAT))
        new.write_text(json.dumps(STANDARD_FORMAT))
        result = _run_converter("--check", old, new)
        assert result.returncode == 1
        assert "old.json: needs converting" in result.stdout
        assert "new.json: ok" in result.stdout
        assert json.loads(old.read_text()) == OLD_WEB_FORMAT

    def test_rejects_non_object_file(self, tmp_path):
        path = tmp_path / "bad.json"
        path.write_text("[1, 2, 3]")
        result = _run_converter(path)
        assert result.returncode == 2
        assert path.read_text() == "[1, 2, 3]"

    @pytest.mark.parametrize("path", [CMDLINE_DIR / "inventory_data.json",
                                      SERVICE_DIR / "inventory_data.json"])
    def test_shipped_sample_files_are_standard(self, path):
        result = _run_converter("--check", path)
        assert result.returncode == 0, result.stdout


# ---------------------------------------------------------------------------
# Web page side: the data-format functions in service/inventory.html
# ---------------------------------------------------------------------------

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _page_data_format_js():
    """The normalizeInventoryData / toFileFormat block from the web page."""
    html = INVENTORY_HTML.read_text(encoding="utf-8")
    match = re.search(r"// BEGIN data-format.*?// END data-format", html, re.S)
    assert match, "data-format block not found in service/inventory.html"
    return match.group(0)


def _run_page_js(expression, data):
    """Evaluate `expression` (with `data` bound) against the page's functions."""
    script = (
        _page_data_format_js()
        + "\nconst data = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        + f"\nprocess.stdout.write(JSON.stringify({expression}));\n"
    )
    result = subprocess.run([NODE, "-e", script], input=json.dumps(data),
                            capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


@needs_node
class TestWebPageDataFormat:
    def test_loads_standard_file_keeping_threshold_and_date(self):
        # Issue #6: limits became 0 and dates became "now".
        loaded = _run_page_js("normalizeInventoryData(data)", STANDARD_FORMAT)
        assert loaded["test lantern"]["threshold"] == 3
        assert loaded["test lantern"]["lastUpdated"] == "2026-01-02T03:04:05.678Z"

    def test_loads_old_web_file_keeping_threshold_and_date(self):
        loaded = _run_page_js("normalizeInventoryData(data)", OLD_WEB_FORMAT)
        assert loaded["test lantern"]["threshold"] == 3
        assert loaded["sample tape"]["lastUpdated"] == "2026-02-03T04:05:06"

    def test_saves_standard_names(self):
        saved = _run_page_js("toFileFormat(normalizeInventoryData(data))", OLD_WEB_FORMAT)
        assert saved == STANDARD_FORMAT

    def test_save_then_reload_round_trip(self):
        reloaded = _run_page_js(
            "toFileFormat(normalizeInventoryData(toFileFormat(normalizeInventoryData(data))))",
            STANDARD_FORMAT,
        )
        assert reloaded == STANDARD_FORMAT

    def test_round_trip_through_server(self, live_server):
        # What the page sends on save, stored by the server, then read back
        # by the page and by the command-line tool.
        body = _run_page_js("toFileFormat(normalizeInventoryData(data))", STANDARD_FORMAT)
        req = urllib.request.Request(
            f"{live_server}/api/inventory", data=json.dumps(body).encode(),
            method="PUT", headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req).close()
        with urllib.request.urlopen(f"{live_server}/api/inventory") as resp:
            stored = json.loads(resp.read())
        assert stored == STANDARD_FORMAT
        reloaded = _run_page_js("normalizeInventoryData(data)", stored)
        assert reloaded["test lantern"]["threshold"] == 3
        assert reloaded["test lantern"]["lastUpdated"] == "2026-01-02T03:04:05.678Z"
