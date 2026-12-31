"""Shared stdlib-only helpers for release/license automation.

Used by ``check_licenses.py``, ``generate_sbom.py`` and
``generate_notices.py``. The module deliberately depends only on the Python
standard library so the release checks can run with ``python -I -S`` or a
minimal developer environment.
"""

from __future__ import annotations

import ast
import importlib.metadata as metadata
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


class ReleaseError(RuntimeError):
    """Raised when release metadata cannot be collected."""


# Permissive licenses accepted for shipped dependencies. Copyleft licenses are
# intentionally absent; dual-licensed packages (for example Apache-2.0 OR
# GPL-2.0-only) pass only through their permissive option.
ALLOWED_LICENSES: frozenset[str] = frozenset(
    {
        "0BSD",
        "Apache-2.0",
        "Artistic-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "BlueOak-1.0.0",
        "BSL-1.0",
        "CC0-1.0",
        "ISC",
        "MIT",
        "MIT-0",
        "MIT-CMU",
        "MPL-2.0",
        "NCSA",
        "PSF-2.0",
        "Python-2.0",
        "Unicode-3.0",
        "Unicode-DFS-2016",
        "Unlicense",
        "Zlib",
    }
)

ALLOWED_EXCEPTIONS: frozenset[str] = frozenset(
    {
        "LLVM-exception",
        "Classpath-exception-2.0",
        "GCC-exception-3.1",
        "Autoconf-exception-2.0",
        "Bison-exception-2.2",
        "Font-exception-2.0",
        "Linux-syscall-note",
        "OpenSSL-exception",
    }
)

_CLASSIFIER_LICENSES: dict[str, str] = {
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: BSD License": "BSD-3-Clause",
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: The Unlicense (Unlicense)": "Unlicense",
    "License :: OSI Approved :: zlib/libpng License": "Zlib",
}

_LICENSE_FILE_RE = re.compile(
    r"^(?:LICENSE|LICENCE|COPYING|NOTICE)(?:[._-].*)?$", re.IGNORECASE
)


def canonicalize_name(name: str) -> str:
    """PEP 503 normalized project name."""
    return re.sub(r"[-_.]+", "-", name).lower()


def project_version(root: Path = ROOT) -> str:
    init = root / "src" / "graphmatrix" / "__init__.py"
    try:
        text = init.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReleaseError(f"cannot read {init}: {exc}") from exc
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    if not match:
        raise ReleaseError(f"could not determine version from {init}")
    return match.group(1)


# -- Python environment marker evaluation ------------------------------------


def _marker_environment() -> dict[str, str]:
    return {
        "os_name": os.name,
        "sys_platform": sys.platform,
        "platform_machine": platform.machine(),
        "platform_python_implementation": platform.python_implementation(),
        "platform_release": platform.release(),
        "platform_system": platform.system(),
        "platform_version": platform.version(),
        "python_version": ".".join(platform.python_version_tuple()[:2]),
        "python_full_version": platform.python_version(),
        "implementation_name": sys.implementation.name,
        "implementation_version": platform.python_version(),
    }


def _version_key(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for piece in re.findall(r"\d+", value):
        parts.append(int(piece))
    return tuple(parts)


def _eval_marker_node(node: ast.AST, names: set[str]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_marker_node(node.body, names)
    if isinstance(node, ast.BoolOp):
        values = [_eval_marker_node(v, names) for v in node.values]
        if isinstance(node.op, ast.And):
            return all(values)
        return any(values)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not bool(_eval_marker_node(node.operand, names))
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        names.add(node.id)
        return _marker_environment().get(node.id, "")
    if isinstance(node, ast.Compare):
        left = _eval_marker_node(node.left, names)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = _eval_marker_node(comparator, names)
            if isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
                left_key = _version_key(str(left))
                right_key = _version_key(str(right))
                a: Any = left_key if left_key else str(left)
                b: Any = right_key if right_key else str(right)
            else:
                a, b = str(left), str(right)
            if isinstance(op, ast.Eq):
                ok = a == b
            elif isinstance(op, ast.NotEq):
                ok = a != b
            elif isinstance(op, ast.Lt):
                ok = a < b
            elif isinstance(op, ast.LtE):
                ok = a <= b
            elif isinstance(op, ast.Gt):
                ok = a > b
            elif isinstance(op, ast.GtE):
                ok = a >= b
            elif isinstance(op, ast.In):
                ok = str(left) in str(right)
            elif isinstance(op, ast.NotIn):
                ok = str(left) not in str(right)
            else:
                raise ValueError(f"unsupported marker operator: {type(op).__name__}")
            if not ok:
                return False
            left = right
        return True
    raise ValueError(f"unsupported marker node: {type(node).__name__}")


def evaluate_marker(marker: str) -> bool:
    """Evaluate a PEP 508 environment marker without optional dependencies."""
    text = marker.strip()
    if not text:
        return True
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return True
    names: set[str] = set()
    try:
        # Base installs do not activate optional extras.
        if _marker_mentions_extra(tree):
            return False
        return bool(_eval_marker_node(tree, names))
    except Exception:  # noqa: BLE001 - conservative fallback for unknown markers
        return True


def _marker_mentions_extra(node: ast.AST) -> bool:
    return any(
        isinstance(child, ast.Name) and child.id == "extra" for child in ast.walk(node)
    )


# -- requirement / distribution collection -----------------------------------


_REQ_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def parse_requirement(raw: str) -> tuple[str, str] | None:
    text = raw.strip()
    if not text or text.startswith("#") or text.startswith("-"):
        return None
    requirement, _, marker = text.partition(";")
    match = _REQ_NAME_RE.match(requirement)
    if not match:
        return None
    return canonicalize_name(match.group(1)), marker.strip()


def read_requirement_names(path: Path, seen: set[Path] | None = None) -> list[str]:
    seen = seen or set()
    resolved = path.resolve()
    if resolved in seen or not resolved.is_file():
        return []
    seen.add(resolved)
    names: list[str] = []
    for line in resolved.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith(("-r ", "--requirement ")):
            nested = stripped.split(maxsplit=1)[1].strip()
            names.extend(read_requirement_names(resolved.parent / nested, seen))
            continue
        parsed = parse_requirement(stripped)
        if parsed is None:
            continue
        name, marker = parsed
        if marker and not evaluate_marker(marker):
            continue
        names.append(name)
    return names


def python_runtime_distributions(
    root: Path = ROOT, requirements: Path | None = None
) -> dict[str, dict[str, Any]]:
    """Resolve the installed runtime dependency closure for requirements.txt."""
    req_path = requirements or (root / "requirements.txt")
    roots = read_requirement_names(req_path)
    resolved: dict[str, dict[str, Any]] = {}
    pending = list(roots)
    while pending:
        name = pending.pop(0)
        if name in resolved:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError as exc:
            raise ReleaseError(
                f"Python runtime dependency {name!r} is not installed; "
                f"run `python -m pip install -r {req_path.name}` first"
            ) from exc
        display_name = dist.metadata.get("Name") or name
        info: dict[str, Any] = {
            "name": display_name,
            "key": canonicalize_name(display_name),
            "version": dist.version,
            "dist": dist,
            "requires": list(dist.requires or []),
        }
        resolved[name] = info
        for raw in info["requires"]:
            parsed = parse_requirement(raw)
            if parsed is None:
                continue
            dep, marker = parsed
            if marker and not evaluate_marker(marker):
                continue
            if dep not in resolved:
                pending.append(dep)
    return dict(sorted(resolved.items(), key=lambda item: item[1]["key"]))


# -- license identification ---------------------------------------------------


def classify_license_text(text: str) -> str | None:
    if not text:
        return None
    stripped = text.strip()
    if not stripped or stripped.upper() in {"UNKNOWN", "NONE"}:
        return None
    low = stripped.lower()
    if "mit-cmu" in low:
        return "MIT-CMU"
    if "apache" in low:
        return "Apache-2.0"
    if "mozilla public license" in low or "mpl-2.0" in low:
        return "MPL-2.0"
    if "python software foundation" in low or "psfl" in low:
        return "PSF-2.0"
    if re.search(r"\bisc\b", low) and len(stripped) < 200:
        return "ISC"
    if "bsd" in low:
        if "2-clause" in low or "simplified" in low:
            return "BSD-2-Clause"
        return "BSD-3-Clause"
    if low in {"mit", "mit license", "mit licence"} or "mit license" in low[:120]:
        return "MIT"
    if "unlicense" in low:
        return "Unlicense"
    if "redistribution and use in source and binary forms" in low:
        if "neither the name" in low:
            return "BSD-3-Clause"
        return "BSD-2-Clause"
    if "permission is hereby granted, free of charge" in low:
        return "MIT"
    return None


def _license_files_for_dist(dist: Any) -> list[Path]:
    paths: list[Path] = []
    for entry in dist.files or []:
        name = Path(str(entry)).name
        if not _LICENSE_FILE_RE.match(name):
            continue
        try:
            path = Path(dist.locate_file(entry))
        except Exception:  # noqa: BLE001 - broken metadata should not abort
            continue
        if path.is_file():
            paths.append(path)
    return paths


def python_license_expression(dist: Any) -> str:
    """Return an SPDX-ish expression for an installed distribution."""
    expr = (dist.metadata.get("License-Expression") or "").strip()
    if expr and expr.upper() not in {"UNKNOWN", "NONE"} and expr != "UNKNOWN":
        return expr
    classifiers = dist.metadata.get_all("Classifier") or []
    found: list[str] = []
    for classifier in classifiers:
        mapped = _CLASSIFIER_LICENSES.get(classifier.strip())
        if mapped and mapped not in found:
            found.append(mapped)
    if found:
        return " OR ".join(found)
    raw = (dist.metadata.get("License") or "").strip()
    classified = classify_license_text(raw)
    if classified:
        return classified
    # Last resort: inspect the packaged license files for recognizable text.
    for path in _license_files_for_dist(dist):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        classified = classify_license_text(text[:4000])
        if classified:
            return classified
    return "UNKNOWN"


def python_license_files(dist: Any) -> list[Path]:
    return _license_files_for_dist(dist)


def normalize_license_expression(expression: str) -> str:
    text = expression.strip()
    # Legacy Rust manifests use "/" between alternatives (MIT/Apache-2.0).
    return re.sub(r"\s*/\s*", " OR ", text)


# -- SPDX-like expression evaluation -----------------------------------------


_TOKEN_RE = re.compile(r"\s*(\(|\)|\bAND\b|\bOR\b|\bWITH\b|[A-Za-z0-9][A-Za-z0-9.+-]*)")


def _tokenize_spdx(expression: str) -> list[str]:
    tokens: list[str] = []
    pos = 0
    text = expression.strip()
    while pos < len(text):
        match = _TOKEN_RE.match(text, pos)
        if not match:
            return []
        tokens.append(match.group(1))
        pos = match.end()
    return tokens


class _SpdxParser:
    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.index = 0

    def _peek(self) -> str | None:
        if self.index >= len(self.tokens):
            return None
        return self.tokens[self.index]

    def _take(self) -> str:
        token = self.tokens[self.index]
        self.index += 1
        return token

    def parse(self) -> Any:
        node = self.parse_or()
        if self.index != len(self.tokens):
            raise ValueError("trailing tokens")
        return node

    def parse_or(self) -> Any:
        node = self.parse_and()
        while self._peek() == "OR":
            self._take()
            node = ("or", node, self.parse_and())
        return node

    def parse_and(self) -> Any:
        node = self.parse_with()
        while self._peek() == "AND":
            self._take()
            node = ("and", node, self.parse_with())
        return node

    def parse_with(self) -> Any:
        token = self._peek()
        if token is None:
            raise ValueError("unexpected end")
        if token == "(":
            self._take()
            node = self.parse_or()
            if self._peek() != ")":
                raise ValueError("missing )")
            self._take()
            return node
        if token in {"AND", "OR", "WITH", ")"}:
            raise ValueError(f"unexpected token {token}")
        base = self._take()
        if self._peek() == "WITH":
            self._take()
            exception = self._peek()
            if exception is None or exception in {"AND", "OR", "WITH", "(", ")"}:
                raise ValueError("missing exception")
            self._take()
            return ("with", base, exception)
        return ("id", base)


def _eval_spdx_node(node: Any, allowed: set[str], exceptions: set[str]) -> bool:
    kind = node[0]
    if kind == "id":
        return node[1].lower() in allowed
    if kind == "with":
        return node[1].lower() in allowed and node[2].lower() in exceptions
    if kind == "and":
        return _eval_spdx_node(node[1], allowed, exceptions) and _eval_spdx_node(
            node[2], allowed, exceptions
        )
    if kind == "or":
        return _eval_spdx_node(node[1], allowed, exceptions) or _eval_spdx_node(
            node[2], allowed, exceptions
        )
    return False


def evaluate_spdx(
    expression: str,
    allowed: frozenset[str] = ALLOWED_LICENSES,
    exceptions: frozenset[str] = ALLOWED_EXCEPTIONS,
) -> bool:
    """Return True if an SPDX-like expression permits an allowed license."""
    text = normalize_license_expression(expression)
    tokens = _tokenize_spdx(text)
    if not tokens:
        return False
    try:
        tree = _SpdxParser(tokens).parse()
    except (ValueError, IndexError):
        return False
    return _eval_spdx_node(
        tree, {item.lower() for item in allowed}, {item.lower() for item in exceptions}
    )


def spdx_expression_ids(expression: str) -> list[str]:
    """Collect license identifiers referenced by an expression."""
    text = normalize_license_expression(expression)
    tokens = _tokenize_spdx(text)
    ids: list[str] = []
    previous = ""
    for token in tokens:
        if token in {"(", ")", "AND", "OR"}:
            previous = token
            continue
        if token == "WITH":
            previous = token
            continue
        if previous == "WITH":
            previous = token
            continue
        if token not in ids:
            ids.append(token)
        previous = token
    return ids


# -- Cargo metadata -----------------------------------------------------------


def cargo_metadata(root: Path = ROOT, *, offline: bool = False) -> dict[str, Any]:
    command = ["cargo", "metadata", "--format-version", "1", "--locked"]
    if offline:
        command.append("--offline")
    try:
        proc = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ReleaseError(
            "cargo is not available; install the Rust toolchain or pass --skip-rust"
        ) from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise ReleaseError(f"cargo metadata failed: {detail}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ReleaseError(f"could not parse cargo metadata: {exc}") from exc


def rust_packages(metadata_json: dict[str, Any]) -> list[dict[str, Any]]:
    """Return normalized Cargo package records sorted by name/version."""
    workspace_ids = set(metadata_json.get("workspace_members") or [])
    packages: list[dict[str, Any]] = []
    for package in metadata_json.get("packages") or []:
        expression = package.get("license") or "UNKNOWN"
        packages.append(
            {
                "name": str(package.get("name") or ""),
                "version": str(package.get("version") or ""),
                "license": str(expression),
                "repository": str(package.get("repository") or ""),
                "homepage": str(package.get("homepage") or ""),
                "authors": list(package.get("authors") or []),
                "manifest_path": str(package.get("manifest_path") or ""),
                "source": str(package.get("source") or "workspace"),
                "workspace": package.get("id") in workspace_ids,
            }
        )
    packages.sort(key=lambda item: (item["name"].lower(), item["version"]))
    return packages


def rust_license_files(package: dict[str, Any]) -> list[Path]:
    manifest = package.get("manifest_path")
    if not manifest:
        return []
    directory = Path(manifest).parent
    if not directory.is_dir():
        return []
    paths: list[Path] = []
    for before in sorted(directory.iterdir()):
        if not before.is_file():
            continue
        if _LICENSE_FILE_RE.match(before.name):
            paths.append(before)
    return paths
