# AcorOS appearance themes

The XFCE image uses GTK themes and icons derived from the upstream Yaru and
Palette projects. The selected GTK theme is `Yaru-red-dark`; its muted coral
accent and rounded controls are built from Yaru source. Yaru names its Xfwm
themes independently of GTK accent variants, so the matching dark frame theme
is `Yaru-dark` and the light frame theme is `Yaru`. GTK 2 applications
use the matching Murrine compatibility style. GTK 3 and GTK 4 use the compiled
upstream Yaru styles.

The default icon theme is `Palette-Dark`. Palette's missing-icon fallback is
the matching Yaru-red variant, Breeze, then `hicolor`, so the image does not
need the Papirus theme.
`Palette` and `Palette-Light` remain available as alternatives.

The Yaru and Palette licenses, upstream readmes and source provenance are
installed under `/usr/share/doc/acoros-yaru-theme` and
`/usr/share/doc/acoros-palette-theme`. Build inputs and AcorOS adjustments are
recorded in [theme sources and customization](theme-sources.md).

Qt applications also have light and dark Atlantic color palettes. The `.colors`
files are installed for KDE Plasma, and Qt 5/Qt 6 palette files are installed
in the shared color directories used by `qt5ct` and `qt6ct`. If one of those
tools is installed and its platform theme plugin is enabled for the session,
select the matching palette there. These palettes style Qt widgets; they do not
replace a Qt widget style or recolor every Qt Quick application.

The GRUB menu uses the Azores blue-hour artwork, the AçorOS mark, the system's
Unicode GRUB font and a nine-slice selection highlight. The same theme assets
are used by the ISO boot menu and the installed system's boot menu.
