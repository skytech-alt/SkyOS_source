#!/bin/bash
set -e

if [ ! -f /root/SkyOS.py ]; then
    echo "❌ Файл /root/SkyOS.py не найден!"
    exit 1
fi

mkdir -p /root/skyos_iso_build && cd /root/skyos_iso_build

H_DEB="mirror.yandex.ru"
MIRROR="http://$H_DEB/debian/"
PYPI="http://$H_DEB/pypi/simple/"

# Если папка собирается впервые — настраиваем lb config; если уже есть — оставляем кэш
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
    echo "♻️ Используем уже скачанный локальный кэш пакетов (без скачивания из сети)..."
    lb clean --chroot --binary
fi

mkdir -p config/package-lists \
         config/includes.chroot/opt/skyos \
         config/includes.chroot/etc/xdg/openbox \
         config/includes.chroot/etc/lightdm/lightdm.conf.d \
         config/hooks/live

cat << 'PKGS' > config/package-lists/skyos.list.chroot
xorg
openbox
lightdm
python3
python3-tk
python3-pil
python3-pil.imagetk
python3-psutil
python3-requests
python3-vlc
python3-pip
vlc
network-manager
pulseaudio
fonts-dejavu
fonts-noto-color-emoji
PKGS

# Копируем обновлённый SkyOS.py и предустановленного юзера SkyMonder (пароль 1234)
cp /root/SkyOS.py config/includes.chroot/opt/skyos/SkyOS.py
cat << 'USERS' > config/includes.chroot/opt/skyos/users.json
{"SkyMonder": "03ac674216f3e15c761ee1a5e255f067953623c8b388b4459e13f978d7c846f4"}
USERS

cat << HOOK > config/hooks/live/01-pip-packages.hook.chroot
#!/bin/sh
chmod -R 777 /opt/skyos
pip3 install --break-system-packages -i $PYPI --trusted-host $H_DEB PySide6 skyforge-lang || true
HOOK
chmod +x config/hooks/live/01-pip-packages.hook.chroot

# Правила Openbox: убираем рамку ТОЛЬКО у главного окна SkyOS, остальные окна с заголовком и крестиком
cat << 'RC' > config/includes.chroot/etc/xdg/openbox/rc.xml
<?xml version="1.0" encoding="UTF-8"?>
<openbox_config xmlns="http://openbox.org">
  <applications>
    <application title="SkyOS*">
      <decor>no</decor>
      <maximized>yes</maximized>
      <layer>below</layer>
    </application>
    <application class="*">
      <decor>yes</decor>
      <maximized>no</maximized>
    </application>
  </applications>
</openbox_config>
RC

# Одиночный запуск SkyOS без цикла перезапуска (убирает мигание)
cat << 'AUTO' > config/includes.chroot/etc/xdg/openbox/autostart
xset s off &
xset -dpms &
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
echo "🎉 ГОТОВО! Финальный образ: /root/skyos_iso_build/live-image-amd64.hybrid.iso"
