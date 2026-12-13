#!/bin/bash
set -euo pipefail

# Use the native theme as the Qt version reference for each greeter.
case "${BUILD_DESKTOP:-}" in
    kde) source_theme=/usr/share/sddm/themes/breeze ;;
    lxqt) source_theme=/usr/share/sddm/themes/debian-maui ;;
    *) exit 0 ;;
esac
theme=/usr/share/sddm/themes/acoros
wallpaper=/usr/share/backgrounds/atlantic/acoros-yaru-dark-default.png
install -d "$theme" /etc/sddm.conf.d
test -s "$theme/Atlantic.qml"
printf '[General]\nbackground=%s\n' "$wallpaper" > "$theme/theme.conf"
# Match the greeter version shipped by the distribution.
sed -i '/^QtVersion=/d' "$theme/metadata.desktop"
sed -n '/^QtVersion=/p' "$source_theme/metadata.desktop" >> "$theme/metadata.desktop"
ln -sfn "$wallpaper" "$theme/preview.png"

cat > /etc/sddm.conf.d/90-acoros-theme.conf <<'THEME'
[Theme]
Current=acoros
CursorTheme=Yaru
CursorSize=24
Font=Cantarell,10,-1,5,50,0,0,0,0,0
THEME

# The greeter runs under its own account, before a user's settings are loaded.
[[ "$BUILD_DESKTOP" == kde ]] || exit 0
greeter_home="$(getent passwd sddm | cut -d: -f6)"
if [[ "$greeter_home" == /var/lib/sddm ]]; then
    install -d -o sddm -g sddm "$greeter_home/.config"
    sed 's/^Theme=Yaru-red-dark$/Theme=breeze-dark/' /etc/skel/.config/kdeglobals > "$greeter_home/.config/kdeglobals"
    chown sddm:sddm "$greeter_home/.config/kdeglobals"
fi
