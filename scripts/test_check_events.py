"""Tests for scripts/check_events.py.

Focused regression coverage for duplicate event documentation rows and
duplicate discriminator definitions, plus distinct topics with valid
payloads (issue #242).
"""

import importlib.util
import re
import sys
import textwrap
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parent / "check_events.py"


def _load_check_events():
    spec = importlib.util.spec_from_file_location("check_events", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_events"] = module
    spec.loader.exec_module(module)
    return module


check_events = _load_check_events()


def _write(path: Path, text: str) -> Path:
    path.write_text(textwrap.dedent(text).strip() + "\n", encoding="utf-8")
    return path


def test_distinct_topics_with_valid_payloads_pass(tmp_path):
    rust = _write(
        tmp_path / "events.rs",
        """
        #[contractevent]
        pub struct Transfer {
            #[topic]
            pub from: Address,
            pub amount: i128,
        }

        #[contractevent]
        pub struct Mint {
            #[topic]
            pub to: Address,
            pub amount: i128,
        }
        """,
    )
    docs = _write(
        tmp_path / "EVENTS.md",
        """
        ### Transfer

        | Kind | Field | Type |
        | --- | --- | --- |
        | topic | from | Address |
        | data | amount | i128 |

        ### Mint

        | Kind | Field | Type |
        | --- | --- | --- |
        | topic | to | Address |
        | data | amount | i128 |
        """,
    )

    source_events, source_duplicates = check_events.parse_rust_events(rust.read_text())
    doc_events, doc_duplicates = check_events.parse_doc_events(docs.read_text())
    assert source_duplicates == []
    assert doc_duplicates == []
    assert check_events.compare(source_events, doc_events) == []


def test_duplicate_documentation_rows_are_reported(tmp_path):
    docs = _write(
        tmp_path / "EVENTS.md",
        """
        ### Transfer

        | Kind | Field | Type |
        | --- | --- | --- |
        | topic | from | Address |
        | data | amount | i128 |
        | data | amount | i128 |
        """,
    )

    _, duplicates = check_events.parse_doc_events(docs.read_text())
    assert len(duplicates) == 1
    assert "amount" in duplicates[0]
    assert re.search(r"docs/CONTRACTS\.md:\d+", duplicates[0])


def test_duplicate_event_definitions_are_reported(tmp_path):
    rust = _write(
        tmp_path / "events.rs",
        """
        #[contractevent]
        pub struct Transfer {
            #[topic]
            pub from: Address,
            pub amount: i128,
        }

        #[contractevent]
        pub struct Transfer {
            #[topic]
            pub from: Address,
            pub amount: i128,
        }
        """,
    )

    _, duplicates = check_events.parse_rust_events(rust.read_text(), "events.rs")
    assert len(duplicates) == 1
    assert "`Transfer`" in duplicates[0]
    assert "events.rs:" in duplicates[0]
