#!/bin/bash
set -euo pipefail

# A reused root may already contain packages blocked for this build.
[[ ${HOOK_PHASE:-} == chroot && -n ${BUILD_EXCLUDE_PACKAGES:-} ]] || exit 0
export LC_ALL=C DEBIAN_FRONTEND=noninteractive
read -ra excluded <<< "$BUILD_EXCLUDE_PACKAGES"
declare -A allowed=()
for package in "${excluded[@]}"; do
    [[ $package =~ ^[a-z0-9][a-z0-9+.-]+$ ]] || exit 1
    allowed[$package]=1
done

inventory=$(dpkg-query -W -f='${Package} ${Architecture} ${db:Status-Status}\n')
targets=()
while read -r package arch status; do
    [[ $status == installed && -n ${allowed[$package]:-} ]] || continue
    if [[ $arch == all ]]; then
        targets+=("$package")
    else
        targets+=("$package:$arch")
    fi
done <<< "$inventory"
(( ${#targets[@]} )) || exit 0

# Never auto-remove unrelated dependencies or install a replacement player.
args=(-y --no-install-recommends -o APT::Get::AutomaticRemove=false remove -- "${targets[@]}")
plan=$(apt-get --simulate "${args[@]}")
while read -r action name rest; do
    case "$action" in
        Remv) [[ -n ${allowed[${name%%:*}]:-} ]] && continue ;;
        Inst|Purg|Conf) ;;
        *) continue ;;
    esac
    echo "Unexpected package change ($action $name). Rebuild with --clean." >&2
    exit 1
done <<< "$plan"
apt-get "${args[@]}"
