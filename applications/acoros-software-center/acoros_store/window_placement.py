# SPDX-License-Identifier: GPL-3.0-or-later
"""Place AçorOS application windows on the primary display on X11."""


def centered_origin(x, y, area_width, area_height, width, height):
    return x + max(0, (area_width - width) // 2), y + max(0, (area_height - height) // 2)


def build_centered(app, desktop_id):
    import sys
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQuickControls2 import QQuickStyle

    # Set the Wayland app ID before Aurora builds the first native window.
    qt_app = QGuiApplication.instance()
    if qt_app is None:
        QQuickStyle.setStyle("Basic")
        qt_app = QGuiApplication([desktop_id, *sys.argv[1:]])
    qt_app.setApplicationName(desktop_id)
    qt_app.setDesktopFileName(desktop_id)
    icon = QIcon.fromTheme(desktop_id, QIcon(f"/usr/share/icons/hicolor/scalable/apps/{desktop_id}.svg"))
    qt_app.setWindowIcon(icon)
    root = app.build()
    root.setIcon(icon)
    if QGuiApplication.platformName() != "xcb":
        return root

    def center(window):
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        frame = window.frameGeometry()
        window.setFramePosition(QPoint(*centered_origin(
            area.x(), area.y(), area.width(), area.height(), frame.width(), frame.height(),
        )))

    center(root)
    for secondary in app.windows:
        window = secondary.native
        if window.isVisible():
            center(window)
        window.visibleChanged.connect(lambda visible, target=window: center(target) if visible else None)
    return root
