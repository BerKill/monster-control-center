#!/usr/bin/env bash
set -euo pipefail

# Builds a clean, self-contained Debian/Ubuntu .deb package:
#   dist/monster-control-center_<VERSION>_all.deb

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${1:-1.0.0}"
PKG_NAME="monster-control-center"
OUT_DIR="$REPO_DIR/dist"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$OUT_DIR"
ROOT="$STAGE/${PKG_NAME}_${VERSION}_all"

mkdir -p \
  "$ROOT/DEBIAN" \
  "$ROOT/usr/share/$PKG_NAME" \
  "$ROOT/usr/bin" \
  "$ROOT/usr/share/applications" \
  "$ROOT/usr/share/icons/hicolor/scalable/apps" \
  "$ROOT/usr/lib/systemd/user" \
  "$ROOT/etc/udev/rules.d" \
  "$ROOT/etc/sudoers.d"

# 1. Application files
cp -a "$REPO_DIR/app.py" "$REPO_DIR/daemon.py" "$REPO_DIR/probe_lightbar.py" "$ROOT/usr/share/$PKG_NAME/"
cp -a "$REPO_DIR/backend" "$REPO_DIR/ui" "$REPO_DIR/assets" "$ROOT/usr/share/$PKG_NAME/"
find "$ROOT/usr/share/$PKG_NAME" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
chmod 0755 "$ROOT/usr/share/$PKG_NAME/app.py" "$ROOT/usr/share/$PKG_NAME/daemon.py" "$ROOT/usr/share/$PKG_NAME/probe_lightbar.py"

# 2. Global launchers & hardware helpers
cat > "$ROOT/usr/bin/monster-control-center" <<'EOF'
#!/usr/bin/env bash
export WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1
export WEBKIT_DISABLE_DMABUF_RENDERER=1
exec /usr/bin/python3 /usr/share/monster-control-center/app.py "$@"
EOF
chmod 0755 "$ROOT/usr/bin/monster-control-center"

install -m 0755 "$REPO_DIR/system/bin/monster-mode-led" "$ROOT/usr/bin/monster-mode-led"
install -m 0755 "$REPO_DIR/system/bin/cycle-tcc-mode.sh" "$ROOT/usr/bin/cycle-tcc-mode.sh"

# 3. Icons (SVG + 16..256 PNG)
/usr/bin/python3 - "$REPO_DIR/assets/monster-control-center.svg" "$ROOT/usr/share/icons/hicolor" "$ROOT/usr/share/$PKG_NAME/assets/icon-48.png" <<'PYEOF'
import os, shutil, sys
import cairo
import gi
gi.require_version("Rsvg", "2.0")
from gi.repository import Rsvg

svg_src, icon_root, icon48_dst = sys.argv[1], sys.argv[2], sys.argv[3]
scalable_dir = os.path.join(icon_root, "scalable", "apps")
os.makedirs(scalable_dir, exist_ok=True)
shutil.copy2(svg_src, os.path.join(scalable_dir, "com.monster.ControlCenter.svg"))
shutil.copy2(svg_src, os.path.join(scalable_dir, "monster-control-center.svg"))

handle = Rsvg.Handle.new_from_file(svg_src)
for size in (16, 24, 32, 48, 64, 128, 256):
    app_dir = os.path.join(icon_root, f"{size}x{size}", "apps")
    os.makedirs(app_dir, exist_ok=True)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surface)
    rect = Rsvg.Rectangle()
    rect.x, rect.y, rect.width, rect.height = 0.0, 0.0, float(size), float(size)
    handle.render_document(ctx, rect)
    out1 = os.path.join(app_dir, "com.monster.ControlCenter.png")
    out2 = os.path.join(app_dir, "monster-control-center.png")
    surface.write_to_png(out1)
    shutil.copy2(out1, out2)
    if size == 48:
        shutil.copy2(out1, icon48_dst)
PYEOF

# 4. Desktop entry
cat > "$ROOT/usr/share/applications/com.monster.ControlCenter.desktop" <<'EOF'
[Desktop Entry]
Name=Monster Control Center
Comment=Open-source Linux performance, hardware & RGB control center for Monster / TongFang laptops
Exec=/usr/bin/monster-control-center
Icon=com.monster.ControlCenter
Terminal=false
Type=Application
Categories=System;Settings;Utility;
Keywords=monster;tongfang;rgb;fan;tuxedo;control;lightbar;
StartupWMClass=com.monster.ControlCenter
StartupNotify=true
EOF
chmod 0644 "$ROOT/usr/share/applications/com.monster.ControlCenter.desktop"

# 5. Global user systemd units
sed "s|@INSTALL_DIR@|/usr/share/$PKG_NAME|g" \
  "$REPO_DIR/system/systemd/monster-control-daemon.service.in" \
  > "$ROOT/usr/lib/systemd/user/monster-control-daemon.service"
chmod 0644 "$ROOT/usr/lib/systemd/user/monster-control-daemon.service"

install -m 0644 "$REPO_DIR/system/systemd/tuxedo-touchpad-switch.service" \
  "$ROOT/usr/lib/systemd/user/tuxedo-touchpad-switch.service"

# 6. udev rules & scoped sudoers drop-in
install -m 0644 "$REPO_DIR/system/udev/99-monster-ite-rgb.rules" \
  "$ROOT/etc/udev/rules.d/99-monster-ite-rgb.rules"

cat > "$ROOT/etc/sudoers.d/monster-mode-led" <<'EOF'
%sudo ALL=(root) NOPASSWD: /usr/bin/monster-mode-led, /usr/local/bin/monster-mode-led
EOF
chmod 0440 "$ROOT/etc/sudoers.d/monster-mode-led"

# Validate sudoers syntax if visudo is installed
if command -v visudo >/dev/null 2>&1; then
  visudo -cf "$ROOT/etc/sudoers.d/monster-mode-led" >/dev/null
fi

# 7. DEBIAN/control
INSTALLED_KB="$(du -sk "$ROOT" | awk '{print $1}')"
cat > "$ROOT/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Installed-Size: ${INSTALLED_KB}
Maintainer: A. Berkil <BerKill@users.noreply.github.com>
Homepage: https://github.com/BerKill/monster-control-center
Depends: python3 (>= 3.10), python3-gi, python3-cairo, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-webkit-6.0, gir1.2-rsvg-2.0, gir1.2-gdkpixbuf-2.0, libnotify-bin, curl, pulseaudio-utils
Recommends: tuxedo-drivers, tuxedo-control-center, tuxedo-touchpad-switch
Description: Linux Control Center for Monster / TongFang / Uniwill laptops
 All-in-one performance, hardware, telemetry, and RGB control center for
 Monster Notebook and TongFang / Uniwill laptops on Linux.
 Includes 4-zone ITE 8291 keyboard & front lightbar RGB studio, PipeWire
 audio visualizer, physical Mode button & 3-level Mode LED support,
 Touchpad corner LED Wayland wrapper, background daemon, and 6-language UI.
EOF

# 8. DEBIAN/conffiles
cat > "$ROOT/DEBIAN/conffiles" <<'EOF'
/etc/udev/rules.d/99-monster-ite-rgb.rules
/etc/sudoers.d/monster-mode-led
EOF

# 9. DEBIAN/postinst
cat > "$ROOT/DEBIAN/postinst" <<'EOF'
#!/usr/bin/env bash
set -e

# Reload udev rules for ITE 8291 RGB hidraw access
if command -v udevadm >/dev/null 2>&1; then
  udevadm control --reload-rules || true
  udevadm trigger --subsystem-match=hidraw || true
fi

# Refresh icon & desktop caches
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi

# Enable user daemon globally for all desktop sessions
if command -v systemctl >/dev/null 2>&1; then
  systemctl --global enable monster-control-daemon.service >/dev/null 2>&1 || true
  if [[ -x /usr/bin/tuxedo-touchpad-switch ]]; then
    systemctl --global enable tuxedo-touchpad-switch.service >/dev/null 2>&1 || true
  fi
fi

# Configure installing desktop user's GNOME Mode keybinding, tray autostart & live daemon
TARGET_USER="${SUDO_USER:-}"
if [[ -n "$TARGET_USER" && "$TARGET_USER" != "root" ]]; then
  USER_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6 || true)"
  USER_UID="$(id -u "$TARGET_USER" || true)"
  if [[ -n "$USER_HOME" && -d "$USER_HOME" ]]; then
    AUTOSTART_DIR="$USER_HOME/.config/autostart"
    mkdir -p "$AUTOSTART_DIR"
    cat > "$AUTOSTART_DIR/tuxedo-control-center-tray.desktop" <<'AUTOEOF'
[Desktop Entry]
Type=Application
Name=TUXEDO Control Center
Hidden=true
AUTOEOF
    if [[ -x /usr/bin/tuxedo-touchpad-switch ]]; then
      cat > "$AUTOSTART_DIR/tuxedo-touchpad-switch.desktop" <<'AUTOEOF'
[Desktop Entry]
Type=Application
Name=TUXEDO Touchpad Switch
Hidden=true
AUTOEOF
    fi
    chown -R "$TARGET_USER:$TARGET_USER" "$AUTOSTART_DIR" || true

    # Start daemon & register GNOME <Super><Alt>F6 shortcut if user session bus is active
    if [[ -n "$USER_UID" && -S "/run/user/$USER_UID/bus" ]]; then
      sudo -u "$TARGET_USER" XDG_RUNTIME_DIR="/run/user/$USER_UID" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$USER_UID/bus" \
        systemctl --user daemon-reload >/dev/null 2>&1 || true
      sudo -u "$TARGET_USER" XDG_RUNTIME_DIR="/run/user/$USER_UID" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$USER_UID/bus" \
        systemctl --user restart monster-control-daemon.service >/dev/null 2>&1 || true
      if [[ -x /usr/bin/tuxedo-touchpad-switch ]]; then
        sudo -u "$TARGET_USER" XDG_RUNTIME_DIR="/run/user/$USER_UID" \
          DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$USER_UID/bus" \
          systemctl --user restart tuxedo-touchpad-switch.service >/dev/null 2>&1 || true
      fi

      if command -v gsettings >/dev/null 2>&1; then
        sudo -u "$TARGET_USER" XDG_RUNTIME_DIR="/run/user/$USER_UID" \
          DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$USER_UID/bus" \
          /usr/bin/python3 - <<'PYEOF' >/dev/null 2>&1 || true
import ast, subprocess
cmd_path = "/usr/bin/cycle-tcc-mode.sh"
schema = "org.gnome.settings-daemon.plugins.media-keys"
base = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings"
kb_schema = f"{schema}.custom-keybinding"
def gget(s, k):
    r = subprocess.run(["gsettings", "get", s, k], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""
def gset(s, k, v):
    subprocess.run(["gsettings", "set", s, k, v], check=False)
raw = gget(schema, "custom-keybindings")
paths = [] if raw.startswith("@as") or not raw else list(ast.literal_eval(raw))
target = None
for p in paths:
    if gget(f"{kb_schema}:{p}", "name").strip("'\"") == "Monster Mode Switch (TCC)" or gget(f"{kb_schema}:{p}", "binding").strip("'\"") == "<Super><Alt>F6":
        target = p
        break
if target is None:
    idx = 0
    while f"{base}/custom{idx}/" in paths:
        idx += 1
    target = f"{base}/custom{idx}/"
    paths.append(target)
    gset(schema, "custom-keybindings", "[" + ", ".join(f"'{p}'" for p in paths) + "]")
gset(f"{kb_schema}:{target}", "name", "'Monster Mode Switch (TCC)'")
gset(f"{kb_schema}:{target}", "command", f"'{cmd_path}'")
gset(f"{kb_schema}:{target}", "binding", "'<Super><Alt>F6'")
PYEOF
      fi
    fi
  fi
fi

exit 0
EOF
chmod 0755 "$ROOT/DEBIAN/postinst"

# 10. DEBIAN/prerm
cat > "$ROOT/DEBIAN/prerm" <<'EOF'
#!/usr/bin/env bash
set -e
if [[ "$1" == "remove" ]] && command -v systemctl >/dev/null 2>&1; then
  systemctl --global disable monster-control-daemon.service >/dev/null 2>&1 || true
  systemctl --global disable tuxedo-touchpad-switch.service >/dev/null 2>&1 || true
fi
exit 0
EOF
chmod 0755 "$ROOT/DEBIAN/prerm"

# 11. DEBIAN/postrm
cat > "$ROOT/DEBIAN/postrm" <<'EOF'
#!/usr/bin/env bash
set -e
if command -v udevadm >/dev/null 2>&1; then
  udevadm control --reload-rules || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
exit 0
EOF
chmod 0755 "$ROOT/DEBIAN/postrm"

DEB_PATH="$OUT_DIR/${PKG_NAME}_${VERSION}_all.deb"
chmod -R go-w "$ROOT"
chmod 0750 "$ROOT/etc/sudoers.d"
chmod 0440 "$ROOT/etc/sudoers.d/monster-mode-led"
dpkg-deb --root-owner-group --build "$ROOT" "$DEB_PATH"
echo "BUILT: $DEB_PATH ($(du -h "$DEB_PATH" | cut -f1))"
