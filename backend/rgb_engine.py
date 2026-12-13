"""RGB animation engine, multi-zone lightbar, presets, and PipeWire Radix-2 FFT visualizer."""

import cmath
import copy
import json
import math
import os
import random
import struct
import subprocess
import threading
import time
from typing import Any

from backend.rgb_hid import IonicoRGBHardware

CONFIG_DIR = os.path.expanduser("~/.config/monster-control-center")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

# Symmetric 7-zone mapping across the 22-LED front lightbar (3-3-3-4-3-3-3).
BAR_ZONE_MAP = [0, 0, 0, 1, 1, 1, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 5, 5, 5, 6, 6, 6]

DEFAULT_PERF_SYNC_PRESETS = {
    "custom_silent_profile": "ice_blue",
    "custom_cool_profile": "ice_blue",
    "custom_freezy_profile": "turbo_fire",
}

BUILTIN_PRESETS: list[dict[str, Any]] = [
    {
        "id": "monster_green",
        "name": "Monster Yeşili",
        "builtin": True,
        "effect": "breathing",
        "brightness": 85,
        "speed": 42,
        "kb_enabled": True,
        "bar_enabled": True,
        "kb_zones": ["#00e676", "#00c853", "#00c853", "#00e676"],
        "bar_mode": "zones",
        "bar_zones": ["#00b894", "#00d977", "#00e676", "#39ff9c", "#00e676", "#00d977", "#00b894"],
        "bar_color1": "#00e676",
        "bar_color2": "#00b894",
    },
    {
        "id": "turbo_fire",
        "name": "Turbo Ateş",
        "builtin": True,
        "effect": "scanner",
        "brightness": 95,
        "speed": 68,
        "kb_enabled": True,
        "bar_enabled": True,
        "kb_zones": ["#ff1744", "#ff5252", "#ff5252", "#ff1744"],
        "bar_mode": "zones",
        "bar_zones": ["#ff1744", "#ff3d00", "#ff6d00", "#ff9100", "#ff6d00", "#ff3d00", "#ff1744"],
        "bar_color1": "#ff1744",
        "bar_color2": "#ff9100",
    },
    {
        "id": "cyber_neon",
        "name": "Cyber Neon",
        "builtin": True,
        "effect": "static",
        "brightness": 90,
        "speed": 50,
        "kb_enabled": True,
        "bar_enabled": True,
        "kb_zones": ["#00e5ff", "#7c4dff", "#ff00e5", "#00e5ff"],
        "bar_mode": "zones",
        "bar_zones": ["#00e5ff", "#2979ff", "#651fff", "#aa00ff", "#d500f9", "#ff00e5", "#00e5ff"],
        "bar_color1": "#00e5ff",
        "bar_color2": "#ff00e5",
    },
    {
        "id": "rainbow_wave",
        "name": "Gökkuşağı Dalga",
        "builtin": True,
        "effect": "wave",
        "brightness": 90,
        "speed": 55,
        "kb_enabled": True,
        "bar_enabled": True,
        "kb_zones": ["#ff1744", "#ffea00", "#00e676", "#2979ff"],
        "bar_mode": "zones",
        "bar_zones": ["#ff1744", "#ff9100", "#ffea00", "#00e676", "#00e5ff", "#2979ff", "#d500f9"],
        "bar_color1": "#00e676",
        "bar_color2": "#2979ff",
    },
    {
        "id": "music_vu",
        "name": "Müzik Ekolayzır",
        "builtin": True,
        "effect": "audio_vu",
        "brightness": 95,
        "speed": 70,
        "kb_enabled": True,
        "bar_enabled": True,
        "kb_zones": ["#00e676", "#00e5ff", "#7c4dff", "#ff1744"],
        "bar_mode": "zones",
        "bar_zones": ["#ff1744", "#7c4dff", "#00e5ff", "#00e676", "#00e5ff", "#7c4dff", "#ff1744"],
        "bar_color1": "#00e676",
        "bar_color2": "#ff1744",
    },
    {
        "id": "music_bass",
        "name": "Müzik Bass",
        "builtin": True,
        "effect": "audio_pulse",
        "brightness": 95,
        "speed": 75,
        "kb_enabled": True,
        "bar_enabled": True,
        "kb_zones": ["#00e676", "#00e676", "#00e676", "#00e676"],
        "bar_mode": "zones",
        "bar_zones": ["#0024ff", "#0024ff", "#00e676", "#69f0ae", "#00e676", "#0024ff", "#0024ff"],
        "bar_color1": "#00e676",
        "bar_color2": "#0024ff",
    },
    {
        "id": "ice_blue",
        "name": "Buz Mavisi",
        "builtin": True,
        "effect": "raindrops",
        "brightness": 80,
        "speed": 45,
        "kb_enabled": True,
        "bar_enabled": True,
        "kb_zones": ["#0024ff", "#0024ff", "#0024ff", "#0024ff"],
        "bar_mode": "zones",
        "bar_zones": ["#0024ff", "#0024ff", "#0024ff", "#0024ff", "#0024ff", "#0024ff", "#0024ff"],
        "bar_color1": "#0024ff",
        "bar_color2": "#0024ff",
    },
    {
        "id": "night_off",
        "name": "Gece / Kapalı",
        "builtin": True,
        "effect": "off",
        "brightness": 0,
        "speed": 50,
        "kb_enabled": False,
        "bar_enabled": False,
        "kb_zones": ["#000000", "#000000", "#000000", "#000000"],
        "bar_mode": "zones",
        "bar_zones": ["#000000"] * 7,
        "bar_color1": "#000000",
        "bar_color2": "#000000",
    },
]


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    s = value.strip().lstrip("#")
    if len(s) != 6:
        return (0, 230, 118)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return (0, 230, 118)


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _scale_rgb(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    f = max(0.0, min(1.0, factor))
    return (int(rgb[0] * f), int(rgb[1] * f), int(rgb[2] * f))


def _hsv_to_rgb(h: float, s: float = 1.0, v: float = 1.0) -> tuple[int, int, int]:
    h = h % 1.0
    i = int(h * 6.0)
    f = h * 6.0 - i
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    idx = i % 6
    if idx == 0:
        r, g, b = v, t, p
    elif idx == 1:
        r, g, b = q, v, p
    elif idx == 2:
        r, g, b = p, v, t
    elif idx == 3:
        r, g, b = p, q, v
    elif idx == 4:
        r, g, b = t, p, v
    else:
        r, g, b = v, p, q
    return (int(r * 255), int(g * 255), int(b * 255))


def _expand_bar_zones(bar_zones_hex: list[str]) -> list[str]:
    return [bar_zones_hex[BAR_ZONE_MAP[i]] for i in range(22)]


def _fft_radix2(samples: list[float]) -> list[complex]:
    """Iterative Cooley-Tukey Radix-2 FFT on power-of-two real samples."""
    n = len(samples)
    j = 0
    arr = [complex(x, 0.0) for x in samples]
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            arr[i], arr[j] = arr[j], arr[i]

    size = 2
    while size <= n:
        half = size // 2
        step = -2.0 * math.pi / size
        w_step = cmath.exp(1j * step)
        for start in range(0, n, size):
            w = 1.0 + 0.0j
            for k in range(half):
                u = arr[start + k]
                t = w * arr[start + k + half]
                arr[start + k] = u + t
                arr[start + k + half] = u - t
                w *= w_step
        size <<= 1
    return arr


def _compute_audio_bands(pcm_bytes: bytes, n_fft: int = 256) -> list[float]:
    """Compute 8 normalized logarithmic frequency bands from s16le 16kHz mono PCM."""
    count = min(n_fft, len(pcm_bytes) // 2)
    if count < n_fft:
        return [0.0] * 8
    raw = struct.unpack(f"<{n_fft}h", pcm_bytes[: n_fft * 2])
    windowed = [
        (raw[i] / 32768.0) * (0.5 - 0.5 * math.cos(2.0 * math.pi * i / (n_fft - 1)))
        for i in range(n_fft)
    ]
    spec = _fft_radix2(windowed)[: n_fft // 2]
    mags = [abs(c) for c in spec]

    bin_ranges = [
        (1, 3),
        (3, 6),
        (6, 10),
        (10, 16),
        (16, 26),
        (26, 44),
        (44, 76),
        (76, 127),
    ]
    # Pink-noise compensation so mids & highs stay balanced against bass.
    band_gains = (0.38, 0.52, 0.72, 0.95, 1.25, 1.65, 2.25, 3.00)
    bands: list[float] = []
    for (lo, hi), gain in zip(bin_ranges, band_gains):
        seg = mags[lo:hi]
        val = sum(seg) / max(len(seg), 1)
        norm = math.log1p(val * gain) / 2.4
        bands.append(max(0.0, min(1.0, norm)))
    return bands


class RGBEngine:
    """Drives keyboard + multi-zone/per-LED lightbar animations, audio visualizer, and presets."""

    def __init__(self, hardware: IonicoRGBHardware) -> None:
        self.hardware = hardware
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._anim_thread: threading.Thread | None = None
        self._audio_thread: threading.Thread | None = None
        self._audio_stop = threading.Event()
        self._parec_proc: subprocess.Popen[bytes] | None = None

        self._config: dict[str, Any] = self._default_config()
        self._custom_presets: list[dict[str, Any]] = []
        self._load_config()

        self._audio_bands: list[float] = [0.0] * 8
        self._audio_peak: float = 0.25
        self._audio_error: str | None = None

        self._preview_kb: list[str] = list(self._config["kb_zones"])
        self._preview_bar: list[str] = list(self._config["bar_leds"])
        self._rain_kb: list[float] = [0.0] * 4
        self._rain_bar: list[float] = [0.0] * 22
        self._force_hw_mode = True
        self._last_static_sig: tuple[Any, ...] | None = None
        self._last_lightbar_hw_sig: tuple[Any, ...] | None = None
        self._last_bar_push_ts: float = 0.0

    @staticmethod
    def _default_config() -> dict[str, Any]:
        zones = ["#00b894", "#00d977", "#00e676", "#39ff9c", "#00e676", "#00d977", "#00b894"]
        return {
            "effect": "breathing",
            "brightness": 85,
            "bar_brightness": 85,
            "speed": 45,
            "kb_enabled": True,
            "bar_enabled": True,
            "kb_zones": ["#00e676", "#00c853", "#00c853", "#00e676"],
            "bar_mode": "zones",
            "bar_protocol": "static_0x01",
            "bar_zones": zones,
            "bar_leds": _expand_bar_zones(zones),
            "bar_color1": "#00e676",
            "bar_color2": "#00b894",
            "audio_source": "@DEFAULT_MONITOR@",
            "sync_with_perf_mode": False,
            "perf_mode_presets": dict(DEFAULT_PERF_SYNC_PRESETS),
            "active_preset_id": "monster_green",
        }

    def _load_config(self) -> None:
        if not os.path.exists(CONFIG_PATH):
            return
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            cfg = data.get("config", {})
            defaults = self._default_config()
            for k, v in defaults.items():
                if k in cfg:
                    self._config[k] = cfg[k]

            # Backward compatibility for configs saved before 7-zone / 22-LED lightbar
            if not isinstance(self._config.get("bar_zones"), list) or len(self._config["bar_zones"]) != 7:
                c1 = _hex_to_rgb(self._config.get("bar_color1", "#00e676"))
                c2 = _hex_to_rgb(self._config.get("bar_color2", "#00b894"))
                self._config["bar_zones"] = [_rgb_to_hex(_lerp_rgb(c1, c2, i / 6.0)) for i in range(7)]
            if not isinstance(self._config.get("bar_leds"), list) or len(self._config["bar_leds"]) != 22:
                self._config["bar_leds"] = _expand_bar_zones(self._config["bar_zones"])
            if "bar_brightness" not in cfg:
                self._config["bar_brightness"] = self._config["brightness"]
            if self._config.get("bar_mode") not in ("zones", "per_led"):
                self._config["bar_mode"] = "zones"
            if self._config.get("bar_protocol") not in ("static_0x01", "row_0x16", "direct_0x33"):
                self._config["bar_protocol"] = "static_0x01"
            elif self._config.get("bar_protocol") == "direct_0x33":
                # Migrate broken 0x33 default on 048d:6005 FW 15.02 to official 0x01 9-slot protocol
                self._config["bar_protocol"] = "static_0x01"
            self.hardware.set_lightbar_protocol(self._config["bar_protocol"])
            if not isinstance(self._config.get("perf_mode_presets"), dict):
                self._config["perf_mode_presets"] = dict(DEFAULT_PERF_SYNC_PRESETS)
            else:
                merged = dict(DEFAULT_PERF_SYNC_PRESETS)
                merged.update(self._config["perf_mode_presets"])
                self._config["perf_mode_presets"] = merged

            if isinstance(data.get("custom_presets"), list):
                self._custom_presets = data["custom_presets"]
        except Exception:
            pass

    def _save_config(self) -> None:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        payload = {
            "config": self._config,
            "custom_presets": self._custom_presets,
        }
        tmp_path = CONFIG_PATH + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, CONFIG_PATH)

    def start(self) -> None:
        if self._anim_thread and self._anim_thread.is_alive():
            return
        self._stop_event.clear()
        self._sync_audio_worker()
        self._anim_thread = threading.Thread(target=self._anim_loop, name="rgb-anim", daemon=True)
        self._anim_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._stop_audio_worker()
        if self._anim_thread and self._anim_thread.is_alive():
            self._anim_thread.join(timeout=2.0)
        self.hardware.close()

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "config": copy.deepcopy(self._config),
                "presets": BUILTIN_PRESETS + copy.deepcopy(self._custom_presets),
                "preview": {
                    "kb": list(self._preview_kb),
                    "bar": list(self._preview_bar),
                    "audio_bands": [round(x, 3) for x in self._audio_bands],
                    "audio_error": self._audio_error,
                },
                "devices": self.hardware.get_status(),
            }

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for key in (
                "effect",
                "brightness",
                "bar_brightness",
                "speed",
                "kb_enabled",
                "bar_enabled",
                "kb_zones",
                "bar_mode",
                "bar_protocol",
                "bar_zones",
                "bar_leds",
                "bar_color1",
                "bar_color2",
                "audio_source",
                "sync_with_perf_mode",
                "perf_mode_presets",
                "active_preset_id",
            ):
                if key in patch:
                    if key == "perf_mode_presets" and isinstance(patch[key], dict):
                        merged = dict(self._config.get("perf_mode_presets", DEFAULT_PERF_SYNC_PRESETS))
                        merged.update(patch[key])
                        self._config[key] = merged
                    else:
                        self._config[key] = patch[key]

            self._config["brightness"] = max(0, min(100, int(self._config["brightness"])))
            self._config["bar_brightness"] = max(0, min(100, int(self._config.get("bar_brightness", self._config["brightness"]))))
            self._config["speed"] = max(1, min(100, int(self._config["speed"])))
            if len(self._config.get("kb_zones", [])) != 4:
                self._config["kb_zones"] = self._default_config()["kb_zones"]
            if self._config.get("bar_mode") not in ("zones", "per_led"):
                self._config["bar_mode"] = "zones"
            if self._config.get("bar_protocol") not in ("static_0x01", "row_0x16", "direct_0x33"):
                self._config["bar_protocol"] = "static_0x01"
            self.hardware.set_lightbar_protocol(self._config["bar_protocol"])
            if len(self._config.get("bar_zones", [])) != 7:
                self._config["bar_zones"] = self._default_config()["bar_zones"]
            if len(self._config.get("bar_leds", [])) != 22:
                self._config["bar_leds"] = _expand_bar_zones(self._config["bar_zones"])

            # Keep active_preset_id only if explicitly provided or only sync settings changed.
            only_meta_keys = set(patch.keys()).issubset({"sync_with_perf_mode", "perf_mode_presets", "audio_source"})
            if "active_preset_id" not in patch and not only_meta_keys:
                self._config["active_preset_id"] = ""

            self._force_hw_mode = True
            self._last_static_sig = None
            self._last_lightbar_hw_sig = None
            self._save_config()

        self._sync_audio_worker()
        return self.get_state()

    def apply_preset(self, preset_id: str) -> dict[str, Any]:
        target = None
        for p in BUILTIN_PRESETS + self._custom_presets:
            if p.get("id") == preset_id:
                target = p
                break
        if not target:
            return self.get_state()

        bar_zones = list(target.get("bar_zones") or [])
        if len(bar_zones) != 7:
            c1 = _hex_to_rgb(target.get("bar_color1", "#00e676"))
            c2 = _hex_to_rgb(target.get("bar_color2", "#00b894"))
            bar_zones = [_rgb_to_hex(_lerp_rgb(c1, c2, i / 6.0)) for i in range(7)]
        bar_leds = list(target.get("bar_leds") or [])
        if len(bar_leds) != 22:
            bar_leds = _expand_bar_zones(bar_zones)

        patch = {
            "effect": target["effect"],
            "brightness": target["brightness"],
            "bar_brightness": target.get("bar_brightness", target["brightness"]),
            "speed": target["speed"],
            "kb_enabled": target["kb_enabled"],
            "bar_enabled": target["bar_enabled"],
            "kb_zones": list(target["kb_zones"]),
            "bar_mode": target.get("bar_mode", "zones"),
            "bar_zones": bar_zones,
            "bar_leds": bar_leds,
            "bar_color1": target.get("bar_color1", bar_zones[0]),
            "bar_color2": target.get("bar_color2", bar_zones[-1]),
            "active_preset_id": preset_id,
        }
        return self.update_config(patch)

    def save_custom_preset(self, name: str) -> dict[str, Any]:
        clean = name.strip()[:36] or "Özel Profil"
        preset_id = f"custom_{int(time.time() * 1000)}"
        with self._lock:
            new_preset = {
                "id": preset_id,
                "name": clean,
                "builtin": False,
                "effect": self._config["effect"],
                "brightness": self._config["brightness"],
                "bar_brightness": self._config["bar_brightness"],
                "speed": self._config["speed"],
                "kb_enabled": self._config["kb_enabled"],
                "bar_enabled": self._config["bar_enabled"],
                "kb_zones": list(self._config["kb_zones"]),
                "bar_mode": self._config["bar_mode"],
                "bar_zones": list(self._config["bar_zones"]),
                "bar_leds": list(self._config["bar_leds"]),
                "bar_color1": self._config["bar_zones"][0],
                "bar_color2": self._config["bar_zones"][-1],
            }
            self._custom_presets.append(new_preset)
            self._config["active_preset_id"] = preset_id
            self._save_config()
        return self.get_state()

    def delete_custom_preset(self, preset_id: str) -> dict[str, Any]:
        with self._lock:
            self._custom_presets = [p for p in self._custom_presets if p.get("id") != preset_id]
            if self._config.get("active_preset_id") == preset_id:
                self._config["active_preset_id"] = ""
            self._save_config()
        return self.get_state()

    def on_perf_mode_changed(self, profile_id: str) -> None:
        with self._lock:
            sync_enabled = bool(self._config.get("sync_with_perf_mode"))
            mapping = dict(self._config.get("perf_mode_presets") or DEFAULT_PERF_SYNC_PRESETS)
        if not sync_enabled:
            return
        preset_id = mapping.get(profile_id) or DEFAULT_PERF_SYNC_PRESETS.get(profile_id)
        if preset_id:
            self.apply_preset(preset_id)

    @staticmethod
    def list_audio_sources() -> list[dict[str, str]]:
        sources = [{"name": "@DEFAULT_MONITOR@", "label": "Otomatik (Aktif Çıkış Sesi)"}]
        try:
            res = subprocess.run(
                ["pactl", "list", "short", "sources"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=True,
            )
            for line in res.stdout.splitlines():
                cols = line.split("\t")
                if len(cols) >= 2 and ".monitor" in cols[1]:
                    raw_name = cols[1]
                    if "pci-" in raw_name:
                        label = "Dahili Hoparlör / Kulaklık Çıkışı"
                    elif "usb-" in raw_name:
                        part = raw_name.split("usb-", 1)[1].split(".")[0]
                        label = f"USB Ses Çıkışı ({part})"
                    else:
                        label = raw_name
                    sources.append({"name": raw_name, "label": label})
        except Exception:
            pass
        return sources

    def _needs_audio(self) -> bool:
        with self._lock:
            return (
                self._config.get("effect") in ("audio_vu", "audio_pulse")
                and (self._config.get("kb_enabled") or self._config.get("bar_enabled"))
            )

    def _sync_audio_worker(self) -> None:
        if self._needs_audio():
            self._stop_audio_worker()
            self._audio_stop.clear()
            self._audio_thread = threading.Thread(target=self._audio_loop, name="rgb-audio", daemon=True)
            self._audio_thread.start()
        else:
            self._stop_audio_worker()

    def _stop_audio_worker(self) -> None:
        self._audio_stop.set()
        proc = self._parec_proc
        self._parec_proc = None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._audio_thread and self._audio_thread.is_alive() and threading.current_thread() != self._audio_thread:
            self._audio_thread.join(timeout=1.5)
        self._audio_thread = None

    def _audio_loop(self) -> None:
        with self._lock:
            device = self._config.get("audio_source", "@DEFAULT_MONITOR@") or "@DEFAULT_MONITOR@"

        cmd = [
            "parec",
            "--format=s16le",
            "--rate=16000",
            "--channels=1",
            "--latency-msec=25",
            f"--device={device}",
        ]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self._parec_proc = proc
            self._audio_error = None
        except Exception as exc:
            self._audio_error = str(exc)
            return

        chunk_bytes = 512
        while not self._audio_stop.is_set():
            if proc.stdout is None:
                break
            data = proc.stdout.read(chunk_bytes)
            if not data or len(data) < chunk_bytes:
                break
            bands = _compute_audio_bands(data, 256)
            peak = max(bands) if bands else 0.0
            with self._lock:
                self._audio_peak = max(0.18, self._audio_peak * 0.96, peak)
                gain = 1.0 / max(self._audio_peak, 0.2)
                for i in range(8):
                    target = min(1.0, bands[i] * gain)
                    prev = self._audio_bands[i]
                    self._audio_bands[i] = target if target > prev else prev * 0.72 + target * 0.28

        if proc.poll() is None:
            proc.terminate()

    def _get_bar_base_rgb(self, cfg: dict[str, Any]) -> list[tuple[int, int, int]]:
        if cfg.get("bar_mode") == "per_led":
            return [_hex_to_rgb(c) for c in cfg["bar_leds"]]
        zones_rgb = [_hex_to_rgb(c) for c in cfg["bar_zones"]]
        return [zones_rgb[BAR_ZONE_MAP[i]] for i in range(22)]

    def compute_frame(self, t_now: float) -> tuple[list[tuple[int, int, int]], list[tuple[int, int, int]]]:
        """Compute one RGB frame (4 keyboard zones + 22 lightbar LEDs) for time t_now."""
        with self._lock:
            cfg = copy.deepcopy(self._config)
            bands = list(self._audio_bands)

        effect = cfg["effect"]
        speed_norm = cfg["speed"] / 50.0
        kb_base = [_hex_to_rgb(c) for c in cfg["kb_zones"]]
        bar_base = self._get_bar_base_rgb(cfg)

        if effect == "off":
            return [(0, 0, 0)] * 4, [(0, 0, 0)] * 22

        if effect == "static":
            return kb_base, bar_base

        if effect == "breathing":
            amp = 0.08 + 0.92 * (0.5 + 0.5 * math.sin(t_now * (1.2 + speed_norm * 2.2)))
            kb = [_scale_rgb(c, amp) for c in kb_base]
            bar = [_scale_rgb(c, amp) for c in bar_base]
            return kb, bar

        if effect == "wave":
            phase = t_now * (0.25 + speed_norm * 0.55)
            kb = [_hsv_to_rgb(phase + i * 0.16) for i in range(4)]
            bar = [_hsv_to_rgb(phase + i * (1.0 / 22.0)) for i in range(22)]
            return kb, bar

        if effect == "spectrum":
            hue = t_now * (0.08 + speed_norm * 0.25)
            col = _hsv_to_rgb(hue)
            return [col] * 4, [col] * 22

        if effect == "scanner":
            pos_bar = (0.5 + 0.5 * math.sin(t_now * (0.9 + speed_norm * 2.0))) * 21.0
            pos_kb = (pos_bar / 21.0) * 3.0
            kb = []
            for i in range(4):
                dist = abs(i - pos_kb)
                amp = max(0.06, math.exp(-(dist * dist) * 1.4))
                kb.append(_scale_rgb(kb_base[i], amp))
            bar = []
            for i in range(22):
                dist = abs(i - pos_bar)
                amp = max(0.05, math.exp(-(dist * dist) * 0.28))
                bar.append(_scale_rgb(bar_base[i], amp))
            return kb, bar

        if effect == "raindrops":
            decay = max(0.75, 0.94 - speed_norm * 0.04)
            spawn_prob = 0.05 + speed_norm * 0.14
            for i in range(4):
                self._rain_kb[i] *= decay
                if random.random() < spawn_prob * 0.7:
                    self._rain_kb[i] = 1.0
            for i in range(22):
                self._rain_bar[i] *= decay
                if random.random() < spawn_prob * 0.35:
                    self._rain_bar[i] = 1.0
            kb = [_scale_rgb(kb_base[i], max(0.08, self._rain_kb[i])) for i in range(4)]
            bar = [_scale_rgb(bar_base[i], max(0.08, self._rain_bar[i])) for i in range(22)]
            return kb, bar

        if effect == "audio_vu":
            bass = max(bands[0], bands[1])
            mid = (bands[2] + bands[3] + bands[4]) / 3.0
            high = (bands[5] + bands[6] + bands[7]) / 3.0
            energy = max(bass * 0.45 + mid * 0.35 + high * 0.20, max(bass, mid, high) * 0.78)

            # Symmetric center-out 4-zone keyboard equalizer:
            # Zones 1 & 2 (center) drive the core beat/vocal; zones 0 & 3 (outer) expand symmetrically.
            center_lvl = min(1.0, max(bass, mid * 0.95) ** 0.85)
            outer_lvl = min(1.0, max(mid * 0.75 + high * 0.55, energy * 0.90) ** 0.88)
            kb_levels = [outer_lvl, center_lvl, center_lvl, outer_lvl]
            kb = [_scale_rgb(kb_base[i], max(0.10, kb_levels[i])) for i in range(4)]

            lit_half = min(11.0, energy * 12.0)
            bar = []
            for i in range(22):
                dist_from_center = abs(i - 10.5)
                if dist_from_center <= lit_half:
                    bar.append(bar_base[i])
                else:
                    falloff = max(0.10, math.exp(-((dist_from_center - lit_half) ** 2) * 0.45))
                    bar.append(_scale_rgb(bar_base[i], falloff))
            return kb, bar

        if effect == "audio_pulse":
            bass = max(bands[0], bands[1], bands[2] * 0.85)
            mid = (bands[2] + bands[3] + bands[4]) / 3.0
            center_amp = max(0.10, min(1.0, (bass * 1.18) ** 0.85))
            outer_amp = max(0.10, min(1.0, (bass * 0.88 + mid * 0.32) ** 0.88))
            kb_levels = [outer_amp, center_amp, center_amp, outer_amp]
            kb = [_scale_rgb(kb_base[i], kb_levels[i]) for i in range(4)]

            bar = []
            for i in range(22):
                edge_t = abs(i - 10.5) / 10.5
                amp = center_amp * (1.0 - edge_t) + outer_amp * edge_t
                bar.append(_scale_rgb(bar_base[i], amp))
            return kb, bar

        return kb_base, bar_base

    def _anim_loop(self) -> None:
        hw_bar_modes = {"breathing": 0x02, "wave": 0x20, "raindrops": 0x0A}
        rainbow_7 = [_hsv_to_rgb(i / 7.0) for i in range(7)]

        while not self._stop_event.is_set():
            started = time.monotonic()
            with self._lock:
                cfg = copy.deepcopy(self._config)
                force_mode = self._force_hw_mode
                self._force_hw_mode = False

            effect = cfg["effect"]
            kb_enabled = bool(cfg["kb_enabled"]) and effect != "off"
            bar_enabled = bool(cfg["bar_enabled"]) and effect != "off"
            kb_brightness_hw = round(cfg["brightness"] * 50 / 100)
            bar_pct = int(cfg.get("bar_brightness", cfg["brightness"]))
            bar_brightness_hw = round(bar_pct * 50 / 100)
            # ITE 8291 hardware speed is inverted: 1 = fastest, 9 = slowest (avoid 10/11 freeze).
            hw_speed = max(1, min(9, 10 - round(cfg["speed"] * 9 / 100)))

            kb_rgb, bar_rgb = self.compute_frame(started)

            preview_kb = [
                _rgb_to_hex(c)
                for c in (kb_rgb if (kb_enabled and kb_brightness_hw > 0) else [(0, 0, 0)] * 4)
            ]
            if bar_enabled and bar_brightness_hw > 0:
                bar_scale = max(0.18, bar_pct / 100.0)
                preview_bar = [
                    _rgb_to_hex((int(c[0] * bar_scale), int(c[1] * bar_scale), int(c[2] * bar_scale)))
                    for c in bar_rgb
                ]
            else:
                preview_bar = [_rgb_to_hex((0, 0, 0))] * 22
            with self._lock:
                self._preview_kb = preview_kb
                self._preview_bar = preview_bar

            is_static = effect in ("static", "off")
            sig = (effect, kb_brightness_hw, bar_brightness_hw, kb_enabled, bar_enabled, tuple(kb_rgb), tuple(bar_rgb))

            # Keyboard updates
            should_push_kb = (not is_static) or force_mode or (sig != self._last_static_sig)
            if should_push_kb:
                if kb_enabled and kb_brightness_hw > 0:
                    self.hardware.apply_keyboard(kb_rgb, kb_brightness_hw, force_mode=force_mode)
                elif force_mode or self._last_static_sig is None or (self._last_static_sig[3] and self._last_static_sig[1] > 0):
                    self.hardware.turn_off_keyboard()

            # Lightbar updates: hardware-native effects for breathing/wave/raindrops, software 0x01 for rest
            use_hw_effect = (cfg.get("bar_mode", "zones") == "zones") and (effect in hw_bar_modes)
            if not bar_enabled or bar_brightness_hw <= 0:
                if force_mode or self._last_lightbar_hw_sig != ("off",):
                    self.hardware.turn_off_lightbar()
                    self._last_lightbar_hw_sig = ("off",)
            elif use_hw_effect:
                colors_7 = rainbow_7 if effect == "wave" else [_hex_to_rgb(c) for c in cfg["bar_zones"]]
                hw_sig = (effect, bar_brightness_hw, hw_speed, tuple(colors_7))
                if force_mode or hw_sig != self._last_lightbar_hw_sig:
                    self.hardware.apply_lightbar_hw_effect(
                        hw_bar_modes[effect], colors_7, bar_brightness_hw, hw_speed
                    )
                    self._last_lightbar_hw_sig = hw_sig
            else:
                self._last_lightbar_hw_sig = None
                bar_due = (started - self._last_bar_push_ts) >= 0.055
                hw_bar_rgb = bar_rgb
                if effect == "scanner":
                    # On 048d:6005 Mode 0x01 (uniform strip), smoothly sweep color & luminous swell
                    # synced to the scanner phase instead of dropping slot 1 to black.
                    speed_norm = cfg["speed"] / 50.0
                    u = 0.5 + 0.5 * math.sin(started * (0.9 + speed_norm * 2.0))
                    base_bar = self._get_bar_base_rgb(cfg)
                    pos = u * 21.0
                    idx0 = min(21, int(pos))
                    idx1 = min(21, idx0 + 1)
                    col = _lerp_rgb(base_bar[idx0], base_bar[idx1], pos - idx0)
                    swell = 0.35 + 0.65 * math.sin(u * math.pi)
                    hw_bar_rgb = [_scale_rgb(col, swell)] * 22
                elif effect == "audio_vu":
                    # Keep 048d:6005 Mode 0x01 strip vividly reactive instead of dark at outer edge LED 0
                    with self._lock:
                        ab = list(self._audio_bands)
                    bass_e = max(ab[0], ab[1])
                    mid_e = (ab[2] + ab[3] + ab[4]) / 3.0
                    high_e = (ab[5] + ab[6] + ab[7]) / 3.0
                    energy = max(bass_e * 0.45 + mid_e * 0.35 + high_e * 0.20, max(bass_e, mid_e, high_e) * 0.78)
                    base_bar = self._get_bar_base_rgb(cfg)
                    # Blend from center color on bass hits toward outer color on highs
                    tilt = min(1.0, high_e / max(bass_e + high_e, 0.05))
                    col = _lerp_rgb(base_bar[10], base_bar[0], tilt)
                    amp = max(0.12, min(1.0, 0.12 + 0.88 * (energy ** 0.85)))
                    hw_bar_rgb = [_scale_rgb(col, amp)] * 22
                if is_static:
                    if force_mode or (sig != self._last_static_sig):
                        self.hardware.apply_lightbar(hw_bar_rgb, bar_brightness_hw, force_mode=force_mode)
                        self._last_bar_push_ts = started
                elif force_mode or bar_due:
                    self.hardware.apply_lightbar(hw_bar_rgb, bar_brightness_hw, force_mode=force_mode)
                    self._last_bar_push_ts = started

            if should_push_kb:
                self._last_static_sig = sig

            elapsed = time.monotonic() - started
            interval = 0.20 if is_static else 0.038
            self._stop_event.wait(max(0.01, interval - elapsed))
