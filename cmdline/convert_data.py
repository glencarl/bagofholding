#!/usr/bin/env python3
"""
Convert inventory data files to the standard JSON field names.

The command-line tool and the web page now share one set of field names
(see README, "JSON DATA FILE"). Files saved by older versions of the web
page used "threshold" and "lastUpdated"; this script rewrites them to
"low_stock_threshold" and "last_updated" and fills in any missing fields.
Other fields are kept as they are.

Usage:
    python convert_data.py FILE [FILE ...]           # rewrite in place
    python convert_data.py --check FILE [FILE ...]   # report only, no changes
    python convert_data.py INPUT -o OUTPUT           # write to a new file

Exit status is 1 with --check if any file needs converting, 2 on errors.
"""

import argparse
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from inventory import normalize_inventory  # noqa: E402


def convert_file(src, dest=None, check=False):
    """Convert one file. Returns True if its contents need (or got) changes."""
    with open(src, "r", encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        raise ValueError(f"{src}: expected a JSON object of items")
    converted = normalize_inventory(raw)
    changed = converted != raw
    if check:
        return changed
    dest = dest or src
    if not changed and dest == src:
        return False
    directory = os.path.dirname(os.path.abspath(dest))
    fd, tmp_path = tempfile.mkstemp(prefix=".convert-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(converted, f, indent=2)
            f.write("\n")
        os.replace(tmp_path, dest)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise
    return changed


def main(argv=None):
    parser = argparse.ArgumentParser(description="Convert inventory data files to the standard field names.")
    parser.add_argument("files", nargs="+", help="inventory JSON file(s)")
    parser.add_argument("-o", "--output", help="write the result here instead of in place (one input file only)")
    parser.add_argument("--check", action="store_true", help="only report which files need converting")
    args = parser.parse_args(argv)

    if args.output and len(args.files) != 1:
        parser.error("--output needs exactly one input file")

    needs_change = False
    for path in args.files:
        try:
            changed = convert_file(path, args.output, args.check)
        except (OSError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        needs_change |= changed
        if args.check:
            print(f"{path}: {'needs converting' if changed else 'ok'}")
        else:
            target = args.output or path
            print(f"{path}: {'converted -> ' + target if changed else 'already standard'}")
    return 1 if (args.check and needs_change) else 0


if __name__ == "__main__":
    sys.exit(main())
