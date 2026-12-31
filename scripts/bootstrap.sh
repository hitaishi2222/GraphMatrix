#!/bin/sh
# GraphMatrix developer bootstrap (POSIX shell).
#
# Creates/uses a virtual environment, installs `-e ".[dev]"`, checks the Rust
# toolchain and native UI system libraries with actionable messages, runs the
# Python checks, and builds the release UI when prerequisites are available.
#
# Overrides:
#   PYTHON=python3.12             base interpreter for creating the venv
#   VENV_DIR=.venv                virtual environment directory
#   GRAPHMATRIX_BOOTSTRAP_SKIP_CHECKS=1   skip pytest/ruff/ty
#   GRAPHMATRIX_BOOTSTRAP_SKIP_BUILD=1    skip cargo build

set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

say() { printf '%s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die() {
    printf 'error: %s\n' "$*" >&2
    exit 1
}

# ---------------------------------------------------------------------------
# Python + virtual environment
# ---------------------------------------------------------------------------
PYTHON_BIN=${PYTHON:-python3}
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    if [ "$PYTHON_BIN" = "python3" ] && command -v python >/dev/null 2>&1; then
        PYTHON_BIN=python
    else
        die "Python 3.10+ not found (tried '$PYTHON_BIN'). Install Python 3.10 or newer and re-run, or set PYTHON=/path/to/python."
    fi
fi

PY_VERSION=$("$PYTHON_BIN" -c 'import sys; print(".".join(str(v) for v in sys.version_info[:3]))' 2>/dev/null || true)
if [ -z "$PY_VERSION" ]; then
    die "Could not run '$PYTHON_BIN'. Install Python 3.10 or newer and re-run."
fi
if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
    die "Python 3.10+ is required; '$PYTHON_BIN' is Python $PY_VERSION. Install a newer Python or set PYTHON=/path/to/python3.10+."
fi
say "Using Python $PY_VERSION ($PYTHON_BIN)"

VENV_DIR=${VENV_DIR:-.venv}
if [ -x "$VENV_DIR/bin/python" ]; then
    VENV_PY="$VENV_DIR/bin/python"
elif [ -x "$VENV_DIR/Scripts/python.exe" ]; then
    VENV_PY="$VENV_DIR/Scripts/python.exe"
else
    say "Creating virtual environment in $VENV_DIR"
    "$PYTHON_BIN" -m venv "$VENV_DIR" || die "Could not create venv at $VENV_DIR. Install the Python venv module (e.g. python3-venv on Debian/Ubuntu) and re-run."
    if [ -x "$VENV_DIR/bin/python" ]; then
        VENV_PY="$VENV_DIR/bin/python"
    elif [ -x "$VENV_DIR/Scripts/python.exe" ]; then
        VENV_PY="$VENV_DIR/Scripts/python.exe"
    else
        die "Virtual environment was created at $VENV_DIR but no Python executable was found."
    fi
fi

say "Installing project in editable mode: pip install -e \".[dev]\""
"$VENV_PY" -m pip install --upgrade pip >/dev/null || die "pip upgrade failed in $VENV_DIR."
if ! "$VENV_PY" -m pip install -e ".[dev]"; then
    die "Dependency installation failed. Fix the pip error above (network/compiler issue) and re-run $0."
fi

# ---------------------------------------------------------------------------
# Rust toolchain
# ---------------------------------------------------------------------------
if ! command -v cargo >/dev/null 2>&1 || ! command -v rustc >/dev/null 2>&1; then
    die "Rust/Cargo not found. Install Rust with rustup (the workspace pins Rust 1.95.0 in rust-toolchain.toml): curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh, then open a new shell or source \$HOME/.cargo/env and re-run $0."
fi

REQUIRED_RUST=1.95.0
if [ -f rust-toolchain.toml ]; then
    TOOLCHAIN_CHANNEL=$(sed -n 's/^[[:space:]]*channel[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' rust-toolchain.toml | head -n 1)
    case "$TOOLCHAIN_CHANNEL" in
        [0-9]*.[0-9]*) REQUIRED_RUST=$TOOLCHAIN_CHANNEL ;;
    esac
fi
RUST_VERSION=$(rustc --version | awk '{print $2}')
RUST_MAJOR=${RUST_VERSION%%.*}
RUST_REST=${RUST_VERSION#*.}
RUST_MINOR=${RUST_REST%%.*}
REQ_MAJOR=${REQUIRED_RUST%%.*}
REQ_REST=${REQUIRED_RUST#*.}
REQ_MINOR=${REQ_REST%%.*}
case "$RUST_MAJOR:$REQ_MAJOR" in
    *[!0-9:]*|:*) warn "Could not parse Rust version '$RUST_VERSION' vs required '$REQUIRED_RUST'; continuing." ;;
    *)
        if [ "$RUST_MAJOR" -lt "$REQ_MAJOR" ] || { [ "$RUST_MAJOR" -eq "$REQ_MAJOR" ] && [ "$RUST_MINOR" -lt "$REQ_MINOR" ]; }; then
            die "Rust $RUST_VERSION is older than the pinned toolchain $REQUIRED_RUST in rust-toolchain.toml. Run 'rustup toolchain install $REQUIRED_RUST' (or 'rustup update stable') and re-run $0."
        fi
        ;;
esac
say "Using Rust $RUST_VERSION (required $REQUIRED_RUST via rust-toolchain.toml)"

# ---------------------------------------------------------------------------
# System libraries
# ---------------------------------------------------------------------------
OS_NAME=$(uname -s 2>/dev/null || echo unknown)
case "$OS_NAME" in
    Linux)
        if ! command -v pkg-config >/dev/null 2>&1; then
            die "pkg-config is required to build the native UI.
  Ubuntu/Debian: sudo apt-get update && sudo apt-get install -y pkg-config libfontconfig1-dev libwayland-dev libxkbcommon-dev libxkbcommon-x11-dev libegl1 libgl1-mesa-dev libdbus-1-3 libglib2.0-0
  Fedora:        sudo dnf install -y pkgconf-pkg-config fontconfig-devel wayland-devel libxkbcommon-devel libxkbcommon-x11-devel mesa-libEGL-devel mesa-libGL-devel dbus-devel glib2
Install the packages for your distribution and re-run $0."
        fi
        MISSING=""
        for mod in fontconfig xkbcommon xkbcommon-x11 wayland-client; do
            if ! pkg-config --exists "$mod" 2>/dev/null; then
                MISSING="$MISSING $mod"
            fi
        done
        if command -v ldconfig >/dev/null 2>&1; then
            for lib in libEGL.so.1 libGL.so.1 libdbus-1.so.3 libglib-2.0.so.0; do
                if ! ldconfig -p 2>/dev/null | grep -F "$lib" >/dev/null 2>&1; then
                    MISSING="$MISSING $lib"
                fi
            done
        fi
        if [ -n "$MISSING" ]; then
            die "Missing native UI build/runtime libraries:$MISSING
  Ubuntu/Debian: sudo apt-get update && sudo apt-get install -y pkg-config libfontconfig1-dev libwayland-dev libxkbcommon-dev libxkbcommon-x11-dev libegl1 libgl1-mesa-dev libdbus-1-3 libglib2.0-0
  Fedora:        sudo dnf install -y pkgconf-pkg-config fontconfig-devel wayland-devel libxkbcommon-devel libxkbcommon-x11-devel mesa-libEGL-devel mesa-libGL-devel dbus-devel glib2
Install the packages for your distribution and re-run $0."
        fi
        if ! command -v rsvg-convert >/dev/null 2>&1; then
            warn "rsvg-convert not found (optional): PNG/SVG/JPEG/TIFF export works; native PDF/EPS export needs librsvg2-bin (Ubuntu/Debian) or librsvg2-tools (Fedora), or set GRAPHMATRIX_RSVG."
        fi
        ;;
    Darwin)
        if ! command -v clang >/dev/null 2>&1 || ! xcode-select -p >/dev/null 2>&1; then
            die "Xcode Command Line Tools are required on macOS: run 'xcode-select --install', accept the prompt, and re-run $0."
        fi
        if ! command -v pkg-config >/dev/null 2>&1; then
            warn "pkg-config not found on macOS (optional/recommended): install with 'brew install pkg-config' if the Rust build cannot find a system library."
        fi
        if ! command -v rsvg-convert >/dev/null 2>&1; then
            warn "rsvg-convert not found (optional): native PDF/EPS export needs 'brew install librsvg', or set GRAPHMATRIX_RSVG."
        fi
        ;;
    MINGW*|MSYS*|CYGWIN*)
        warn "Windows detected in a POSIX shell. The native UI requires the Rust MSVC toolchain and Visual Studio Build Tools (Desktop development with C++ / Windows SDK). If cargo build fails, use PowerShell steps in docs/development.md."
        ;;
    *)
        warn "Unknown platform '$OS_NAME'; skipping Linux/macOS system-library checks. See docs/development.md."
        ;;
esac

# ---------------------------------------------------------------------------
# Python checks
# ---------------------------------------------------------------------------
if [ "${GRAPHMATRIX_BOOTSTRAP_SKIP_CHECKS:-0}" != "1" ]; then
    say "Running Python test suite"
    "$VENV_PY" -m pytest -q || die "Python tests failed. Fix the failure above or re-run with GRAPHMATRIX_BOOTSTRAP_SKIP_CHECKS=1 to skip checks."
    say "Running Ruff lint"
    "$VENV_PY" -m ruff check src tests || die "Ruff lint failed. Fix the findings above (or see docs/development.md)."
    say "Running Ruff format check"
    "$VENV_PY" -m ruff format --check src tests || die "Ruff format check failed. Run '$VENV_PY -m ruff format src tests' and re-run $0."
    say "Running type checks (ty)"
    "$VENV_PY" -m ty check || die "Type checks failed. Fix the findings above."
else
    say "Skipping Python checks (GRAPHMATRIX_BOOTSTRAP_SKIP_CHECKS=1)"
fi

# ---------------------------------------------------------------------------
# Native UI build
# ---------------------------------------------------------------------------
if [ "${GRAPHMATRIX_BOOTSTRAP_SKIP_BUILD:-0}" != "1" ]; then
    say "Building native UI (cargo build --release -p graphmatrix-gpui)"
    if ! cargo build --release -p graphmatrix-gpui; then
        die "Native UI build failed. Check the error above; Linux library prerequisites and per-OS notes are in docs/development.md. Re-run with GRAPHMATRIX_BOOTSTRAP_SKIP_BUILD=1 to skip the build."
    fi
    VENV_PY_ABS=$(CDPATH= cd -- "$(dirname -- "$VENV_PY")" && pwd)/$(basename -- "$VENV_PY")
    say "Running packaged-style smoke check (--smoke-test)"
    if ! GRAPHMATRIX_PYTHON="$VENV_PY_ABS" ./target/release/graphmatrix-gpui --smoke-test; then
        die "Smoke check failed. Verify the Python sidecar dependencies in $VENV_DIR and see docs/troubleshooting.md."
    fi
else
    say "Skipping native UI build (GRAPHMATRIX_BOOTSTRAP_SKIP_BUILD=1)"
fi

say ""
say "Bootstrap complete."
if [ -f "$VENV_DIR/bin/activate" ]; then
    say "  Activate: . $VENV_DIR/bin/activate"
else
    say "  Activate: . $VENV_DIR/Scripts/activate"
fi
say "  Run:      graphmatrix"
if [ "${GRAPHMATRIX_BOOTSTRAP_SKIP_BUILD:-0}" != "1" ]; then
    say "  Smoke:    ./target/release/graphmatrix-gpui --smoke-test"
fi
say "  Next:     read CONTRIBUTING.md and docs/development.md"
