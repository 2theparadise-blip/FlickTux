#!/usr/bin/env bash
# ==============================================================================
# FlickTux (flktux) Installer for Linux Mint / Ubuntu
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="/opt/flicktux"
BIN_DIR="/usr/local/bin"
DESKTOP_APPS="/usr/share/applications"

echo "=================================================================="
echo "Installing FlickTux (flktux)..."
echo "=================================================================="

# Check sudo
if [ "$(id -u)" -ne 0 ]; then
    echo "[!] This installer requires root privileges. Please run with sudo."
    exec sudo bash "$0" "$@"
fi

# 1. Install dependencies
echo "[*] Checking and installing system dependencies..."
REQUIRED_PKGS=(python3 python3-gi python3-gi-cairo python3-xlib gir1.2-gtk-3.0 xdotool xclip xinput)
OPTIONAL_PKGS=(zinnia-utils tegaki-zinnia-japanese xserver-xorg-input-wacom touchegg)
FAILED_OPTIONAL_PKGS=()
INSTALL_WARNINGS=0

if ! apt-get update -qq; then
    echo "[!] Error: 'apt-get update' failed. Please check your network or apt sources and retry." >&2
    exit 1
fi
if ! apt-get install -y -qq "${REQUIRED_PKGS[@]}"; then
    echo "[!] Error: Failed to install required packages (${REQUIRED_PKGS[*]})." >&2
    exit 1
fi
for pkg in "${OPTIONAL_PKGS[@]}"; do
    if ! apt-get install -y -qq "${pkg}" >/dev/null 2>&1; then
        FAILED_OPTIONAL_PKGS+=("${pkg}")
    fi
done
if [ "${#FAILED_OPTIONAL_PKGS[@]}" -gt 0 ]; then
    echo "[!] Warning: Optional packages could not be installed: ${FAILED_OPTIONAL_PKGS[*]}" >&2
    echo "    Related optional features (handwriting / Wacom xsetwacom / Touchégg gestures) may require manual setup." >&2
    INSTALL_WARNINGS=$((INSTALL_WARNINGS + 1))
fi

# 2. Deploy source to /opt/flicktux
echo "[*] Copying files to ${INSTALL_DIR}..."
mkdir -p "${INSTALL_DIR}"
if [ "${SCRIPT_DIR}" != "${INSTALL_DIR}" ]; then
    cp -r "${SCRIPT_DIR}/flktux" "${INSTALL_DIR}/"
    [ -d "${SCRIPT_DIR}/bin" ] && cp -r "${SCRIPT_DIR}/bin" "${INSTALL_DIR}/"
    [ -d "${SCRIPT_DIR}/assets" ] && cp -r "${SCRIPT_DIR}/assets" "${INSTALL_DIR}/"
    [ -d "${SCRIPT_DIR}/desktop" ] && cp -r "${SCRIPT_DIR}/desktop" "${INSTALL_DIR}/"
    [ -d "${SCRIPT_DIR}/configs" ] && cp -r "${SCRIPT_DIR}/configs" "${INSTALL_DIR}/"
    [ -d "${SCRIPT_DIR}/udev" ] && cp -r "${SCRIPT_DIR}/udev" "${INSTALL_DIR}/"
fi
# Deploy built Rust native binary (if present) alongside launcher as flktux-rs
if [ -f "${SCRIPT_DIR}/target/release/flktux" ]; then
    echo "[*] Installing built Rust native binary to ${INSTALL_DIR}/bin/flktux-rs..."
    install -m 0755 "${SCRIPT_DIR}/target/release/flktux" "${INSTALL_DIR}/bin/flktux-rs"
fi
chmod -R a+rX "${INSTALL_DIR}"
[ -f "${INSTALL_DIR}/bin/flktux" ] && chmod a+rx "${INSTALL_DIR}/bin/flktux"
[ -f "${INSTALL_DIR}/bin/flktux-rs" ] && chmod a+rx "${INSTALL_DIR}/bin/flktux-rs"
[ -f "${INSTALL_DIR}/bin/flktux-settings" ] && chmod a+rx "${INSTALL_DIR}/bin/flktux-settings"

# 3. Install Icon to system paths (Standard Linux Mint / XDG icon theme hierarchy)
echo "[*] Installing application icons (hicolor 16x16 to 512x512 & pixmaps)..."
mkdir -p /usr/share/pixmaps /usr/share/icons/hicolor
if [ -d "${INSTALL_DIR}/assets/pixmaps" ] && compgen -G "${INSTALL_DIR}/assets/pixmaps/*" >/dev/null; then
    cp -r "${INSTALL_DIR}/assets/pixmaps/." /usr/share/pixmaps/
elif [ -f "${INSTALL_DIR}/assets/icon.png" ]; then
    cp "${INSTALL_DIR}/assets/icon.png" /usr/share/pixmaps/flicktux.png
fi

if [ -d "${INSTALL_DIR}/assets/icons/hicolor" ] && compgen -G "${INSTALL_DIR}/assets/icons/hicolor/*" >/dev/null; then
    cp -r "${INSTALL_DIR}/assets/icons/hicolor/." /usr/share/icons/hicolor/
elif [ -f "${INSTALL_DIR}/assets/icon.png" ]; then
    mkdir -p /usr/share/icons/hicolor/512x512/apps
    cp "${INSTALL_DIR}/assets/icon.png" /usr/share/icons/hicolor/512x512/apps/flicktux.png
fi

# Update system icon cache so Mint/Cinnamon immediately recognizes new icons
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor 2>/dev/null || true
fi

# 4. Create symlinks in /usr/local/bin (keep flktux launcher separate from flktux-rs native binary)
echo "[*] Creating symlinks in ${BIN_DIR}..."
ln -sf "${INSTALL_DIR}/bin/flktux" "${BIN_DIR}/flktux"
ln -sf "${INSTALL_DIR}/bin/flktux-settings" "${BIN_DIR}/flktux-settings"
if [ -x "${INSTALL_DIR}/bin/flktux-rs" ]; then
    ln -sf "${INSTALL_DIR}/bin/flktux-rs" "${BIN_DIR}/flktux-rs"
fi

# 5. Install desktop launchers (Application Menu & Dock)
echo "[*] Installing application menu launchers (Applications & Dock)..."
DSRC="${SCRIPT_DIR}/desktop"
[ ! -d "${DSRC}" ] && DSRC="${INSTALL_DIR}/desktop"
cp "${DSRC}/flktux.desktop" "${DESKTOP_APPS}/flktux.desktop"
cp "${DSRC}/flktux-settings.desktop" "${DESKTOP_APPS}/flktux-settings.desktop"
chmod a+r "${DESKTOP_APPS}/flktux.desktop" "${DESKTOP_APPS}/flktux-settings.desktop"

# 6. Clean up desktop shortcuts (No icons on Desktop per user requirement)
echo "[*] Ensuring no shortcuts on user Desktop..."
TARGET_USERS=("${SUDO_USER:-}" "$(logname 2>/dev/null || true)")
BACKUP_SUFFIX="$(date +%Y%m%d%H%M%S)"
CONFIGURED_USER=""
TSRC="${SCRIPT_DIR}/configs/touchegg.conf"
[ ! -f "${TSRC}" ] && TSRC="${INSTALL_DIR}/configs/touchegg.conf"

for U in "${TARGET_USERS[@]}"; do
    if [ -n "${U}" ] && [ "${U}" != "root" ]; then
        USER_HOME="$(getent passwd "${U}" 2>/dev/null | cut -d: -f6 || true)"
        [ -z "${USER_HOME}" ] && USER_HOME="/home/${U}"
        [ ! -d "${USER_HOME}" ] && continue

        USER_UID="$(id -u "${U}" 2>/dev/null || echo 1000)"
        USER_GROUP="$(id -gn "${U}" 2>/dev/null || echo "${U}")"

        for D in "${USER_HOME}/デスクトップ" "${USER_HOME}/Desktop"; do
            if [ -d "${D}" ]; then
                rm -f "${D}/FlickTux.desktop" "${D}/ペンタブ感度設定.desktop" "${D}/flktux.desktop" "${D}/flktux-settings.desktop"
            fi
        done

        # 7. Configure F12 Global Keybinding in Cinnamon (preserve existing custom shortcuts)
        if command -v dconf >/dev/null 2>&1; then
            su - "${U}" -c "
                export DBUS_SESSION_BUS_ADDRESS=\"unix:path=/run/user/${USER_UID}/bus\"
                python3 - <<'PYEOF'
import ast, subprocess, sys

def dconf_read(path):
    r = subprocess.run(['dconf', 'read', path], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ''

def dconf_write(path, val):
    subprocess.run(['dconf', 'write', path, val], check=False, stderr=subprocess.DEVNULL)

base = '/org/cinnamon/desktop/keybindings'
raw_list = dconf_read(f'{base}/custom-list')
items = []
if raw_list:
    try:
        parsed = ast.literal_eval(raw_list)
        if isinstance(parsed, list):
            items = [str(x) for x in parsed if isinstance(x, str)]
    except Exception:
        items = []

# Reuse existing FlickTux entry if present, otherwise pick next free custom<N> slot
slot = None
for item in items:
    cmd = dconf_read(f'{base}/custom-keybindings/{item}/command')
    name = dconf_read(f'{base}/custom-keybindings/{item}/name')
    if 'flktux toggle' in cmd or 'FlickTux Toggle' in name:
        slot = item
        break

if slot is None:
    idx = 0
    while f'custom{idx}' in items:
        idx += 1
    slot = f'custom{idx}'
    items.append(slot)

formatted = '[' + ', '.join(repr(x) for x in items) + ']'
dconf_write(f'{base}/custom-keybindings/{slot}/name', \"'FlickTux Toggle'\")
dconf_write(f'{base}/custom-keybindings/{slot}/command', \"'/usr/local/bin/flktux toggle'\")
dconf_write(f'{base}/custom-keybindings/{slot}/binding', \"['F12']\")
dconf_write(f'{base}/custom-list', formatted)
PYEOF
            " 2>/dev/null || true
        fi

        # Ensure ~/.config exists with user ownership before creating subdirectories
        if [ ! -d "${USER_HOME}/.config" ]; then
            install -d -o "${U}" -g "${USER_GROUP}" "${USER_HOME}/.config"
        fi

        # 8. Configure 3-Finger Swipe Gesture (Touchégg) with automatic backup
        echo "[*] Configuring 3-finger swipe gesture for user ${U}..."
        USER_CONF="${USER_HOME}/.config/touchegg"
        install -d -o "${U}" -g "${USER_GROUP}" "${USER_CONF}"
        if [ -f "${TSRC}" ]; then
            if [ -f "${USER_CONF}/touchegg.conf" ] && ! cmp -s "${TSRC}" "${USER_CONF}/touchegg.conf"; then
                BACKUP_PATH="${USER_CONF}/touchegg.conf.bak.${BACKUP_SUFFIX}"
                cp -p "${USER_CONF}/touchegg.conf" "${BACKUP_PATH}"
                echo "    [i] Backed up existing user config to ${BACKUP_PATH}"
            fi
            cp "${TSRC}" "${USER_CONF}/touchegg.conf"
            chown "${U}:${USER_GROUP}" "${USER_CONF}/touchegg.conf"
            chmod 644 "${USER_CONF}/touchegg.conf"
        fi

        # Ensure Touchegg client autostart desktop entry for user session
        USER_AUTOSTART="${USER_HOME}/.config/autostart"
        install -d -o "${U}" -g "${USER_GROUP}" "${USER_AUTOSTART}"
        cat << 'EOF' > "${USER_AUTOSTART}/touchegg.desktop"
[Desktop Entry]
Type=Application
Name=Touchégg
Comment=Touchégg Multi-touch Gesture Daemon Client
Exec=touchegg
Hidden=false
NoDisplay=false
X-GNOME-Autostart-enabled=true
EOF
        chown "${U}:${USER_GROUP}" "${USER_AUTOSTART}/touchegg.desktop"
        CONFIGURED_USER="${U}"
        break
    fi
done

# Deploy system fallback Touchégg config even if no non-root desktop user was detected
if [ -f "${TSRC}" ]; then
    mkdir -p /etc/touchegg
    if [ -f /etc/touchegg/touchegg.conf ] && ! cmp -s "${TSRC}" /etc/touchegg/touchegg.conf; then
        cp -p /etc/touchegg/touchegg.conf "/etc/touchegg/touchegg.conf.bak.${BACKUP_SUFFIX}"
        echo "    [i] Backed up existing system config to /etc/touchegg/touchegg.conf.bak.${BACKUP_SUFFIX}"
    fi
    cp "${TSRC}" /etc/touchegg/touchegg.conf
    chmod 644 /etc/touchegg/touchegg.conf
fi

# 9. Configure /dev/uinput udev permissions (for Rust native flktux-rs emit/run)
UDEV_SRC="${SCRIPT_DIR}/udev/99-flicktux.rules"
[ ! -f "${UDEV_SRC}" ] && UDEV_SRC="${INSTALL_DIR}/udev/99-flicktux.rules"
if [ -f "${UDEV_SRC}" ]; then
    echo "[*] Installing udev rule for /dev/uinput access..."
    install -d -m 0755 /etc/udev/rules.d /etc/modules-load.d
    install -m 0644 "${UDEV_SRC}" /etc/udev/rules.d/99-flicktux.rules
    echo "uinput" > /etc/modules-load.d/flicktux-uinput.conf
    modprobe uinput 2>/dev/null || true
    if [ -n "${CONFIGURED_USER}" ] && getent group input >/dev/null 2>&1; then
        usermod -aG input "${CONFIGURED_USER}" 2>/dev/null || true
    fi
    if command -v udevadm >/dev/null 2>&1; then
        udevadm control --reload-rules 2>/dev/null || true
        udevadm trigger --subsystem-match=misc --sysname-match=uinput 2>/dev/null || true
    fi
fi

if [ -z "${CONFIGURED_USER}" ]; then
    echo "[!] Warning: No non-root target user detected; skipped per-user F12 keybinding, input group, and Touchégg user setup."
    echo "    Run via 'sudo bash install.sh' from your desktop user account to configure them automatically."
    INSTALL_WARNINGS=$((INSTALL_WARNINGS + 1))
fi

# Restart Touchégg daemon
if command -v systemctl >/dev/null 2>&1; then
    systemctl enable touchegg >/dev/null 2>&1 || true
    systemctl restart touchegg >/dev/null 2>&1 || true
fi

echo "=================================================================="
if [ "${INSTALL_WARNINGS}" -gt 0 ]; then
    echo "FlickTux (flktux) installed with ${INSTALL_WARNINGS} warning(s) (see above)."
else
    echo "FlickTux (flktux) successfully installed!"
fi
echo "   Launch via: F12 key (Global Toggle)"
echo "   Launch via: 3-Finger Swipe (Touch Gesture)"
echo "   Launch via: Plank Dock (Click FlickTux icon)"
echo "   Launch via: Application Menu (Accessories / System)"
echo "   Launch via: Terminal ('flktux toggle')"
echo "   Settings   : 'flktux-settings'"
if [ -n "${CONFIGURED_USER}" ]; then
    echo "   Note       : Log out and back in once to activate 'input' group (/dev/uinput)."
fi
echo "=================================================================="
