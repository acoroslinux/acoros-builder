# Theme sources and customization

## Yaru

The theme files under `configs/custom_files/themes/Yaru-red` and
`configs/custom_files/themes/Yaru-red-dark`, and the corresponding icon themes,
are generated from the [upstream Yaru project](https://github.com/ubuntu/yaru).
The source archive was downloaded from the upstream repository and has SHA-256
`212d37b0aede3e35f567934942e1b52ca10766a68d52726b469ff29ddd3d7837`.

The upstream red accent was softened to `#B75062` before compiling GTK and icon
assets. The GTK 3 and GTK 4 styles also add restrained six-pixel control
rounding. The GTK 2 compatibility layer uses Murrine with the same palette.
Yaru's upstream license files and author list are installed alongside the
theme under `/usr/share/doc/acoros-yaru-theme`.

## Palette

The icon themes under `configs/custom_files/icons/Palette*` are based on the
[upstream Palette icon theme](https://github.com/mjkim0727/Palette-icon-theme).
The downloaded source archive has SHA-256
`cbd4b3170c93a863f505a7a64481138f4a4d1012d987685b1d13b5657d6d9257`.

Upstream files missing from the existing project variants were added while
preserving files already customized for AcorOS. Their `index.theme` files use
the matching Yaru-red variant, Breeze and `hicolor` fallbacks. Upstream notes that some Palette designs
originate in Papirus; Papirus is not an installed theme dependency or a runtime
fallback. The upstream README and GPL-3.0 license are installed under
`/usr/share/doc/acoros-palette-theme`.
