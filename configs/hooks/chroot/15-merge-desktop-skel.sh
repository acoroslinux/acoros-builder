#!/bin/bash
set -euo pipefail

desktop="${BUILD_DESKTOP:-}"
if [[ ! "$desktop" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
    desktop=""
fi

merge_marked_defaults() {
    local destination_root="$1"
    local source_dir profile_name
    local marker=".acoros-desktop-profile"

    [[ -d "$destination_root" ]] || return 0

    for source_dir in "$destination_root"/*; do
        [[ -d "$source_dir" && ! -L "$source_dir" ]] || continue
        [[ -f "$source_dir/$marker" ]] || continue

        profile_name="${source_dir##*/}"
        if [[ -n "$desktop" && "$profile_name" == "$desktop" ]]; then
            echo "Merging '$desktop' desktop defaults into '$destination_root'..."
            cp -a -- "$source_dir/." "$destination_root/"
            rm -f -- "$destination_root/$marker"
        fi
        rm -rf -- "$source_dir"
    done
}

merge_marked_defaults /etc/skel
for home_dir in /home/*; do
    [[ -d "$home_dir" && ! -L "$home_dir" ]] || continue
    merge_marked_defaults "$home_dir"
done

echo "Desktop defaults merged and unused profile directories removed."
