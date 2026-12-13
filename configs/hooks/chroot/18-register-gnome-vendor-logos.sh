#!/bin/bash
set -euo pipefail

[[ ${BUILD_DESKTOP:-} == gnome || ${BUILD_DESKTOP:-} == gnome-flashback ]] || exit 0

assets=/usr/share/desktop-base/acoros-logos
icons=/usr/share/icons/vendor
arguments=(--install /usr/share/images/vendor-logos vendor-logos "$assets" 100)

for variant in '' -symbolic -white; do
    source_name=emblem$variant
    if [[ -z "$variant" ]]; then
        source_name=logo
    fi
    link_name=emblem-vendor$variant
    for size in 64 128 256; do
        arguments+=(--slave "$icons/${size}x$size/emblems/$link_name.png"
            "$link_name-$size" "$assets/$source_name-$size.png")
    done
    arguments+=(--slave "$icons/scalable/emblems/$link_name.svg"
        "$link_name-scalable" "$assets/$source_name.svg")
done

update-alternatives "${arguments[@]}"
