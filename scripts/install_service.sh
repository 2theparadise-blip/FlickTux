#!/usr/bin/env bash
# FlickTux Systemd User Service Installer for Linux Mint & Raspberry Pi (ARM64)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_SRC="${SCRIPT_DIR}/target/release/flktux"
INSTALL_DIR="/opt/flicktux"
RUST_DEST="${INSTALL_DIR}/bin/flktux-rs"

echo "=========================================================="
echo "  🐧 FlickTux: systemd User Service Setup"
echo "=========================================================="

# 1. Install Rust native binary to /opt/flicktux/bin/flktux-rs (never clobber /usr/local/bin/flktux launcher)
if [[ -f "${BIN_SRC}" ]]; then
    echo "📦 Installing Rust binary to ${RUST_DEST}..."
    sudo install -d -m 0755 "${INSTALL_DIR}/bin"
    sudo install -m 0755 "${BIN_SRC}" "${RUST_DEST}"
    sudo ln -sf "${RUST_DEST}" /usr/local/bin/flktux-rs
    # Also ensure unified launcher exists if install.sh has not been run yet
    if [[ ! -e /usr/local/bin/flktux ]] && [[ -f "${SCRIPT_DIR}/bin/flktux" ]]; then
        sudo install -m 0755 "${SCRIPT_DIR}/bin/flktux" "${INSTALL_DIR}/bin/flktux"
        sudo ln -sf "${INSTALL_DIR}/bin/flktux" /usr/local/bin/flktux
    fi
elif [[ -x /usr/local/bin/flktux-rs ]]; then
    echo "ℹ️  Using existing Rust binary at /usr/local/bin/flktux-rs."
else
    echo "❌ Error: Rust release binary not found at ${BIN_SRC} or /usr/local/bin/flktux-rs." >&2
    echo "   Build it first with: cargo build --release" >&2
    exit 1
fi

# 2. Check /dev/uinput udev rule
if [[ ! -f /etc/udev/rules.d/99-flicktux.rules ]]; then
    echo "⚠️  Notice: /etc/udev/rules.d/99-flicktux.rules not found."
    echo "   Run 'bash ${SCRIPT_DIR}/setup_udev.sh' and re-login so 'flktux-rs run' can access /dev/uinput."
fi

# 3. Setup user systemd directory
SYSTEMD_USER_DIR="${HOME}/.config/systemd/user"
mkdir -p "${SYSTEMD_USER_DIR}"

# 4. Copy service unit
SERVICE_FILE="${SCRIPT_DIR}/systemd/flicktux.service"
echo "⚙️  Installing ${SERVICE_FILE} -> ${SYSTEMD_USER_DIR}/flicktux.service..."
cp "${SERVICE_FILE}" "${SYSTEMD_USER_DIR}/flicktux.service"

# 5. Reload and enable service
echo "🔄 Reloading systemd user daemon..."
systemctl --user daemon-reload
echo "✅ Enabling flicktux.service..."
systemctl --user enable flicktux.service

echo ""
echo "🎉 FlickTux systemd service installed successfully!"
echo "Commands to manage FlickTux:"
echo "  - Start now : systemctl --user start flicktux.service"
echo "  - Stop now  : systemctl --user stop flicktux.service"
echo "  - Status    : systemctl --user status flicktux.service"
echo "  - Logs      : journalctl --user -u flicktux.service -f"
echo "=========================================================="
