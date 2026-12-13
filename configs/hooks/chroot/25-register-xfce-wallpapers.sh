#!/bin/bash
set -euo pipefail

if [[ "${BUILD_DESKTOP:-}" != "xfce" ]]; then
    exit 0
fi

source_dir="/usr/share/backgrounds/atlantic"
backdrop_dirs=("/usr/share/xfce4/backdrops" "/usr/share/images/desktop-base")
if [[ ! -d "$source_dir" ]]; then
    echo "AçorOS wallpaper directory is missing: $source_dir" >&2
    exit 1
fi

shopt -s nullglob
wallpapers=()
for candidate in "$source_dir"/*.{jpg,jpeg,png,webp}; do
    [[ -f "$candidate" && ! -L "$candidate" ]] || continue
    wallpapers+=("$candidate")
done
if (( ${#wallpapers[@]} == 0 )); then
    echo "No AçorOS wallpapers found in $source_dir" >&2
    exit 1
fi

for backdrop_dir in "${backdrop_dirs[@]}"; do
    mkdir -p -- "$backdrop_dir"
    # Remove the duplicate alias registered by earlier builds.
    alias="$backdrop_dir/default-wallpaper.png"
    if [[ -L "$alias" && "$(readlink -- "$alias")" == "$source_dir/default-wallpaper.png" ]]; then
        rm -- "$alias"
    fi
    for wallpaper in "${wallpapers[@]}"; do
        destination="$backdrop_dir/${wallpaper##*/}"
        if [[ -L "$destination" && "$(readlink -- "$destination")" == "$wallpaper" ]]; then
            continue
        fi
        if [[ -e "$destination" || -L "$destination" ]]; then
            echo "Cannot register wallpaper; destination already exists: $destination" >&2
            exit 1
        fi
        ln -s -- "$wallpaper" "$destination"
    done
done

echo "Registered ${#wallpapers[@]} AçorOS wallpapers in the XFCE and desktop-base backdrop directories."
