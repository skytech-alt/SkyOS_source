#!/bin/bash
set -e

SOURCE_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ ! -f "$SOURCE_DIR/SkyOS.py" ]; then
    SOURCE_DIR=/root
fi
if [ ! -f "$SOURCE_DIR/SkyOS.py" ]; then
    echo "Нужен SkyOS.py рядом со скриптом или в /root." >&2
    exit 1
fi

DIST=${SKYOS_DEBIAN:-bookworm}
case "$DIST" in
    bookworm|trixie) ;;
    *) echo "SKYOS_DEBIAN должен быть bookworm или trixie" >&2; exit 1 ;;
esac
mkdir -p "/root/skyos_iso_build/$DIST" && cd "/root/skyos_iso_build/$DIST"

export DEBIAN_FRONTEND=noninteractive
apt_opts=(-o DPkg::Lock::Timeout=30 -o Acquire::Retries=2 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20)
apt-get "${apt_opts[@]}" update
apt-get "${apt_opts[@]}" install -y --no-remove live-build squashfs-tools xorriso isolinux syslinux-common python3-pil curl ca-certificates
MIRROR=
for candidate in "${SKYOS_MIRROR:-}" "https://deb.debian.org/debian/" "https://mirror.yandex.ru/debian/"; do
    [ -n "$candidate" ] || continue
    candidate="${candidate%/}/"
    if curl --fail --silent --show-error --location --connect-timeout 5 --max-time 15 \
            "${candidate}dists/$DIST/InRelease" -o /dev/null; then
        MIRROR=$candidate
        break
    fi
done
if [ -z "$MIRROR" ]; then
    echo "Нет доступного зеркала Debian для $DIST. Проверьте сеть или задайте SKYOS_MIRROR." >&2
    exit 1
fi
echo "Зеркало Debian: $MIRROR"

if [ -d cache ]; then
    echo "Используем локальный кэш пакетов..."
    lb clean
fi

lb config \
  --distribution "$DIST" \
  --debootstrap-options "--include=ca-certificates" \
  --architecture amd64 \
  --binary-images iso-hybrid \
  --iso-application "SkyOS 1.0.3.4" \
  --iso-publisher "SkyTechnology" \
  --iso-volume "SKYOS_1_0_3_4" \
  --mirror-bootstrap "$MIRROR" \
  --mirror-chroot "$MIRROR" \
  --mirror-binary "$MIRROR" \
  --bootappend-live "boot=live components quiet splash autologin" \
  --archive-areas "main contrib non-free non-free-firmware"

mkdir -p config/package-lists \
         config/includes.chroot/opt/skyos \
         config/includes.chroot/etc/xdg/openbox \
         config/includes.chroot/etc/lightdm/lightdm.conf.d \
         config/includes.chroot/usr/share/icons/default \
         config/includes.chroot/usr/share/plymouth/themes/spinner \
         config/bootloaders/isolinux \
         config/bootloaders/grub-pc \
         config/hooks/live \
         config/hooks/normal

cat << 'PKGS' > config/package-lists/skyos.list.chroot
xorg
xserver-xorg-video-all
xserver-xorg-input-all
mesa-utils
libgl1-mesa-dri
openbox
lightdm
x11-xserver-utils
breeze-cursor-theme
plymouth
plymouth-themes
firmware-linux-free
firmware-linux-nonfree
firmware-iwlwifi
firmware-realtek
firmware-atheros
firmware-brcm80211
network-manager
systemd-sysv
init-system-helpers
iproute2
wpasupplicant
rfkill
bluez
python3-dbus
python3-opencv
python3-pyaudio
ffmpeg
firefox-esr
firefox-esr-l10n-ru
pkexec
polkitd
lxpolkit
pulseaudio
pulseaudio-utils
pulseaudio-module-bluetooth
alsa-utils
sound-theme-freedesktop
python3
python3-tk
python3-pil
python3-pil.imagetk
python3-psutil
python3-requests
python3-vlc
python3-pip
python3-venv
vlc
vlc-plugin-base
libavcodec-extra
libmad0
wine
wine64
wmctrl
xclip
udisks2
scrot
poppler-utils
ca-certificates
libxcb-cursor0
libnss3
libxcomposite1
libxdamage1
libxrandr2
libgl1
libxcursor1
libxi6
libxinerama1
libxxf86vm1
libgbm1
libxkbcommon-x11-0
fonts-dejavu
fonts-noto-color-emoji
PKGS
if [ "$DIST" = trixie ]; then
    echo libasound2t64 >> config/package-lists/skyos.list.chroot
else
    echo libasound2 >> config/package-lists/skyos.list.chroot
fi
install -d config/includes.chroot/etc/apt/apt.conf.d
cat > config/includes.chroot/etc/apt/apt.conf.d/80skyos-network <<'APT'
Acquire::Retries "2";
Acquire::http::Timeout "20";
Acquire::https::Timeout "20";
APT

install -m 755 "$SOURCE_DIR/SkyOS.py" config/includes.chroot/opt/skyos/SkyOS.py
if [ -d "$SOURCE_DIR/skyos-assets" ]; then
    install -d config/includes.chroot/opt/skyos/skyos-assets
    install -m 644 "$SOURCE_DIR"/skyos-assets/*.png config/includes.chroot/opt/skyos/skyos-assets/
fi
# Если пакет из предыдущей сборки остался в config, live-build увидит сразу две версии.
install -d config/packages.chroot
rm -f -- config/packages.chroot/stasyavpn_0.1.0_amd64.deb

stage_package() {
    local name=$1 hash=$2 directory=$3 source url tmp
    tmp=$(mktemp "$directory/.skyos-download.XXXXXXXX")
    for source in "$SOURCE_DIR/$name" "$directory/$name"; do
        if [ -f "$source" ] && printf '%s  %s\n' "$hash" "$source" | sha256sum --check --status; then
            cp -- "$source" "$tmp"
            break
        fi
    done
    if ! printf '%s  %s\n' "$hash" "$tmp" | sha256sum --check --status; then
        for url in "https://raw.githubusercontent.com/skytech-alt/SkyOS_source/main/$name" \
                   "https://api.github.com/repos/skytech-alt/SkyOS_source/contents/$name?ref=main"; do
            if curl -fLsS --proto '=https' --connect-timeout 8 --max-time 60 --max-filesize 4194304 \
                    -H 'Accept: application/vnd.github.raw+json' "$url" -o "$tmp" &&
                    printf '%s  %s\n' "$hash" "$tmp" | sha256sum --check --status; then
                break
            fi
        done
    fi
    if ! printf '%s  %s\n' "$hash" "$tmp" | sha256sum --check --status; then
        echo "Не удалось получить проверенный пакет $name" >&2
        rm -f -- "$tmp"
        return 1
    fi
    chmod 644 "$tmp"
    mv -f -- "$tmp" "$directory/$name"
}

stage_package stasyavpn_0.1.0+skyos1_amd64.deb \
    8458745fff08efc19039177d1764e1656c16b83a28db3668cdd034f72360f535 config/packages.chroot
stage_package skylauncher_0.1.1_amd64.deb \
    a44a744317806ab437b628e166a88e8185b2ab4f0af4fe58f829a095a1e936e6 config/includes.chroot/opt/skyos

firefox=config/includes.chroot/usr/lib/firefox-esr
mkdir -p "$firefox/defaults/pref"
cat << 'PREFS' > "$firefox/defaults/pref/skyos.js"
pref("general.config.filename", "skyos.cfg");
pref("general.config.obscure_value", 0);
PREFS
cat << 'CFG' > "$firefox/skyos.cfg"
// SkyOS: per-session downloads
var downloads = getenv("SKYOS_DOWNLOADS");
if (downloads) {
    lockPref("browser.download.folderList", 2);
    lockPref("browser.download.dir", downloads);
    lockPref("browser.download.useDownloadDir", true);
    lockPref("browser.download.start_downloads_in_tmp_dir", false);
}
CFG
cat << 'USERS' > config/includes.chroot/opt/skyos/users.json
{"SkyMonder": "03ac674216f3e15c761ee1a5e255f067953623c8b388b4459e13f978d7c846f4"}
USERS

export SOURCE_DIR
python3 - << 'PYIMG'
import os
from PIL import Image, ImageDraw

logo = os.path.join(os.environ["SOURCE_DIR"], "logo.png")
if os.path.exists(logo):
    print("🎨 Найден logo.png — адаптируем для меню загрузки и Plymouth...")
    src = Image.open(logo).convert("RGB")
    boot_bg = src.resize((640, 480), Image.Resampling.LANCZOS)
    boot_bg.save("config/bootloaders/isolinux/splash.png", "PNG")
    boot_bg.save("config/bootloaders/grub-pc/splash.png", "PNG")
    wm = src.resize((256, 256), Image.Resampling.LANCZOS)
    wm.save("config/includes.chroot/usr/share/plymouth/themes/spinner/watermark.png", "PNG")
    wm.save("config/includes.chroot/opt/skyos/logo.png", "PNG")
else:
    print("⚠️ /root/logo.png не найден — создаём стандартный тёмный фон...")
    img = Image.new("RGB", (640, 480), "#0b0f19")
    draw = ImageDraw.Draw(img)
    draw.text((255, 55), "SkyOS 1.0.3.4", fill="#38bdf8")
    img.save("config/bootloaders/isolinux/splash.png", "PNG")
    img.save("config/bootloaders/grub-pc/splash.png", "PNG")
PYIMG

cp -r /usr/share/live/build/bootloaders/isolinux/* config/bootloaders/isolinux/ 2>/dev/null || true
cat << 'ISO_MENU' > config/bootloaders/isolinux/menu.cfg
menu hshift 0
menu width 82
menu title SkyOS 1.0.3.4 — Boot Menu
include stdmenu.cfg
menu background splash.png

label live-amd64
    menu label ^Start SkyOS 1.0.3.4 Live (64-bit)
    menu default
    linux /live/vmlinuz
    initrd /live/initrd.img
    append boot=live components quiet splash autologin

label live-virtualbox
    menu label ^VirtualBox compatibility (alternate timer)
    linux /live/vmlinuz
    initrd /live/initrd.img
    append boot=live components autologin clocksource=acpi_pm nohz=off

label live-failsafe
    menu label ^Start SkyOS (Safe Graphics Mode)
    linux /live/vmlinuz
    initrd /live/initrd.img
    append boot=live components nomodeset quiet splash autologin
ISO_MENU

cp -r /usr/share/live/build/bootloaders/grub-pc/* config/bootloaders/grub-pc/ 2>/dev/null || true
cat << 'GRUB_CFG' > config/bootloaders/grub-pc/grub.cfg
set default=0
set timeout=5
set menu_color_normal=cyan/black
set menu_color_highlight=black/light-cyan

menuentry "Start SkyOS 1.0.3.4 Live (64-bit)" {
    linux /live/vmlinuz boot=live components quiet splash autologin
    initrd /live/initrd.img
}

menuentry "SkyOS - VirtualBox compatibility (alternate timer)" {
    linux /live/vmlinuz boot=live components autologin clocksource=acpi_pm nohz=off
    initrd /live/initrd.img
}

menuentry "Start SkyOS (Safe Graphics Mode)" {
    linux /live/vmlinuz boot=live components nomodeset quiet splash autologin
    initrd /live/initrd.img
}
GRUB_CFG

cat << 'CUR' > config/includes.chroot/usr/share/icons/default/index.theme
[Icon Theme]
Name=Default
Inherits=breeze_cursors
CUR

cat << 'HOOK' > config/hooks/live/01-skyos-setup.hook.chroot
#!/bin/sh
set -e
chmod 755 /opt/skyos
chmod 755 /opt/skyos/SkyOS.py
echo "SkyOS 1.0.3.4" > /etc/issue
sed -i 's/PRETTY_NAME=.*/PRETTY_NAME="SkyOS 1.0.3.4 (SkyTechnology)"/' /etc/os-release || true
systemctl enable NetworkManager
systemctl enable bluetooth || true
update-alternatives --set x-www-browser /usr/bin/firefox-esr
test -x /usr/bin/firefox-esr
test -x /usr/bin/pactl
test -x /usr/bin/ffmpeg
test -x /usr/bin/lxpolkit
test -x /usr/bin/amixer
test -x /usr/bin/dpkg-deb
test -s /opt/skyos/skylauncher_0.1.1_amd64.deb
/usr/bin/python3 -c 'import tkinter, PIL.ImageTk, cv2, pyaudio, psutil, requests, vlc, dbus'
test -x /usr/bin/stasyavpn
test -x /usr/lib/stasyavpn/stasyavpnd
systemctl enable stasyavpn.socket
# Отсутствие дополнений Wine не должно отменять установку wine32.
if dpkg --add-architecture i386 && apt-get update; then
    apt-get install -y --no-remove wine32:i386 cabextract || echo "Wine32 недоступен" >&2
    apt-get install -y --no-remove winetricks || echo "Winetricks недоступен" >&2
fi
dpkg --audit
apt-get check
if [ -f /opt/skyos/logo.png ]; then
    find /usr/share/desktop-base /usr/share/plymouth -type f -name "*logo*.png" -exec cp /opt/skyos/logo.png {} \; 2>/dev/null || true
    cp /opt/skyos/logo.png /usr/share/plymouth/themes/spinner/watermark.png 2>/dev/null || true
fi
plymouth-set-default-theme -R spinner || true
timeout 120 pip3 install --retries 1 --timeout 15 --break-system-packages skyforge-lang || echo "SkyForge package unavailable" >&2
HOOK
chmod +x config/hooks/live/01-skyos-setup.hook.chroot

cat << 'BHOOK' > config/hooks/normal/99-brand-iso.hook.binary
#!/bin/sh
find binary/isolinux binary/boot/grub -type f \( -name "*.cfg" -o -name "*.txt" \) -exec sed -i 's/Debian GNU\/Linux/SkyOS 1.0.3.4/g; s/Debian/SkyOS/g' {} + 2>/dev/null || true
BHOOK
chmod +x config/hooks/normal/99-brand-iso.hook.binary

cat << 'RC' > config/includes.chroot/etc/xdg/openbox/rc.xml
<?xml version="1.0" encoding="UTF-8"?>
<openbox_config xmlns="http://openbox.org">
  <applications>
    <application title="SkyOS * - * - Пользователь: *">
      <decor>no</decor>
      <maximized>yes</maximized>
      <layer>below</layer>
      <position>
        <x>0</x>
        <y>0</y>
      </position>
    </application>
  </applications>
</openbox_config>
RC

cat << 'AUTO' > config/includes.chroot/etc/xdg/openbox/autostart
xset s off &
xset -dpms &
rfkill unblock all &
pulseaudio --start &
lxpolkit &
timeout 4 amixer sset Master unmute >/dev/null 2>&1 &
timeout 4 amixer sset Master 85% >/dev/null 2>&1 &
xsetroot -cursor_name left_ptr &
setxkbmap -layout us,ru -option grp:alt_shift_toggle,grp:ctrl_shift_toggle &
export SKYOS_ISO=1
cd /opt/skyos
(
    update="$HOME/SkyOS_User/Updates/SkyOS.py"
    if [ -f "$update" ]; then
        /usr/bin/python3 "$update" && exit 0
        echo "Не удалось запустить обновление, загружаем версию с ISO." >&2
    fi
    /usr/bin/python3 /opt/skyos/SkyOS.py
) &
AUTO

cat << 'LGT' > config/includes.chroot/etc/lightdm/lightdm.conf.d/50-autologin.conf
[Seat:*]
autologin-user=user
autologin-user-timeout=0
user-session=openbox
LGT

lb build
echo "🎉 ГОТОВО! Финальный образ SkyOS 1.0.3.4: /root/skyos_iso_build/$DIST/live-image-amd64.hybrid.iso"
