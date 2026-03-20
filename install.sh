#!/bin/bash
# Install Sticker Maker as a desktop application
set -e

INSTALL_DIR="/opt/sticker-maker"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "Installing Sticker Maker to ${INSTALL_DIR}..."

sudo mkdir -p "${INSTALL_DIR}"
sudo cp "${SCRIPT_DIR}/dist/sticker-maker" "${INSTALL_DIR}/sticker-maker"
sudo cp "${SCRIPT_DIR}/sticker-maker.png" "${INSTALL_DIR}/sticker-maker.png"
sudo chmod +x "${INSTALL_DIR}/sticker-maker"

# Install .desktop file for all users
sudo cp "${SCRIPT_DIR}/sticker-maker.desktop" /usr/share/applications/sticker-maker.desktop

echo "Installed successfully."
echo "  Binary: ${INSTALL_DIR}/sticker-maker"
echo "  Icon:   ${INSTALL_DIR}/sticker-maker.png"
echo "  Desktop: /usr/share/applications/sticker-maker.desktop"
echo ""
echo "You can now find 'Sticker Maker' in your application menu."
echo "Or run directly: ${INSTALL_DIR}/sticker-maker"
