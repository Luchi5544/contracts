#!/usr/bin/env python3
"""Check each contract's public error discriminants against its own docs table.

Also validates the deployment manifest (deployed/contract-ids.env) so that
missing or malformed contract IDs, versions, network, and timestamp fields
are rejected before the workflow commits the file.
"""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
CONTRACTS = ("vault-registry", "access-lease", "subscription")
ENUM = re.compile(r"#\[contracterror\](?:\s*#\[[^\]]*\])*\s*(?:pub(?:\([^)]*\))?\s+)?enum\s+Error\s*\{([^}]*)\}")
VARIANT = re.compile(r"^\s*(\w+)\s*=\s*(\d+)\s*,", re.MULTILINE)
ROW = re.compile(r"^\|\s*(\d+)\s*\|\s*`(\w+)`\s*\|", re.MULTILINE)

MANIFEST = ROOT / "deployed" / "contract-ids.env"
REQUIRED_IDS = ("vault_registry", "access_lease", "subscription")
VERSIONS = tuple(f"{key}_version" for key in REQUIRED_IDS)
REQUIRED_FIELDS = REQUIRED_IDS + VERSIONS + ("network", "deployed_at")
CONTRACT_ID = re.compile(r"^C[A-Z2-7]{55}$")
NETWORK = re.compile(r"^(testnet|mainnet|futurenet)$")
VERSION = re.compile(r"^(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)$", re.ASCII)
TIMESTAMP = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")


def strip_fenced_blocks(text: str) -> str:
    """Remove fenced code blocks so table-shaped lines inside them are ignored."""
    out: list[str] = []
    fence: str | None = None
    for line in text.splitlines(keepends=True):
        match = FENCE.match(line)
        if fence is None:
            if match:
                fence = match.group(1)
                out.append("\n")
            else:
                out.append(line)
        else:
            if match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence) and not line[match.end():].strip():
                fence = None
            out.append("\n")
    return "".join(out)


def check_error_tables() -> list[str]:
    docs = strip_fenced_blocks((ROOT / "docs" / "CONTRACTS.md").read_text(encoding="utf-8"))
    errors = []
    for slug in CONTRACTS:
        source_path = ROOT / "contracts" / slug / "src" / "lib.rs"
        try:
            source = source_path.read_text(encoding="utf-8")
        except OSError as exc:
            errors.append(f"{slug}: cannot read contract source {source_path.relative_to(ROOT)}: {exc.strerror or exc}")
            continue
        enum = ENUM.search(source)
        section = re.search(rf"^## {re.escape(slug)}\s*$([\s\S]*?)(?=^## |\Z)", docs, re.MULTILINE)
        table = re.search(r"^###[ \t]+Errors[ \t]*$([\s\S]*?)(?=^#{1,6}[ \t]+\S|\Z)", section.group(1), re.MULTILINE) if section else None
        if not enum or not table:
            errors.append(f"{slug}: missing Error enum or documentation table")
            continue
        code_pairs = [(name, int(code)) for name, code in VARIANT.findall(enum.group(1))]
        doc_pairs = [(name, int(code)) for code, name in ROW.findall(table.group(1))]
        actual, expected = dict(code_pairs), dict(doc_pairs)
        if not actual or not expected or len(actual) != len(code_pairs) or len(expected) != len(doc_pairs):
            errors.append(f"{slug}: empty or duplicate error-code entries")
        if len(set(actual.values())) != len(actual) or len(set(expected.values())) != len(expected):
            errors.append(f"{slug}: duplicate numeric error codes")
        for name in sorted(actual.keys() | expected.keys()):
            if actual.get(name) != expected.get(name):
                errors.append(f"{slug}: {name}: Rust={actual.get(name)}, docs={expected.get(name)}")
    return errors


def check_deployment_manifest() -> list[str]:
    if not MANIFEST.is_file():
        return [f"manifest: missing {MANIFEST.relative_to(ROOT)}"]
    values: dict[str, str] = {}
    errors = []
    for lineno, raw in enumerate(MANIFEST.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            errors.append(f"manifest: line {lineno}: expected KEY=VALUE, got {line!r}")
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if not key:
            errors.append(f"manifest: line {lineno}: empty key in {line!r}")
            continue
        if key in values:
            errors.append(f"manifest: line {lineno}: duplicate key {key}")
        values[key] = value
    for key in REQUIRED_FIELDS:
        if key not in values:
            errors.append(f"manifest: missing required field {key}")
        elif not values[key]:
            errors.append(f"manifest: empty value for {key}")
    for key in REQUIRED_IDS:
        value = values.get(key, "")
        if value and not CONTRACT_ID.match(value):
            errors.append(f"manifest: {key}: malformed contract ID {value!r}")
    network = values.get("network", "")
    if network and not NETWORK.match(network):
        errors.append(f"manifest: network: unsupported value {network!r}")
    for key in VERSIONS:
        version = values.get(key, "")
        if version and not VERSION.fullmatch(version):
            errors.append(f"manifest: {key}: malformed semver {version!r}")
    timestamp = values.get("deployed_at", "")
    if timestamp:
        from datetime import datetime
        try:
            if not TIMESTAMP.fullmatch(timestamp):
                raise ValueError
            datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            errors.append(
                f"manifest: {MANIFEST.relative_to(ROOT)}: deployed_at: "
                f"malformed ISO-8601 UTC {timestamp!r}"
            )
    return errors


if __name__ == "__main__":
    issues = check_error_tables() + check_deployment_manifest()
    for issue in issues:
        print(issue, file=sys.stderr)
    if not issues:
        print("All contract error-code tables match their Rust enums.")
        print("Deployment manifest fields are present and well-formed.")
    sys.exit(bool(issues))
