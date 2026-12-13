# Monster Control Center (Linux Edition)

**Monster Tulpar T7 V21.2** (TongFang / Uniwill kasa, ITE 8291 RGB klavye `048d:ce00` + ön ışık şeridi `048d:6005`) için tek pakette performans, donanım tuş/LED kontrolü, canlı sistem monitörü ve RGB stüdyosu.

Format sonrası tek komutla tüm donanım özelliklerini geri getirmek için tasarlanmıştır.

## Özellikler

- **Performans & Donanım Kontrolü (`tccd` D-Bus):** Silent / Cool / Freezy profil geçişi, pil şarj profili, Fn-Lock ve Touchpad kontrolü.
- **Fiziksel Mod Tuşu (`<Super><Alt>F6`):** Tek tuşla Silent → Cool → Freezy geçişi, anlık OSD bildirimi ve RGB senkronizasyonu.
- **3 Kademeli Donanım Mod LED'i (`/usr/local/bin/monster-mode-led`):** Uniwill EC `0x0751` üzerinden mod tuşunun yanındaki LED'in 3 kademeli kontrolü (şifresiz dar kapsamlı sudoers ile).
- **Touchpad Köşe LED'i (`tuxedo-touchpad-switch.service`):** GNOME Wayland üzerinde touchpad aktif/pasif köşe LED'ini çalıştıran kullanıcı systemd servisi.
- **RGB & Işık Şeridi Stüdyosu (OpenRGB gerekmez):**
  - 4 bölgeli klavye (`048d:ce00`) + ön ışık şeridi (`048d:6005`) için bağımsız parlaklık ve hız kontrolü.
  - Hazır profiller (Monster Yeşili, Turbo Ateş, Cyber Neon, Gökkuşağı Dalga, Müzik Ekolayzır, Müzik Bass, Buz Mavisi `#0024FF`, Gece/Kapalı) + özel profil kaydetme.
  - PipeWire Radix-2 FFT tabanlı simetrik **Müzik Ekolayzır** ve **Müzik Bass** animasyonları.
  - Mod tuşu ↔ RGB otomatik profil senkronizasyonu.
- **Canlı Sistem Monitörü:** CPU, GPU (NVIDIA), RAM, SSD, fan hızları ve canlı sıcaklık/kullanım grafiği.
- **Arka Plan Servisi & Sistem Tepsisi:** Pencere kapatılsa bile `monster-control-daemon.service` üzerinden RGB, mod senkronu ve GNOME sistem tepsisi ikonu çalışmaya devam eder; çift ikonu önlemek için TUXEDO tepsi ikonu gizlenir.

## Gereksinimler (Format Sonrası)

1. TUXEDO sürücüleri (`tuxedo-drivers`, `tuxedo-control-center`, `tuxedo-touchpad-switch` — TUXEDO APT deposundan).
2. Python GTK4 / Libadwaita / WebKit 6.0 paketleri (`./install.sh --install-deps` ile otomatik kurulur).

## Kurulum

```bash
git clone https://github.com/BerKill/monster-control-center.git
cd monster-control-center
chmod +x install.sh uninstall.sh
./install.sh --install-deps
```

> Zaten bağımlılıklar kuruluysa doğrudan `./install.sh` çalıştırabilirsin.
> Sadece kullanıcı dosyalarını güncellemek (sudo olmadan) için: `./install.sh --user-only`

## Kaldırma

```bash
./uninstall.sh                 # Kullanıcı dosyaları ve servisleri kaldırır
./uninstall.sh --purge-system  # /usr/local/bin/monster-mode-led, sudoers ve udev kurallarını da kaldırır
```
