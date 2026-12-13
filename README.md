<div align="center">

<img src="assets/monster-control-center.svg" alt="Monster Control Center Logo" width="112" />

# Monster Control Center — Linux Edition

**An open-source, all-in-one Linux control center for Monster Notebook & TongFang / Uniwill laptops (ITE 8291 RGB keyboard + front lightbar, hardware Mode button, 3-level Mode LED, Touchpad corner LED, live system monitor, and PipeWire audio visualizer).**

[![Platform](https://img.shields.io/badge/Linux-Ubuntu%20%7C%20GNOME%20Wayland-00e676?style=for-the-badge&logo=linux&logoColor=white)](https://github.com/BerKill/monster-control-center)
[![Stack](https://img.shields.io/badge/GTK4%20%2B%20Libadwaita-WebKit%206.0-2962ff?style=for-the-badge&logo=gnome&logoColor=white)](https://github.com/BerKill/monster-control-center)
[![Hardware](https://img.shields.io/badge/ITE%208291-Direct%20USB%20HID-ff1744?style=for-the-badge)](https://github.com/BerKill/monster-control-center)

*Brings the full Windows Control Center experience to Linux in a single one-command installer — built for Monster, XMG, Eluktronics, PCSpecialist Ionico, and other TongFang / Uniwill chassis running `tuxedo-drivers`.*

</div>

---

## Screenshots

### System Monitor (Live Telemetry)
Real-time CPU, NVIDIA GPU, RAM, dual NVMe SSD temperatures & I/O speeds, a 60-second live chart, and per-thread CPU utilization:

![System Monitor](docs/screenshots/dashboard.png)

### Performance & Hardware Controls
TUXEDO (`tccd`) performance profiles (Silent / Cool / Freezy), battery charging limits, Touchpad & corner LED toggle, Fn-Lock, and automatic physical Mode Button ↔ RGB profile sync:

![Performance and Hardware](docs/screenshots/performance.png)

### RGB & Front Lightbar Studio
Live 4-zone keyboard and 22-LED front lightbar preview, independent keyboard & lightbar brightness sliders, hardware/software effects, custom presets, and PipeWire FFT music reactivity:

![RGB Studio](docs/screenshots/rgb-studio.png)

---

## Key Features

| Category | Capabilities |
| :--- | :--- |
| **Performance Profiles** | Instant **Silent**, **Cool**, and **Freezy** profile switching via `tccd` D-Bus + battery charge limits (`80%` / `90%` / `100%`) |
| **Physical Mode Button** | Maps the hardware Mode key (`<Super><Alt>F6`) to cycle Silent → Cool → Freezy with instant OSD notifications and RGB sync |
| **3-Level Hardware Mode LED** | Drives the physical 3-step Mode LED via Uniwill EC register `0x0751` (`/dev/tuxedo_io`) using a minimal scoped `sudoers` helper |
| **Touchpad Corner LED** | Includes a GNOME Wayland user systemd wrapper (`tuxedo-touchpad-switch.service`) so the touchpad disable-indicator LED works reliably |
| **Direct RGB Studio (No OpenRGB Needed)** | Native `/dev/hidraw` driver for ITE 8291 4-zone keyboards (`048d:ce00`) and front lightbars (`048d:6005`) with independent brightness & speed |
| **Music Visualizer (PipeWire FFT)** | Zero-dependency Radix-2 FFT with pink-noise compensation for symmetric **Audio Equalizer** and **Audio Bass** animations |
| **Persistent Daemon & System Tray** | Closing the window keeps `monster-control-daemon.service` running in the background with a native GNOME StatusNotifier tray icon (and hides the duplicate TUXEDO tray icon while keeping `tccd` active) |
| **Multi-Language UI (6 Languages)** | Built-in instant language switcher in the top bar: **English, Türkçe, Deutsch, Français, Español, and 简体中文** (auto-detects system language & persists choice) |

---

## Quick Install

### Option 1: One-Click `.deb` Package (Ubuntu / Debian / Pop!\_OS / Mint — Recommended)

Download the latest `.deb` from **[GitHub Releases](https://github.com/BerKill/monster-control-center/releases/latest)** and install with `apt` (automatically installs GTK4/WebKit6 dependencies, `udev` RGB permissions, Mode LED helper, `systemd` services, GNOME `<Super><Alt>F6` shortcut, and app icons):

```bash
wget https://github.com/BerKill/monster-control-center/releases/latest/download/monster-control-center_1.0.0_all.deb
sudo apt install ./monster-control-center_1.0.0_all.deb
```

### Option 2: Install from Source

```bash
git clone https://github.com/BerKill/monster-control-center.git
cd monster-control-center
chmod +x install.sh uninstall.sh
./install.sh --install-deps
```

### Installer Flags (Source Install)
- `./install.sh --install-deps` — Installs required Debian/Ubuntu GTK4, Libadwaita, WebKit 6.0, Cairo, and Rsvg packages via `apt` before installing.
- `./install.sh` — Runs the full user + hardware installation (assumes system packages are already installed).
- `./install.sh --user-only` — Updates only user-space files, icons, and user systemd services (no `sudo` required).
- `./install.sh --skip-keybinding` — Skips registering the GNOME `<Super><Alt>F6` Mode button shortcut.

> **Building the `.deb` yourself:** Run `./packaging/build-deb.sh 1.0.0` to generate `dist/monster-control-center_1.0.0_all.deb`.

> **Prerequisite:** For performance profiles, Mode LED, and Touchpad LED support, install `tuxedo-drivers`, `tuxedo-control-center`, and `tuxedo-touchpad-switch` from the [official TUXEDO APT repository](https://www.tuxedocomputers.com/en/Add-TUXEDO-Computers-software-package-sources.tuxedo). The installer hides the duplicate TUXEDO tray icon automatically while keeping `tccd` active in the background.

---

## Adapting to Other Monster / TongFang / Uniwill Models

This project is designed to be easy to adapt to any TongFang / Uniwill / ITE 8291 laptop (Monster Tulpar/Abra, XMG, Eluktronics, PCSpecialist Ionico, MEDION Erazer, etc.):

1. **Check Your USB RGB VID:PID:** Run `lsusb | grep -i 048d`. If your keyboard (`048d:ce00`) or lightbar (`048d:6005`) uses different Product IDs, update [backend/rgb_hid.py](backend/rgb_hid.py) and [system/udev/99-monster-ite-rgb.rules](system/udev/99-monster-ite-rgb.rules).
2. **Customize the Mode Button Shortcut:** Some chassis send a different key combo than `<Super><Alt>F6`. Update the binding in [install.sh](install.sh) and re-run `./install.sh --user-only`.
3. **Front Lightbar Protocol:** Defaults to `static_0x01` (9-slot hardware static/software stream) + native hardware effects (`0x02` Breathing, `0x20` Wave, `0x0A` Raindrops). If your lightbar firmware supports direct `0x33` or planar `0x16` frames, you can test with [probe_lightbar.py](probe_lightbar.py).

---

## Project Structure

```text
monster-control-center/
├── app.py                              # Thin GTK4 + Libadwaita + WebKit 6.0 desktop window
├── daemon.py                           # Persistent background daemon (127.0.0.1:18472 + Tray + Mode sync)
├── install.sh / uninstall.sh           # All-in-one installer & clean uninstaller
├── probe_lightbar.py                   # Diagnostic tool for testing 048d:6005 lightbar protocols
├── backend/
│   ├── rgb_hid.py                      # Direct /dev/hidraw USB HID controller (048d:ce00 & 048d:6005)
│   ├── rgb_engine.py                   # Animation engine, presets, and PipeWire Radix-2 FFT visualizer
│   ├── telemetry.py                    # CPU / NVIDIA GPU / RAM / NVMe real-time collector
│   ├── tuxedo.py                       # TUXEDO tccd D-Bus & hardware Mode LED bridge
│   ├── tray.py                         # Native GNOME StatusNotifierItem + D-BusMenu tray icon
│   └── server.py                       # Local HTTP + JSON API server
├── ui/                                 # Dark-theme web UI (index.html, styles.css, app.js)
├── assets/                             # Custom Monster Control Center SVG & PNG icons
└── system/
    ├── bin/monster-mode-led            # 3-level Uniwill EC 0x0751 hardware Mode LED helper
    ├── bin/cycle-tcc-mode.sh           # Fast Bash Mode button handler (<Super><Alt>F6)
    ├── systemd/                        # User systemd service units
    └── udev/99-monster-ite-rgb.rules   # Non-root hidraw uaccess rules
```

## Uninstall

```bash
./uninstall.sh                 # Removes user files, icons, and user systemd services
./uninstall.sh --purge-system  # Also removes /usr/local/bin/monster-mode-led, sudoers, and udev rules
```
