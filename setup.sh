#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${SCRIPT_DIR}/venv"

echo "==> Setting up LinuxClipPull virtual environment in ${VENV_DIR}"

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is not installed or not in PATH." >&2
    exit 1
fi

if ! python3 -m venv "${VENV_DIR}" 2>/dev/null; then
    echo "Notice: python3-venv ensurepip is unavailable; bootstrapping venv with system pip..."
    rm -rf "${VENV_DIR}"
    python3 -m venv --without-pip "${VENV_DIR}"
    if command -v pip3 >/dev/null 2>&1; then
        pip3 --python "${VENV_DIR}/bin/python" install --upgrade pip
    elif command -v pip >/dev/null 2>&1; then
        pip --python "${VENV_DIR}/bin/python" install --upgrade pip
    else
        echo "Error: Neither ensurepip nor system pip is available." >&2
        echo "Please install python3-venv: sudo apt install python3-venv" >&2
        exit 1
    fi
else
    "${VENV_DIR}/bin/pip" install --upgrade pip
fi

"${VENV_DIR}/bin/pip" install -r "${SCRIPT_DIR}/requirements.txt"

echo ""
echo "==> Setup complete!"
echo "Run LinuxClipPull with:"
echo "    ${VENV_DIR}/bin/python ${SCRIPT_DIR}/main.py"
