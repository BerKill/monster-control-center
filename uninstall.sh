#!/usr/bin/env bash
set -euo pipefail

# Monster Control Center (Linux Edition) — Uninstaller

INSTALL_DIR="$HOME/.local/share/monster-control-center"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
ICON_ROOT="$HOME/.local/share/icons/hicolor"
SYSTEMD_USER_DIR="$HOME/.config/systemd/user"
AUTOSTART_DIR="$HOME/.config/autostart"

echo "==> Servisler durduruluyor..."
systemctl --user disable --now monster-control-daemon.service >/dev/null 2>&1 || true
systemctl --user disable --now tuxedo-touchpad-switch.service >/dev/null 2>&1 || true

echo "==> Kullanıcı dosyaları kaldırılıyor..."
rm -rf "$INSTALL_DIR"
rm -f "$BIN_DIR/monster-control-center" "$BIN_DIR/cycle-tcc-mode.sh"
rm -f "$APPS_DIR/com.monster.ControlCenter.desktop" "$APPS_DIR/monster-control-center.desktop"
rm -f "$SYSTEMD_USER_DIR/monster-control-daemon.service" "$SYSTEMD_USER_DIR/tuxedo-touchpad-switch.service"
rm -f "$AUTOSTART_DIR/tuxedo-control-center-tray.desktop" "$AUTOSTART_DIR/tuxedo-touchpad-switch.desktop"

for size in 16 24 32 48 64 128 256; do
  rm -f "$ICON_ROOT/${size}x${size}/apps/com.monster.ControlCenter.png" \
        "$ICON_ROOT/${size}x${size}/apps/monster-control-center.png"
done
rm -f "$ICON_ROOT/scalable/apps/com.monster.ControlCenter.svg" \
      "$ICON_ROOT/scalable/apps/monster-control-center.svg"

systemctl --user daemon-reload
gtk-update-icon-cache -f -t "$ICON_ROOT" >/dev/null 2>&1 || true
update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true

if [[ "${1:-}" == "--purge-system" ]]; then
  echo "==> Sistem (root) dosyaları kaldırılıyor..."
  sudo rm -f /usr/local/bin/monster-mode-led /etc/sudoers.d/monster-mode-led /etc/udev/rules.d/99-monster-ite-rgb.rules
  sudo udevadm control --reload-rules || true
fi

echo "Kaldırma tamamlandı. (Ayar dosyanız ~/.config/monster-control-center/ korundu.)"
