#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${SCRIPT_DIR}/venv"

if [ ! -x "${VENV_DIR}/bin/python" ]; then
    echo "==> Virtual environment not found; running setup.sh first..."
    bash "${SCRIPT_DIR}/setup.sh"
fi

echo "==> Installing PyInstaller inside venv..."
"${VENV_DIR}/bin/python" -m pip install --upgrade pyinstaller

echo "==> Building LinuxClipPull standalone Linux binary..."
cd "${SCRIPT_DIR}"
"${VENV_DIR}/bin/python" -m PyInstaller \
    --noconfirm \
    --clean \
    --onefile \
    --windowed \
    --name "LinuxClipPull" \
    --icon "ui/assets/icon.png" \
    --add-data "ui/assets:ui/assets" \
    --exclude-module PySide6.QtWebEngineCore \
    --exclude-module PySide6.QtWebEngineWidgets \
    --exclude-module PySide6.QtWebEngineQuick \
    --exclude-module PySide6.QtPdf \
    --exclude-module PySide6.QtPdfWidgets \
    --exclude-module PySide6.Qt3DCore \
    --exclude-module PySide6.Qt3DRender \
    --exclude-module PySide6.QtQuick \
    --exclude-module PySide6.QtQml \
    --exclude-module PySide6.QtDesigner \
    main.py

echo ""
echo "==> Installing desktop entry and application icon..."
APP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/512x512/apps"
mkdir -p "${APP_DIR}" "${ICON_DIR}"
cp "${SCRIPT_DIR}/ui/assets/icon.png" "${ICON_DIR}/linuxclippull.png"

cat > "${APP_DIR}/linuxclippull.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=LinuxClipPull
Comment=Native Linux video downloader and visual range trimmer powered by yt-dlp and FFmpeg
Exec=${SCRIPT_DIR}/dist/LinuxClipPull
Icon=${ICON_DIR}/linuxclippull.png
Terminal=false
Categories=AudioVideo;Video;Network;
StartupWMClass=linuxclippull
EOF
chmod +x "${APP_DIR}/linuxclippull.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APP_DIR}" 2>/dev/null || true
fi

echo ""
echo "==> Build complete!"
echo "Standalone executable: ${SCRIPT_DIR}/dist/LinuxClipPull"
echo "Desktop launcher:      ${APP_DIR}/linuxclippull.desktop"
