import QtQuick 2.12

Rectangle {
    id: button
    property alias text: label.text
    property bool primary: false
    signal clicked()
    width: Math.max(96, label.implicitWidth + 32)
    height: primary ? 44 : 36
    radius: 8
    color: primary ? (mouse.containsMouse ? "#da3453" : "#c82b49")
                   : (mouse.containsMouse ? "#394248" : "#cd20282d")
    border.color: activeFocus ? "#ff96a5" : primary ? "transparent" : "#465056"
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    Keys.onSpacePressed: clicked()
    Text {
        id: label
        anchors.centerIn: parent
        color: "white"
        font.pixelSize: button.primary ? 16 : 14
        font.bold: button.primary
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
}
