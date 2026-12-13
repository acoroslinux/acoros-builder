loadTemplate("org.kde.plasma.desktop.defaultPanel")

for (const panel of panels()) {
    for (const widget of panel.widgets()) {
        if (widget.type === "org.kde.plasma.kickoff") {
            widget.currentConfigGroup = ["General"]
            widget.writeConfig("icon", "/usr/share/pixmaps/acoros.png")
        } else if (widget.type === "org.kde.plasma.icontasks") {
            widget.currentConfigGroup = ["General"]
            // Plasma expects a StringList, so pass each launcher as a separate entry.
            widget.writeConfig("launchers", [
                "applications:systemsettings.desktop",
                "preferred://filemanager",
                "preferred://browser"
            ])
        }
    }
}

for (const desktop of desktopsForActivity(currentActivity())) {
    desktop.wallpaperPlugin = "org.kde.image"
    desktop.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"]
    desktop.writeConfig("Image", "file:///usr/share/backgrounds/atlantic/acoros-yaru-dark-default.png")
}
