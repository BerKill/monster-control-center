<div align="center">

<img src="assets/monster-control-center.svg" alt="Monster Control Center Logo" width="112" />

# Monster Control Center — Linux Edition

**Monster Notebook (TongFang / Uniwill kasa & ITE 8291 RGB) laptoplar için açık kaynaklı, tek kurulumda çalışan performans, donanım tuş/LED, sistem monitörü ve RGB kontrol merkezi.**

[![Platform](https://img.shields.io/badge/Linux-Ubuntu%20%7C%20GNOME%20Wayland-00e676?style=for-the-badge&logo=linux&logoColor=white)](https://github.com/BerKill/monster-control-center)
[![Stack](https://img.shields.io/badge/GTK4%20%2B%20Libadwaita-WebKit%206.0-2962ff?style=for-the-badge&logo=gnome&logoColor=white)](https://github.com/BerKill/monster-control-center)
[![Hardware](https://img.shields.io/badge/ITE%208291-USB%20HID%20Direct-ff1744?style=for-the-badge)](https://github.com/BerKill/monster-control-center)

*Windows'taki Monster Control Center deneyimini Linux'a taşır — üstelik fiziksel Mod tuşu, 3 kademeli Mod LED'i, Touchpad köşe LED'i, ön ışık şeridi ve PipeWire müzik senkronu dahil tek komutla kurulur.*

</div>

---

## Ekran Görüntüleri

### Sistem Monitörü (Canlı Telemetri)
CPU, NVIDIA GPU, RAM, çift NVMe SSD sıcaklık/okuma-yazma hızları, 60 saniyelik canlı grafik ve çekirdek bazlı yük dağılımı:

![Sistem Monitörü](docs/screenshots/dashboard.png)

### Performans & Donanım Kontrolü
TUXEDO (`tccd`) profilleri (Silent / Cool / Freezy), pil şarj koruma profilleri, Touchpad köşe LED'i, Fn-Lock ve fiziksel Mod tuşu ↔ RGB otomatik eşleştirme:

![Performans ve Donanım](docs/screenshots/performance.png)

### RGB & Ön Işık Şeridi Stüdyosu
4 bölgeli klavye ve 22 LED'li ön ışık şeridi canlı önizlemesi, bağımsız klavye / ön şerit parlaklığı, efektler, özel profiller ve PipeWire FFT müzik senkronu:

![RGB Stüdyosu](docs/screenshots/rgb-studio.png)

---

## Öne Çıkan Özellikler

| Kategori | Özellik |
| :--- | :--- |
| **Performans Profilleri** | `tccd` D-Bus üzerinden **Silent**, **Cool** ve **Freezy** mod geçişi + pil şarj limitleri (`%80` / `%90` / `%100`) |
| **Fiziksel Mod Tuşu** | Klavye üstündeki mod tuşunu (`<Super><Alt>F6`) tek tıkla Silent → Cool → Freezy döngüsüne bağlar, anlık OSD bildirimi gösterir |
| **3 Kademeli Mod LED'i** | Uniwill EC (`0x0751` / `/dev/tuxedo_io`) üzerinden mod tuşu yanındaki donanım LED'ini 3 seviyede yakar |
| **Touchpad Köşe LED'i** | GNOME Wayland üzerinde touchpad aktif/pasif köşe LED'ini çalıştıran `tuxedo-touchpad-switch.service` sarmalayıcısı |
| **RGB Stüdyosu (OpenRGB Gerekmez)** | ITE 8291 klavye (`048d:ce00`) ve ön ışık şeridi (`048d:6005`) için doğrudan `hidraw` kontrolü, bağımsız parlaklık & hız ayarları |
| **Müzik Senkronu (PipeWire FFT)** | Harici kütüphane olmadan yerleşik Radix-2 FFT ile simetrik **Müzik Ekolayzır** ve **Müzik Bass** animasyonları |
| **Arka Plan Servisi & Sistem Tepsisi** | Pencere kapatılsa bile `monster-control-daemon.service` ile RGB, mod senkronu ve GNOME sistem tepsisi ikonu çalışmaya devam eder |

---

## Hızlı Kurulum (Tek Komut)

Format sonrası tüm özellikleri (uygulama, arka plan servisi, simgeler, Mod tuşu kısayolu, 3 kademeli Mod LED'i, Touchpad LED'i ve RGB `udev` izinleri) tek seferde kurmak için:

```bash
git clone https://github.com/BerKill/monster-control-center.git
cd monster-control-center
chmod +x install.sh uninstall.sh
./install.sh --install-deps
```

### Kurulum Seçenekleri
- `./install.sh --install-deps` — Gerekli Ubuntu/Debian GTK4, Libadwaita, WebKit6 ve Rsvg paketlerini `apt` ile otomatik kurar.
- `./install.sh` — Bağımlılıklar zaten kuruluysa doğrudan tüm kullanıcı + donanım bileşenlerini kurar.
- `./install.sh --user-only` — Yalnızca kullanıcı dosyalarını, servisi ve simgeleri günceller (`sudo` istemez).
- `./install.sh --skip-keybinding` — GNOME `<Super><Alt>F6` kısayol kaydını atlar.

> **Ön Koşul:** Performans profilleri, Mod LED'i ve Touchpad LED'i için [TUXEDO APT deposundan](https://www.tuxedocomputers.com/en/Add-TUXEDO-Computers-software-package-sources.tuxedo) `tuxedo-drivers`, `tuxedo-control-center` ve `tuxedo-touchpad-switch` paketlerinin kurulu olması gerekir. Kurulum sonrası çift tepsi ikonu oluşmaması için TUXEDO'nun tepsi ikonu otomatik olarak gizlenir (`tccd` arka planda çalışmaya devam eder).

---

## Diğer Monster / TongFang Modelleri İçin Uyarlama

Bu proje referans olarak bir **Monster Tulpar (TongFang / Uniwill)** kasa üzerinde geliştirilip doğrulanmıştır; ancak tüm Monster / TongFang / Clevo-türevi Linux kullanıcıları kendi cihazlarına kolayca uyarlayabilir:

1. **RGB USB VID:PID Kontrolü:** Terminalde `lsusb | grep -i 048d` komutunu çalıştırın. Klavye (`048d:ce00`) veya ön şerit (`048d:6005`) PID değerleriniz farklıysa [backend/rgb_hid.py](backend/rgb_hid.py) ve [system/udev/99-monster-ite-rgb.rules](system/udev/99-monster-ite-rgb.rules) içindeki ID'leri güncelleyin.
2. **Mod Tuşu Kısayolu:** Farklı modellerde fiziksel mod tuşu farklı bir kısayol üretebilir; `install.sh` içindeki `<Super><Alt>F6` değerini kendi tuş kodunuzla değiştirip kurulumu yenileyebilirsiniz.
3. **Ön Şerit Protokolü:** Varsayılan olarak `static_0x01` (9 slot) kullanılır; cihazınız `direct_0x33` veya `row_0x16` destekliyorsa [probe_lightbar.py](probe_lightbar.py) ile test edip yapılandırmadan değiştirebilirsiniz.

---

## Proje Yapısı

```text
monster-control-center/
├── app.py                              # GTK4 + Libadwaita + WebKit 6.0 ince istemci pencere
├── daemon.py                           # Kalıcı arka plan servisi (127.0.0.1:18472 + Tray + Mod senkronu)
├── install.sh / uninstall.sh           # Tek komut kurulum ve temiz kaldırma betikleri
├── backend/
│   ├── rgb_hid.py                      # Doğrudan /dev/hidraw USB HID sürücüsü (048d:ce00 & 048d:6005)
│   ├── rgb_engine.py                   # Animasyon motoru, profiller ve PipeWire Radix-2 FFT
│   ├── telemetry.py                    # CPU / NVIDIA GPU / RAM / NVMe telemetri toplayıcı
│   ├── tuxedo.py                       # TUXEDO tccd D-Bus & Mode LED köprüsü
│   ├── tray.py                         # Yerel GNOME StatusNotifierItem + D-BusMenu tepsi ikonu
│   └── server.py                       # Yerel HTTP + JSON API sunucusu
├── ui/                                 # Karanlık tema web arayüzü (index.html, styles.css, app.js)
├── assets/                             # Özel Monster Control Center SVG & PNG simgeleri
└── system/
    ├── bin/monster-mode-led            # 3 kademeli EC 0x0751 donanım Mod LED yardımcısı
    ├── bin/cycle-tcc-mode.sh           # Fiziksel Mod tuşu hızlı profil döngüsü betiği
    ├── systemd/                        # Kullanıcı systemd servis birimleri
    └── udev/99-monster-ite-rgb.rules   # Root gerektirmeyen hidraw uaccess kuralları
```

## Kaldırma

```bash
./uninstall.sh                 # Kullanıcı dosyaları, simgeler ve servisleri kaldırır
./uninstall.sh --purge-system  # /usr/local/bin/monster-mode-led, sudoers ve udev kurallarını da kaldırır
```
