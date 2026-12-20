#!/bin/bash
set -e

if [ ! -f /root/SkyOS.py ]; then
    echo "❌ Файл /root/SkyOS.py не найден!"
    exit 1
fi

mkdir -p /root/skyos_iso_build && cd /root/skyos_iso_build

H_DEB="mirror.yandex.ru"
MIRROR="http://$H_DEB/debian/"

if [ ! -d "cache" ]; then
    apt-get update
    apt-get install -y live-build squashfs-tools xorriso isolinux syslinux-common
    lb config \
      --distribution bookworm \
      --architecture amd64 \
      --binary-images iso-hybrid \
      --mirror-bootstrap "$MIRROR" \
      --mirror-chroot "$MIRROR" \
      --mirror-binary "$MIRROR" \
      --bootappend-live "boot=live components quiet splash autologin" \
      --archive-areas "main contrib non-free non-free-firmware"
else
    echo "♻️ Используем локальный кэш пакетов..."
    rm -rf chroot binary .build
    mkdir -p .build && touch .build/config
fi

mkdir -p config/package-lists \
         config/includes.chroot/opt/skyos \
         config/includes.chroot/etc/xdg/openbox \
         config/includes.chroot/etc/lightdm/lightdm.conf.d \
         config/includes.chroot/usr/share/icons/default \
         config/hooks/live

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
firmware-linux-free
firmware-linux-nonfree
firmware-iwlwifi
firmware-realtek
firmware-atheros
firmware-brcm80211
bluez
pulseaudio
pulseaudio-module-bluetooth
network-manager
python3
python3-tk
python3-pil
python3-pil.imagetk
python3-psutil
python3-requests
python3-vlc
python3-pip
vlc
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
libgbm1
libxkbcommon-x11-0
fonts-dejavu
fonts-noto-color-emoji
wpasupplicant
rfkill
PKGS

cp /root/SkyOS.py config/includes.chroot/opt/skyos/SkyOS.py
cat << 'USERS' > config/includes.chroot/opt/skyos/users.json
{"SkyMonder": "03ac674216f3e15c761ee1a5e255f067953623c8b388b4459e13f978d7c846f4"}
USERS

cat << 'CUR' > config/includes.chroot/usr/share/icons/default/index.theme
[Icon Theme]
Name=Default
Inherits=breeze_cursors
CUR

cat << 'HOOK' > config/hooks/live/01-pip-packages.hook.chroot
#!/bin/sh
chmod -R 777 /opt/skyos
systemctl enable bluetooth || true
systemctl enable NetworkManager || true
pip3 install --break-system-packages PySide6 skyforge-lang
HOOK
chmod +x config/hooks/live/01-pip-packages.hook.chroot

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
echo "🎉 ГОТОВО! Финальный образ SkyOS 1.0.0.6: /root/skyos_iso_build/live-image-amd64.hybrid.iso"
