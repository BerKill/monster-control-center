#!/usr/bin/python3
"""Standalone diagnostic probe for the 048d:6005 front lightbar direct protocols."""

import os
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backend.rgb_hid import IonicoRGBHardware  # noqa: E402


def main() -> int:
    hw = IonicoRGBHardware()
    tests = [
        ("direct_0x33", (0, 255, 110), "Parlak Yeşil (Direct 0x33 + 0x12)"),
        ("row_0x16", (0, 200, 255), "Buz Mavisi (Planar Row 0x16)"),
        ("static_0x01", (255, 60, 0), "Turuncu-Kırmızı (9-Slot Static 0x01)"),
    ]
    try:
        for idx, (proto, color, desc) in enumerate(tests, start=1):
            print(f"[{idx}/3] Test: {proto} -> {desc}")
            hw.set_lightbar_protocol(proto)
            gradient = [
                (
                    max(0, min(255, int(color[0] * (0.4 + 0.6 * (i / 21))))),
                    max(0, min(255, int(color[1] * (0.4 + 0.6 * (i / 21))))),
                    max(0, min(255, int(color[2] * (0.4 + 0.6 * (i / 21))))),
                )
                for i in range(22)
            ]
            ok = hw.apply_lightbar(gradient, brightness_hw=45, force_mode=True)
            print("  ok=", ok, "status=", hw.get_status()["lightbar"])
            if idx < len(tests):
                time.sleep(2.5)
    finally:
        hw.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
