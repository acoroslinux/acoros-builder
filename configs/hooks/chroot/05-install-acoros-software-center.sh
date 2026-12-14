#!/bin/bash
set -euo pipefail

package_file=/usr/local/share/acoros/software-center/aurora-ui-studio.deb
icon_cache_helper=/usr/libexec/acoros-rebuild-icon-caches
if [[ ! -f "$package_file" ]]; then
    echo "AcorOS Software Center requires the bundled Aurora UI package: $package_file" >&2
    exit 1
fi

packages=("$package_file" python3-gi gir1.2-glib-2.0 gir1.2-flatpak-1.0 gpg btrfs-progs grub-common fonts-unifont gtk-update-icon-cache cron)
if ! apt-get -s install -y --no-install-recommends "${packages[@]}" >/dev/null 2>&1; then
    echo "Skipping the AçorOS Software Center: Aurora UI dependencies are unavailable for this APT suite."
    rm -f "$package_file" /usr/share/applications/acoros-software-center.desktop \
        /usr/share/acoros/desktop/acoros-snapshot-manager.desktop /usr/bin/acoros-software-center /usr/bin/acoros-updates \
        /usr/share/dbus-1/system-services/org.acoros.Updates1.service \
        /usr/share/dbus-1/system.d/org.acoros.Updates1.conf /usr/share/polkit-1/actions/org.acoros.updates.policy \
        /usr/share/applications/acoros-welcome.desktop /etc/xdg/autostart/acoros-welcome.desktop \
        /usr/share/applications/acoros-system-tools.desktop /usr/libexec/acoros-apt-sources \
        /usr/libexec/acoros-enable-weekly-trim /usr/libexec/acoros-apt-remove-plan \
        "$icon_cache_helper"
    rm -rf /usr/lib/acoros-software-center
    rmdir --ignore-fail-on-non-empty /usr/local/share/acoros/software-center 2>/dev/null || true
    rm -f /usr/share/applications/acoros-{link-viewer,snapshot-recovery,grub-repair}.desktop
    if dpkg-query -W -f='${db:Status-Status}' apt-config-auto-update 2>/dev/null | grep -qx installed; then
        apt-get install -y --no-install-recommends package-update-indicator gnome-packagekit
    fi
    exit 0
fi

if [[ ! -x "$icon_cache_helper" ]]; then
    echo "AcorOS System Tools requires an executable system icon cache helper: $icon_cache_helper" >&2
    exit 1
fi

apt-get install -y --no-install-recommends "${packages[@]}"
# Start menu monitors before the first optional Flatpak installation.
install -d /etc/profile.d /etc/X11/Xsession.d /var/lib/flatpak/exports/share/applications
cat > /etc/profile.d/acoros-flatpak.sh <<'EOF'
# Login shells and Xsession can both source this file.
if [ -n "${HOME:-}" ]; then
    _acoros_user_exports=${XDG_DATA_HOME:-"$HOME/.local/share"}/flatpak/exports/share
    if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && [ ! -d "$_acoros_user_exports/applications" ]; then
        mkdir -p -- "$_acoros_user_exports/applications" 2>/dev/null || :
    fi
    XDG_DATA_DIRS=${XDG_DATA_DIRS:-/usr/local/share:/usr/share}
    for _acoros_exports in /var/lib/flatpak/exports/share "$_acoros_user_exports"; do
        case ":$XDG_DATA_DIRS:" in
            *":$_acoros_exports:"*|*":$_acoros_exports/:"*) ;;
            *) XDG_DATA_DIRS="$_acoros_exports:$XDG_DATA_DIRS" ;;
        esac
    done
    export XDG_DATA_DIRS
    unset _acoros_exports _acoros_user_exports
fi
EOF
ln -sf /etc/profile.d/acoros-flatpak.sh /etc/X11/Xsession.d/19acoros-flatpak

install -d /etc/cron.d /etc/xdg/autostart
cat > /etc/cron.d/acoros-updates <<'EOF'
17 * * * * root /usr/bin/python3 -I /usr/lib/acoros-software-center/acoros_store/automatic.py --system
EOF
chmod 0644 /etc/cron.d/acoros-updates
cat > /etc/xdg/autostart/acoros-personal-updates.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=AçorOS Personal Updates
TryExec=/usr/bin/acoros-updates
Exec=/usr/bin/acoros-updates --personal
Terminal=false
NoDisplay=true
EOF
if apt-get -s install -y --no-install-recommends gir1.2-webkit2-4.1 >/dev/null 2>&1; then
    apt-get install -y --no-install-recommends gir1.2-webkit2-4.1
fi
if apt-get -s install -y --no-install-recommends snapper >/dev/null 2>&1; then
    apt-get install -y --no-install-recommends snapper
fi
if apt-get -s install -y --no-install-recommends isenkram-cli >/dev/null 2>&1; then
    apt-get install -y --no-install-recommends isenkram-cli
fi

# Every XDG session uses the same indicator, including sessions started by dex.
cat > /etc/xdg/autostart/acoros-updates.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=AçorOS Update Indicator
Icon=acoros
TryExec=/usr/bin/acoros-updates
Exec=/usr/bin/acoros-updates --indicator
Terminal=false
EOF

# Only retire the legacy updater when no other installed package depends on it.
legacy=()
for pkg in package-update-indicator gnome-packagekit packagekit-tools packagekit; do
    if dpkg-query -W -f='${db:Status-Status}' "$pkg" 2>/dev/null | grep -qx installed; then
        legacy+=("$pkg")
    fi
done
if (( ${#legacy[@]} )); then
    if [[ ! -x /usr/bin/gnome-software && ! -x /usr/bin/plasma-discover && ! -x /usr/bin/apper ]] &&
       plan=$(LC_ALL=C apt-get -s --no-auto-remove remove "${legacy[@]}") &&
       awk '/^(Inst|Conf|Purg) / {exit 1}
            /^Remv / && $2 !~ /^(package-update-indicator|gnome-packagekit|packagekit-tools|packagekit)$/ {exit 1}' <<<"$plan"; then
        apt-get -y --no-auto-remove remove "${legacy[@]}"
    else
        echo "Keeping PackageKit for installed desktop dependencies."
    fi
fi

# A removed package can leave its autostart conffile behind.
for entry in /etc/xdg/autostart/{org.guido-berhoerster.code.,}package-update-indicator.desktop; do
    if [[ -f "$entry" ]]; then
        sed -i '/^Hidden=/d; /^\[Desktop Entry\]$/a Hidden=true' "$entry"
    fi
done

rm -f "$package_file"
rmdir --ignore-fail-on-non-empty /usr/local/share/acoros/software-center 2>/dev/null || true
