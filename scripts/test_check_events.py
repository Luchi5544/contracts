"""Tests for scripts/check_events.py.

Focused regression coverage for duplicate event documentation rows and
duplicate discriminator definitions, plus distinct topics with valid
payloads (issue #242).
"""

import importlib.util
import sys
from pathlib import Path

import pytest


SCRIPT_PATH = Path(__file__).resolve().parent / "check_events.py"


def _load_check_events():
    spec = importlib.util.spec_from_file_location("check_events", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_events"] = module
    spec.loader.exec_module(module)
    return module


check_events = _load_check_events()


VALID_PAYLOAD = "(address, i128)"


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_distinct_topics_with_valid_payloads_pass(tmp_path):
    rust = _write(
        tmp_path / "events.rs",
        """
        pub fn emit_transfer() {
            env.events().publish((symbol_short!("transfer"),), (from, amount));
        }

        pub fn emit_mint() {
            env.events().publish((symbol_short!("mint"),), (to, amount));
        }
        """,
    )
    docs = _write(
        tmp_path / "EVENTS.md",
        """
        | Topic | Payload |
        | --- | --- |
        | transfer | (address, i128) |
        | mint | (address, i128) |
        """,
    )

    result = check_events.check(rust_path=rust, docs_path=docs)
    assert result.duplicates == []
    assert result.ok


def test_duplicate_documentation_rows_are_reported(tmp_path):
    rust = _write(
        tmp_path / "events.rs",
        """
        pub fn emit_transfer() {
            env.events().publish((symbol_short!("transfer"),), (from, amount));
        }
        """,
    )
    docs = _write(
        tmp_path / "EVENTS.md",
        """
        | Topic | Payload |
        | --- | --- |
        | transfer | (address, i128) |
        | transfer | (address, i128) |
        """,
    )

    result = check_events.check(rust_path=rust, docs_path=docs)
    assert not result.ok
    assert any("transfer" in d.message for d in result.duplicates)
    # Duplicate must be reported with a source location (line number).
    assert all(d.line is not None for d in result.duplicates)


def test_duplicate_discriminator_definitions_are_reported(tmp_path):
    rust = _write(
        tmp_path / "events.rs",
        """
        pub fn emit_transfer() {
            env.events().publish((symbol_short!("transfer"),), (from, amount));
        }

        pub fn emit_transfer_again() {
            env.events().publish((symbol_short!("transfer"),), (from, amount));
        }
        """,
    )
    docs = _write(
        tmp_path / "EVENTS.md",
        """
        | Topic | Payload |
        | --- | --- |
        | transfer | (address, i128) |
        """,
    )

    result = check_events.check(rust_path=rust, docs_path=docs)
    assert not result.ok
    assert any("transfer" in d.message for d in result.duplicates)
    assert all(d.line is not None for d in result.duplicates)


REGISTRY_EVENTS_DOCS = """
## Events

### Events

| Topic | Data |
| --- | --- |
| `register` | `(address, address)` |
| `plan` | `(address, i128)` |
"""


def test_registry_events_table_register_row_is_recognized(tmp_path):
    docs = _write(tmp_path / "EVENTS.md", REGISTRY_EVENTS_DOCS)

    result = check_events.check(rust_path=None, docs_path=docs)
    topics = {entry.topic for entry in result.documented}
    assert "register" in topics
    assert "plan" in topics


def test_registry_events_table_missing_topic_row_is_reported(tmp_path):
    docs = _write(
        tmp_path / "EVENTS.md",
        """
        ## Events

        ### Events

        | Topic | Data |
        | --- | --- |
        | `plan` | `(address, i128)` |
        """,
    )

    result = check_events.check(rust_path=None, docs_path=docs)
    assert not result.ok
    assert any("register" in d.message for d in result.errors)


def test_registry_events_table_changed_topic_row_is_reported(tmp_path):
    docs = _write(
        tmp_path / "EVENTS.md",
        """
        ## Events

        ### Events

        | Topic | Data |
        | --- | --- |
        | `register` | `(address, address)` |
        | `plan` | `(address, i128)` |
        """,
    )
    rust = _write(
        tmp_path / "events.rs",
        """
        #[contractevent(topics = ["register"], data_format = "single-value")]
        pub struct RegisterEvent {
            #[topic]
            pub registry: Address,
            pub owner: Address,
        }
        """,
    )

    result = check_events.check(rust_path=rust, docs_path=docs)
    assert not result.ok
    assert any("register" in d.message for d in result.errors)


def test_contractevent_attribute_with_explicit_topics_is_parsed(tmp_path):
    rust = _write(
        tmp_path / "events.rs",
        """
        #[contractevent(topics = ["plan"], data_format = "single-value")]
        pub struct PlanCreatedEvent {
            #[topic]
            pub publisher: Address,
            pub price_per_cycle: i128,
        }
        """,
    )

    events = check_events.parse_events(rust)
    assert len(events) == 1
    event = events[0]
    assert event.name == "PlanCreatedEvent"
    assert event.data_format == "single-value"
    assert event.topics == ["plan"]


def test_bare_contractevent_attribute_is_still_parsed(tmp_path):
    rust = _write(
        tmp_path / "events.rs",
        """
        #[contractevent]
        pub struct BareEvent {
            #[topic]
            pub publisher: Address,
            pub amount: i128,
        }
        """,
    )

    events = check_events.parse_events(rust)
    assert len(events) == 1
    assert events[0].name == "BareEvent"


def test_explicit_discriminator_matches_despite_struct_name(tmp_path):
    rust = _write(
        tmp_path / "events.rs",
        """
        #[contractevent(topics = ["plan"], data_format = "single-value")]
        pub struct PlanCreatedEvent {
            #[topic]
            pub publisher: Address,
            pub price_per_cycle: i128,
        }
        """,
    )
    docs = _write(
        tmp_path / "EVENTS.md",
        """
        | Topic | Payload |
        | --- | --- |
        | plan | (address, i128) |
        """,
    )

    result = check_events.check(rust_path=rust, docs_path=docs)
    assert result.ok


def test_renamed_struct_still_matches_documented_event(tmp_path):
    rust = _write(
        tmp_path / "events.rs",
        """
        #[contractevent(topics = ["plan"], data_format = "single-value")]
        pub struct SubscriptionPlanEvent {
            #[topic]
            pub publisher: Address,
            pub price_per_cycle: i128,
        }
        """,
    )
    docs = _write(
        tmp_path / "EVENTS.md",
        """
        | Topic | Payload |
        | --- | --- |
        | plan | (address, i128) |
        """,
    )

    result = check_events.check(rust_path=rust, docs_path=docs)
    assert result.ok


def test_data_fields_are_not_treated_as_topics(tmp_path):
    rust = _write(
        tmp_path / "events.rs",
        """
        #[contractevent(topics = ["plan"], data_format = "single-value")]
        pub struct PlanCreatedEvent {
            #[topic]
            pub publisher: Address,
            #[topic]
            pub plan_id: u64,
            pub price_per_cycle: i128,
        }
        """,
    )

    events = check_events.parse_events(rust)
    assert len(events) == 1
    assert events[0].topics == ["plan"]
    assert "price_per_cycle" not in events[0].topics
    assert "publisher" not in events[0].topics
    assert "plan_id" not in events[0].topics
