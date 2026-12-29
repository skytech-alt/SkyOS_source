#!/bin/bash
set -e

if [ ! -f /root/SkyOS.py ]; then
    echo "❌ Файл /root/SkyOS.py не найден!"
    exit 1
fi

mkdir -p /root/skyos_iso_build && cd /root/skyos_iso_build

H_DEB="mirror.yandex.ru"
MIRROR="http://$H_DEB/debian/"

apt-get update && apt-get install -y python3-pil

if [ ! -d "cache" ]; then
    apt-get install -y live-build squashfs-tools xorriso isolinux syslinux-common python3-pil
else
    echo "♻️ Используем локальный кэш пакетов..."
    rm -rf chroot binary .build
fi

lb config \
  --distribution bookworm \
  --architecture amd64 \
  --binary-images iso-hybrid \
  --iso-application "SkyOS 1.0.1.9" \
  --iso-publisher "SkyTechnology" \
  --iso-volume "SKYOS_1_0_1_9" \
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
wpasupplicant
rfkill
bluez
pulseaudio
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
libasound2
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

install -m 755 /root/SkyOS.py config/includes.chroot/opt/skyos/SkyOS.py
if [ -f /root/skylauncher_0.1.1_amd64.deb ]; then
    install -m 644 /root/skylauncher_0.1.1_amd64.deb config/includes.chroot/opt/skyos/
fi
cat << 'USERS' > config/includes.chroot/opt/skyos/users.json
{"SkyMonder": "03ac674216f3e15c761ee1a5e255f067953623c8b388b4459e13f978d7c846f4"}
USERS

python3 - << 'PYIMG'
import os
from PIL import Image, ImageDraw

if os.path.exists("/root/logo.png"):
    print("🎨 Найден /root/logo.png — адаптируем для меню загрузки и Plymouth...")
    src = Image.open("/root/logo.png").convert("RGB")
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
    draw.text((255, 55), "SkyOS 1.0.1.9", fill="#38bdf8")
    img.save("config/bootloaders/isolinux/splash.png", "PNG")
    img.save("config/bootloaders/grub-pc/splash.png", "PNG")
PYIMG

cp -r /usr/share/live/build/bootloaders/isolinux/* config/bootloaders/isolinux/ 2>/dev/null || true
cat << 'ISO_MENU' > config/bootloaders/isolinux/menu.cfg
menu hshift 0
menu width 82
menu title SkyOS 1.0.1.9 — Boot Menu
include stdmenu.cfg
menu background splash.png

label live-amd64
    menu label ^Start SkyOS 1.0.1.9 Live (64-bit)
    menu default
    linux /live/vmlinuz
    initrd /live/initrd.img
    append boot=live components quiet splash autologin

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

menuentry "Start SkyOS 1.0.1.9 Live (64-bit)" {
    linux /live/vmlinuz boot=live components quiet splash autologin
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
chmod 755 /opt/skyos
chmod 755 /opt/skyos/SkyOS.py
echo "SkyOS 1.0.1.9" > /etc/issue
sed -i 's/PRETTY_NAME=.*/PRETTY_NAME="SkyOS 1.0.1.9 (SkyTechnology)"/' /etc/os-release || true
systemctl enable NetworkManager || true
systemctl enable bluetooth || true
dpkg --add-architecture i386 && apt-get update && apt-get install -y wine32 wine-mono wine-gecko winetricks cabextract || true
if [ -f /opt/skyos/logo.png ]; then
    find /usr/share/desktop-base /usr/share/plymouth -type f -name "*logo*.png" -exec cp /opt/skyos/logo.png {} \; 2>/dev/null || true
    cp /opt/skyos/logo.png /usr/share/plymouth/themes/spinner/watermark.png 2>/dev/null || true
fi
plymouth-set-default-theme -R spinner || true
pip3 install --break-system-packages PySide6 skyforge-lang
HOOK
chmod +x config/hooks/live/01-skyos-setup.hook.chroot

cat << 'BHOOK' > config/hooks/normal/99-brand-iso.hook.binary
#!/bin/sh
find binary/isolinux binary/boot/grub -type f \( -name "*.cfg" -o -name "*.txt" \) -exec sed -i 's/Debian GNU\/Linux/SkyOS 1.0.1.9/g; s/Debian/SkyOS/g' {} + 2>/dev/null || true
BHOOK
chmod +x config/hooks/normal/99-brand-iso.hook.binary

cat << 'RC' > config/includes.chroot/etc/xdg/openbox/rc.xml
<?xml version="1.0" encoding="UTF-8"?>
<openbox_config xmlns="http://openbox.org">
  <applications>
    <application title="SkyOS*">
      <decor>no</decor>
      <maximized>no</maximized>
      <layer>below</layer>
      <position>
        <x>0</x>
        <y>0</y>
      </position>
    </application>
    <application class="*">
      <decor>yes</decor>
      <maximized>no</maximized>
    </application>
  </applications>
</openbox_config>
RC

cat << 'AUTO' > config/includes.chroot/etc/xdg/openbox/autostart
xset s off &
xset -dpms &
rfkill unblock all &
pulseaudio --start &
amixer sset Master unmute >/dev/null 2>&1 || true
amixer sset Master 85% >/dev/null 2>&1 || true
xsetroot -cursor_name left_ptr &
setxkbmap -layout us,ru -option grp:alt_shift_toggle,grp:ctrl_shift_toggle &
sleep 2
export SKYOS_ISO=1
cd /opt/skyos
python3 /opt/skyos/SkyOS.py &
AUTO

cat << 'LGT' > config/includes.chroot/etc/lightdm/lightdm.conf.d/50-autologin.conf
[Seat:*]
autologin-user=user
autologin-user-timeout=0
user-session=openbox
LGT

lb build
echo "🎉 ГОТОВО! Финальный образ SkyOS 1.0.1.9: /root/skyos_iso_build/live-image-amd64.hybrid.iso"
