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
def test_same_interface_name_across_contracts_passes(tmp_path):
    contract_a = _write(
        tmp_path / "contract_a.rs",
        """
        pub fn init(env: Env, admin: Address) {
            env.storage().instance().set(&symbol_short!("admin"), &admin);
        }
        """,
    )
    docs_a = _write(
        tmp_path / "CONTRACT_A.md",
        """
        ### Functions

        | Function | Arguments | Returns |
        | --- | --- | --- |
        | init | (address) | () |
        """,
    )
    contract_b = _write(
        tmp_path / "contract_b.rs",
        """
        pub fn init(env: Env, admin: Address, fee: i128) {
            env.storage().instance().set(&symbol_short!("admin"), &admin);
            env.storage().instance().set(&symbol_short!("fee"), &fee);
        }
        """,
    )
    docs_b = _write(
        tmp_path / "CONTRACT_B.md",
        """
        ### Functions

        | Function | Arguments | Returns |
        | --- | --- | --- |
        | init | (address, i128) | () |
        """,
    )

    result_a = check_events.check(rust_path=contract_a, docs_path=docs_a)
    result_b = check_events.check(rust_path=contract_b, docs_path=docs_b)
    assert result_a.duplicates == []
    assert result_a.ok
    assert result_b.duplicates == []
    assert result_b.ok


def test_duplicate_init_within_one_contract_is_reported(tmp_path):
    rust = _write(
        tmp_path / "contract.rs",
        """
        pub fn init(env: Env, admin: Address) {
            env.storage().instance().set(&symbol_short!("admin"), &admin);
        }

        pub fn init_again(env: Env, admin: Address) {
            env.storage().instance().set(&symbol_short!("admin"), &admin);
        }
        """,
    )
    docs = _write(
        tmp_path / "CONTRACT.md",
        """
        ### Functions

        | Function | Arguments | Returns |
        | --- | --- | --- |
        | init | (address) | () |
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
    assert any("init" in d.message for d in result.duplicates)
    assert all(d.line is not None for d in result.duplicates)


def test_functions_table_detects_changed_argument(tmp_path):
    rust = _write(
        tmp_path / "contract.rs",
        """
        pub fn init(env: Env, admin: Address) {
            env.storage().instance().set(&symbol_short!("admin"), &admin);
        }

        pub fn transfer(env: Env, to: Address, amount: i128) {
            env.storage().instance().set(&symbol_short!("to"), &to);
def test_generic_parameter_types_with_commas_are_preserved(tmp_path):
    """Issue #308: commas inside nested generic types must not split arguments."""
    rust = _write(
        tmp_path / "lib.rs",
        """
        #[contractimpl]
        impl Contract {
            pub fn check_leases(
                env: Env,
                leases: soroban_sdk::Vec<(String, Address)>,
            ) {
            }

            pub fn check_subscriptions(
                env: Env,
                subscriptions: soroban_sdk::Vec<(String, Address)>,
            ) {
            }
        }
        """,
    )

    functions = check_events.parse_functions(rust)
    by_name = {fn.name: fn for fn in functions}

    assert "check_leases" in by_name
    assert "check_subscriptions" in by_name

    leases_args = by_name["check_leases"].args
    assert len(leases_args) == 2
    assert leases_args[1].strip() == "leases: soroban_sdk::Vec<(String, Address)>"

    subs_args = by_name["check_subscriptions"].args
    assert len(subs_args) == 2
    assert subs_args[1].strip() == "subscriptions: soroban_sdk::Vec<(String, Address)>"


def test_tuple_types_in_argument_lists_are_parsed(tmp_path):
    """Issue #309: a ')' closing a tuple must not terminate the signature."""
    rust = _write(
        tmp_path / "lib.rs",
        """
        #[contractimpl]
        impl Contract {
            pub fn check_subscriptions(
                env: Env,
                subscriptions: Vec<(String, Address)>,
                limit: u32,
            ) {
            }
        }
        """,
    )

    functions = check_events.parse_functions(rust)
    by_name = {fn.name: fn for fn in functions}

    assert "check_subscriptions" in by_name
    args = by_name["check_subscriptions"].args
    assert len(args) == 3
    assert args[1].strip() == "subscriptions: Vec<(String, Address)>"
    assert args[2].strip() == "limit: u32"


def test_non_contract_public_helpers_are_excluded(tmp_path):
    """Issue #310: only methods exported by #[contractimpl] are compared."""
    rust = _write(
        tmp_path / "lib.rs",
        """
        #[contractimpl]
        impl Contract {
            pub fn check_leases(env: Env, leases: Vec<(String, Address)>) {
            }
        }

        impl Contract {
            pub fn helper_not_exported(env: Env, value: u32) {
            }
        }

        pub fn free_helper(value: u32) {
        }
        """,
    )

    functions = check_events.parse_functions(rust)
    names = {fn.name for fn in functions}

    assert "check_leases" in names
    assert "helper_not_exported" not in names
    assert "free_helper" not in names


def test_event_field_type_with_comma_is_preserved(tmp_path):
    """Issue #311: a single data field with a comma-bearing nested type is kept whole."""
    rust = _write(
        tmp_path / "events.rs",
        """
        pub fn emit_transfer() {
            env.events().publish(
                (symbol_short!("transfer"),),
                (pair: (String, Address)),
            );
        }
        """,
    )
    docs = _write(
        tmp_path / "CONTRACT.md",
        """
        ### Functions

        | Function | Arguments | Returns |
        | --- | --- | --- |
        | init | (address) | () |
        | transfer | (address, u64) | () |
        tmp_path / "EVENTS.md",
        """
        | Topic | Payload |
        | --- | --- |
        | plan | (address, i128) |
        | transfer | (pair: (String, Address)) |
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
    assert not result.ok
    assert any("transfer" in d.message for d in result.duplicates)
    assert not any("init" in d.message for d in result.duplicates)
    assert result.ok
    assert result.duplicates == []
