"""TUXEDO Control Center (tccd), 3-level mode LED, and GNOME hardware switches."""

import json
import os
import subprocess
from typing import Any

DBUS_SERVICE = "com.tuxedocomputers.tccd"
DBUS_PATH = "/com/tuxedocomputers/tccd"
DBUS_IFACE = "com.tuxedocomputers.tccd"
LED_HELPER = "/usr/bin/monster-mode-led" if os.path.isfile("/usr/bin/monster-mode-led") else "/usr/local/bin/monster-mode-led"

PROFILE_LED_MAP = {
    "custom_silent_profile": 1,
    "custom_cool_profile": 2,
    "custom_freezy_profile": 3,
}


def _busctl_json(method: str, *args: str) -> Any:
    cmd = ["busctl", "--json=short", "call", DBUS_SERVICE, DBUS_PATH, DBUS_IFACE, method, *args]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=2.5, check=True)
    data = json.loads(res.stdout).get("data", [])
    return data[0] if data else None


class TuxedoController:
    """Interfaces with tccd over system D-Bus plus GNOME gsettings and mode LED helper."""

    def get_active_profile_fast(self) -> dict[str, str]:
        try:
            active_raw = _busctl_json("GetActiveProfileJSON")
            if active_raw:
                active = json.loads(active_raw)
                return {
                    "active_profile_id": active.get("id", ""),
                    "active_profile_name": active.get("name", ""),
                }
        except Exception:
            pass
        return {"active_profile_id": "", "active_profile_name": ""}

    def get_status(self) -> dict[str, Any]:
        active_profile: dict[str, Any] = {}
        profiles: list[dict[str, Any]] = []
        charging_profiles: list[str] = []
        current_charging = "balanced"
        fn_lock_supported = False
        fn_lock_status = False
        tccd_online = True

        try:
            active_raw = _busctl_json("GetActiveProfileJSON")
            if active_raw:
                active_profile = json.loads(active_raw)
            prof_raw = _busctl_json("GetProfilesJSON")
            if prof_raw:
                profiles = json.loads(prof_raw)
            chg_avail = _busctl_json("GetChargingProfilesAvailable")
            if chg_avail:
                charging_profiles = json.loads(chg_avail)
            current_charging = _busctl_json("GetCurrentChargingProfile") or "balanced"
            fn_lock_supported = bool(_busctl_json("GetFnLockSupported"))
            fn_lock_status = bool(_busctl_json("GetFnLockStatus"))
        except Exception:
            tccd_online = False

        touchpad_enabled = True
        try:
            res = subprocess.run(
                ["gsettings", "get", "org.gnome.desktop.peripherals.touchpad", "send-events"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=True,
            )
            touchpad_enabled = "disabled" not in res.stdout.strip()
        except Exception:
            pass

        compact_profiles = []
        for p in profiles:
            pid = p.get("id", "")
            if pid.startswith("__legacy_"):
                continue
            fan = p.get("fan", {})
            cpu = p.get("cpu", {})
            compact_profiles.append(
                {
                    "id": pid,
                    "name": p.get("name", ""),
                    "description": p.get("description", ""),
                    "fan_min": fan.get("minimumFanspeed", 0),
                    "fan_max": fan.get("maximumFanspeed", 100),
                    "fan_profile": fan.get("fanProfile", ""),
                    "epp": cpu.get("energyPerformancePreference", ""),
                    "max_mhz": round(cpu.get("scalingMaxFrequency", 0) / 1000.0),
                    "led_level": PROFILE_LED_MAP.get(pid, 2),
                }
            )

        return {
            "tccd_online": tccd_online,
            "active_profile_id": active_profile.get("id", ""),
            "active_profile_name": active_profile.get("name", ""),
            "profiles": compact_profiles,
            "charging_profiles": charging_profiles,
            "current_charging_profile": current_charging,
            "fn_lock_supported": fn_lock_supported,
            "fn_lock_enabled": fn_lock_status,
            "touchpad_enabled": touchpad_enabled,
            "led_helper_installed": os.access(LED_HELPER, os.X_OK),
        }

    def set_profile(self, profile_id: str) -> dict[str, Any]:
        led_level = PROFILE_LED_MAP.get(profile_id, 2)
        if os.access(LED_HELPER, os.X_OK):
            subprocess.run(["sudo", "-n", LED_HELPER, str(led_level)], capture_output=True, check=False)

        ok = bool(_busctl_json("SetTempProfileById", "s", profile_id))
        return {"ok": ok, "profile_id": profile_id, "led_level": led_level}

    def set_charging_profile(self, profile: str) -> dict[str, Any]:
        ok = bool(_busctl_json("SetChargingProfile", "s", profile))
        return {"ok": ok, "charging_profile": profile}

    def set_fn_lock(self, enabled: bool) -> dict[str, Any]:
        ok = bool(_busctl_json("SetFnLockStatus", "b", "true" if enabled else "false"))
        return {"ok": ok, "fn_lock_enabled": enabled}

    def set_touchpad(self, enabled: bool) -> dict[str, Any]:
        val = "enabled" if enabled else "disabled"
        subprocess.run(
            ["gsettings", "set", "org.gnome.desktop.peripherals.touchpad", "send-events", val],
            check=True,
            timeout=2.0,
        )
        return {"ok": True, "touchpad_enabled": enabled}
