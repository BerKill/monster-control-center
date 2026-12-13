#!/usr/bin/env bash
set -u

LOCK_FILE="/tmp/cycle-tcc-mode-${USER:-user}.lock"
STAMP_FILE="/tmp/cycle-tcc-mode-${USER:-user}.stamp"
DBUS_SVC="com.tuxedocomputers.tccd"
DBUS_OBJ="/com/tuxedocomputers/tccd"
LED_HELPER="/usr/bin/monster-mode-led"
[[ -x "$LED_HELPER" ]] || LED_HELPER="/usr/local/bin/monster-mode-led"
DAEMON_NOTIFY_URL="http://127.0.0.1:18472/api/hardware/profile-notify"

exec 9>"$LOCK_FILE"
flock -x 9

NOW_MS=$(date +%s%3N)
PREV_MS=0
if [[ -r "$STAMP_FILE" ]]; then
  read -r PREV_MS < "$STAMP_FILE" || PREV_MS=0
fi
if (( NOW_MS - ${PREV_MS:-0} < 150 )); then
  exit 0
fi
printf '%s\n' "$NOW_MS" > "$STAMP_FILE"

RAW=$(busctl --json=short call "$DBUS_SVC" "$DBUS_OBJ" "$DBUS_SVC" GetActiveProfileJSON 2>/dev/null || true)

case "$RAW" in
  *\"custom_silent_profile\"*)
    NEXT_ID="custom_cool_profile"
    LABEL="Cool (Dengeli)"
    DESC="Fan %30–80 • Dengeli performans"
    ICON="power-profile-balanced-symbolic"
    LED_LVL=2
    ;;
  *\"custom_cool_profile\"*)
    NEXT_ID="custom_freezy_profile"
    LABEL="Freezy (Turbo)"
    DESC="Fan %60–100 • Yüksek performans"
    ICON="power-profile-performance-symbolic"
    LED_LVL=3
    ;;
  *)
    NEXT_ID="custom_silent_profile"
    LABEL="Silent (Sessiz)"
    DESC="Fan %10–30 • Düşük CPU ısısı"
    ICON="power-profile-power-saver-symbolic"
    LED_LVL=1
    ;;
esac

/usr/bin/notify-send -a "Monster Mod" -t 2200 \
  -h string:x-canonical-private-synchronous:monster-tcc-mode \
  -i "$ICON" "Mod: $LABEL" "$DESC" >/dev/null 2>&1 &

busctl call "$DBUS_SVC" "$DBUS_OBJ" "$DBUS_SVC" SetTempProfileById s "$NEXT_ID" >/dev/null 2>&1 &

curl -fsS --noproxy 127.0.0.1 --max-time 1 -X POST -H 'Content-Type: application/json' \
  -d "{\"profile_id\":\"$NEXT_ID\"}" "$DAEMON_NOTIFY_URL" >/dev/null 2>&1 &

if [[ -x "$LED_HELPER" ]]; then
  sudo -n "$LED_HELPER" "$LED_LVL" >/dev/null 2>&1 &
fi

wait
