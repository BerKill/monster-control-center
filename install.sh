#!/usr/bin/env bash
set -euo pipefail

# Monster Control Center (Linux Edition) — All-in-One Installer
# Installs:
#   1. Monster Control Center GUI (GTK4/Libadwaita/WebKit6) & Background Daemon (port 18472 + Tray)
#   2. Custom Monster icons (SVG + 16..256 PNG) & GNOME Wayland desktop entry
#   3. Mode Button (<Super><Alt>F6) switcher script + GNOME custom shortcut
#   4. 3-level Hardware Mode LED helper (/usr/local/bin/monster-mode-led + sudoers)
#   5. Touchpad Corner LED Wayland wrapper (tuxedo-touchpad-switch.service)
#   6. ITE 8291 RGB udev rules (048d:ce00 keyboard + 048d:6005 lightbar)
#   7. Hides duplicate TUXEDO Control Center tray icon (keeps tccd running)

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="$HOME/.local/share/monster-control-center"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
ICON_ROOT="$HOME/.local/share/icons/hicolor"
SYSTEMD_USER_DIR="$HOME/.config/systemd/user"
AUTOSTART_DIR="$HOME/.config/autostart"

USER_ONLY=0
INSTALL_DEPS=0
SKIP_KEYBINDING=0

for arg in "$@"; do
  case "$arg" in
    --user-only) USER_ONLY=1 ;;
    --install-deps) INSTALL_DEPS=1 ;;
    --skip-keybinding) SKIP_KEYBINDING=1 ;;
    -h|--help)
      cat <<'EOF'
Kullanım: ./install.sh [seçenekler]

Seçenekler:
  --install-deps     Eksik Debian/Ubuntu sistem paketlerini apt ile otomatik kurar
  --user-only        Root (sudo) gerektiren mode-led / sudoers / udev adımlarını atlar
  --skip-keybinding  GNOME <Super><Alt>F6 Mod tuşu kısayolunu eklemez
  -h, --help         Bu yardımı gösterir
EOF
      exit 0
      ;;
    *)
      echo "Bilinmeyen seçenek: $arg" >&2
      exit 2
      ;;
  esac
done

echo "==> Monster Control Center (Linux Edition) kurulumu başlıyor..."

if (( INSTALL_DEPS )); then
  echo "==> Sistem bağımlılıkları kuruluyor (apt)..."
  sudo apt-get update -qq
  sudo apt-get install -y \
    python3-gi python3-cairo gir1.2-gtk-4.0 gir1.2-adw-1 \
    gir1.2-webkit-6.0 gir1.2-rsvg-2.0 gir1.2-gdkpixbuf-2.0 \
    libnotify-bin curl pulseaudio-utils desktop-file-utils gtk-update-icon-cache
fi

# Verify Python GI dependencies
if ! /usr/bin/python3 -c '
import gi, cairo
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("WebKit", "6.0")
gi.require_version("Rsvg", "2.0")
gi.require_version("GdkPixbuf", "2.0")
' 2>/dev/null; then
  echo "HATA: Gerekli Python GTK4/Adwaita/WebKit6/Rsvg paketleri eksik." >&2
  echo "Kurmak için: ./install.sh --install-deps" >&2
  exit 1
fi

echo "==> [1/6] Uygulama dosyaları kuruluyor -> $INSTALL_DIR"
mkdir -p "$INSTALL_DIR" "$BIN_DIR" "$APPS_DIR" "$SYSTEMD_USER_DIR" "$AUTOSTART_DIR"
rm -rf "$INSTALL_DIR/backend" "$INSTALL_DIR/ui" "$INSTALL_DIR/assets" "$INSTALL_DIR/system"
cp -a "$REPO_DIR/app.py" "$REPO_DIR/daemon.py" "$REPO_DIR/probe_lightbar.py" "$INSTALL_DIR/"
cp -a "$REPO_DIR/backend" "$REPO_DIR/ui" "$REPO_DIR/assets" "$REPO_DIR/system" "$INSTALL_DIR/"
find "$INSTALL_DIR" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
chmod +x "$INSTALL_DIR/app.py" "$INSTALL_DIR/daemon.py" "$INSTALL_DIR/probe_lightbar.py" \
         "$INSTALL_DIR/system/bin/monster-mode-led" "$INSTALL_DIR/system/bin/cycle-tcc-mode.sh"

echo "==> [2/6] Başlatıcı ve Mod tuşu betikleri kuruluyor -> $BIN_DIR"
cat > "$BIN_DIR/monster-control-center" <<EOF
#!/usr/bin/env bash
export WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1
export WEBKIT_DISABLE_DMABUF_RENDERER=1
exec /usr/bin/python3 "$INSTALL_DIR/app.py" "\$@"
EOF
chmod 0755 "$BIN_DIR/monster-control-center"

install -m 0755 "$INSTALL_DIR/system/bin/cycle-tcc-mode.sh" "$BIN_DIR/cycle-tcc-mode.sh"

echo "==> [3/6] Simgeler (SVG + PNG) ve masaüstü girişi kuruluyor..."
/usr/bin/python3 - "$INSTALL_DIR/assets/monster-control-center.svg" "$ICON_ROOT" "$INSTALL_DIR/assets/icon-48.png" <<'PYEOF'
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

cat > "$APPS_DIR/com.monster.ControlCenter.desktop" <<EOF
[Desktop Entry]
Name=Monster Control Center
Comment=Monster Tulpar performans, sistem monitörü ve RGB kontrol merkezi
Exec=$BIN_DIR/monster-control-center
Icon=com.monster.ControlCenter
Terminal=false
Type=Application
Categories=System;Settings;Utility;
Keywords=monster;tulpar;rgb;fan;tuxedo;control;
StartupWMClass=com.monster.ControlCenter
StartupNotify=true
EOF
rm -f "$APPS_DIR/monster-control-center.desktop"

gtk-update-icon-cache -f -t "$ICON_ROOT" >/dev/null 2>&1 || true
update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true

echo "==> [4/6] GNOME Mod tuşu kısayolu (<Super><Alt>F6) yapılandırılıyor..."
if (( ! SKIP_KEYBINDING )) && command -v gsettings >/dev/null 2>&1; then
  /usr/bin/python3 - "$BIN_DIR/cycle-tcc-mode.sh" <<'PYEOF'
import ast, subprocess, sys

cmd_path = sys.argv[1]
schema = "org.gnome.settings-daemon.plugins.media-keys"
base = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings"
kb_schema = f"{schema}.custom-keybinding"

def gget(s, k):
    r = subprocess.run(["gsettings", "get", s, k], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""

def gset(s, k, v):
    subprocess.run(["gsettings", "set", s, k, v], check=False)

raw = gget(schema, "custom-keybindings")
if raw.startswith("@as"):
    paths = []
else:
    try:
        paths = list(ast.literal_eval(raw)) if raw else []
    except Exception:
        paths = []

target_path = None
for p in paths:
    name = gget(f"{kb_schema}:{p}", "name").strip("'\"")
    binding = gget(f"{kb_schema}:{p}", "binding").strip("'\"")
    if name == "Monster Mode Switch (TCC)" or binding == "<Super><Alt>F6":
        target_path = p
        break

if target_path is None:
    idx = 0
    while f"{base}/custom{idx}/" in paths:
        idx += 1
    target_path = f"{base}/custom{idx}/"
    paths.append(target_path)
    gset(schema, "custom-keybindings", "[" + ", ".join(f"'{p}'" for p in paths) + "]")

gset(f"{kb_schema}:{target_path}", "name", "'Monster Mode Switch (TCC)'")
gset(f"{kb_schema}:{target_path}", "command", f"'{cmd_path}'")
gset(f"{kb_schema}:{target_path}", "binding", "'<Super><Alt>F6'")
print(f"    Kısayol hazır: <Super><Alt>F6 -> {cmd_path} ({target_path})")
PYEOF
fi

echo "==> [5/6] Kullanıcı systemd servisleri & Touchpad LED kuruluyor..."
sed "s|@INSTALL_DIR@|$INSTALL_DIR|g" \
  "$INSTALL_DIR/system/systemd/monster-control-daemon.service.in" \
  > "$SYSTEMD_USER_DIR/monster-control-daemon.service"

# Hide duplicate TUXEDO Control Center tray icon (keeps tccd active)
cat > "$AUTOSTART_DIR/tuxedo-control-center-tray.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=TUXEDO Control Center
Hidden=true
EOF

if [[ -x /usr/bin/tuxedo-touchpad-switch ]]; then
  cp "$INSTALL_DIR/system/systemd/tuxedo-touchpad-switch.service" \
     "$SYSTEMD_USER_DIR/tuxedo-touchpad-switch.service"
  cat > "$AUTOSTART_DIR/tuxedo-touchpad-switch.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=TUXEDO Touchpad Switch
Hidden=true
EOF
fi

systemctl --user daemon-reload
systemctl --user enable monster-control-daemon.service >/dev/null 2>&1 || true
systemctl --user restart monster-control-daemon.service

if [[ -x /usr/bin/tuxedo-touchpad-switch ]]; then
  systemctl --user enable tuxedo-touchpad-switch.service >/dev/null 2>&1 || true
  systemctl --user restart tuxedo-touchpad-switch.service || true
else
  echo "    Not: /usr/bin/tuxedo-touchpad-switch bulunamadı (Touchpad LED için tuxedo-touchpad-switch paketi gerekir)."
fi

if (( ! USER_ONLY )); then
  echo "==> [6/6] Donanım izinleri kuruluyor (Mode LED + sudoers + RGB udev kuralları)..."
  TARGET_USER="$(id -un)"
  sudo bash -s "$INSTALL_DIR/system/bin/monster-mode-led" \
              "$INSTALL_DIR/system/udev/99-monster-ite-rgb.rules" \
              "$TARGET_USER" <<'ROOTEOF'
set -euo pipefail
LED_SRC="$1"
UDEV_SRC="$2"
TARGET_USER="$3"
LED_DST="/usr/local/bin/monster-mode-led"
SUDOERS_DST="/etc/sudoers.d/monster-mode-led"
UDEV_DST="/etc/udev/rules.d/99-monster-ite-rgb.rules"

install -o root -g root -m 0755 "$LED_SRC" "$LED_DST"

TMP_SUDOERS="$(mktemp)"
printf '%s ALL=(root) NOPASSWD: %s\n' "$TARGET_USER" "$LED_DST" > "$TMP_SUDOERS"
chmod 0440 "$TMP_SUDOERS"
visudo -cf "$TMP_SUDOERS" >/dev/null
mv "$TMP_SUDOERS" "$SUDOERS_DST"
chown root:root "$SUDOERS_DST"
chmod 0440 "$SUDOERS_DST"

install -o root -g root -m 0644 "$UDEV_SRC" "$UDEV_DST"
udevadm control --reload-rules
udevadm trigger --subsystem-match=hidraw || true
ROOTEOF
  if [[ -e /dev/tuxedo_io ]]; then
    sudo -n /usr/local/bin/monster-mode-led status >/dev/null 2>&1 && echo "    Mode LED yardımcı doğrulandı."
  else
    echo "    Not: /dev/tuxedo_io bulunamadı (tuxedo-drivers kurulduğunda Mode LED otomatik çalışır)."
  fi
else
  echo "==> [6/6] --user-only seçildi; root (sudo) adımları atlandı."
fi

echo ""
echo "=========================================================="
echo "  Monster Control Center kurulumu tamamlandı!"
echo "  Başlatmak için: monster-control-center (veya Uygulamalar menüsü)"
echo "  Arka plan servisi: $(systemctl --user is-active monster-control-daemon.service || true)"
echo "=========================================================="
