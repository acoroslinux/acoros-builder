import QtQuick 2.12
import SddmComponents 2.0

Rectangle {
    id: root
    width: 1024
    height: 768
    color: "#10242c"
    property real inset: Math.min(width * 0.1, 180)
    property bool pending: false
    property string message: ""
    property date now: new Date()
    TextConstants { id: strings }
    Timer { interval: 1000; repeat: true; running: true; onTriggered: root.now = new Date() }

    function login() {
        if (pending || !username.text.trim() || session.index < 0)
            return
        pending = true
        message = ""
        sddm.login(username.text.trim(), password.text, session.index)
        password.clear()
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.pending = false
            root.message = strings.loginFailed
            password.forceActiveFocus()
        }
        function onInformationMessage(message) { root.message = message }
    }

    Image {
        anchors.fill: parent
        source: Qt.resolvedUrl(config.background)
        fillMode: Image.PreserveAspectCrop
    }

    Row {
        x: root.inset
        y: Math.min(42, root.height * 0.05)
        spacing: 12
        z: 2
        ComboBox {
            id: session
            width: Math.min(226, root.width * 0.32)
            height: 34
            model: sessionModel
            index: Math.max(0, sessionModel.lastIndex)
            KeyNavigation.tab: layoutSelector
            Accessible.name: strings.session
            color: "#182126"; menuColor: color; arrowColor: color
            borderColor: "#465056"; textColor: "white"
            hoverColor: "#ae2b45"; focusColor: "#ff96a5"
            font.pixelSize: 14
            Text { anchors.right: parent.right; anchors.rightMargin: 6; anchors.verticalCenter: parent.verticalCenter; color: "white"; text: "⌄" }
        }
        LayoutBox {
            id: layoutSelector
            visible: keyboard.enabled && keyboard.layouts.length > 0
            KeyNavigation.tab: username
            Accessible.name: strings.layout
            width: 98
            height: 34
            color: session.color; menuColor: color; arrowColor: color
            borderColor: session.borderColor; textColor: "white"
            hoverColor: session.hoverColor; focusColor: session.focusColor
            rowDelegate: Text {
                anchors.fill: parent
                anchors.leftMargin: 10
                verticalAlignment: Text.AlignVCenter
                color: "white"
                text: parent.modelItem ? parent.modelItem.modelData.shortName.toUpperCase() : ""
            }
            Text { anchors.right: parent.right; anchors.rightMargin: 6; anchors.verticalCenter: parent.verticalCenter; color: "white"; text: "⌄" }
        }
    }

    Column {
        x: root.inset
        anchors.verticalCenter: parent.verticalCenter
        width: Math.min(350, root.width * 0.46)
        spacing: 12
        Text {
            text: Qt.formatTime(root.now, "HH:mm")
            color: "white"
            font.pixelSize: Math.min(78, root.height * 0.095)
            font.weight: Font.Light
        }
        Text {
            text: Qt.formatDate(root.now, "dddd, d MMMM yyyy")
            color: "#e1e6e9"
            font.pixelSize: 18
            width: parent.width
            fontSizeMode: Text.HorizontalFit
            minimumPixelSize: 12
        }
        Item { width: 1; height: Math.min(22, root.height * 0.025) }
        Rectangle {
            width: parent.width
            height: 44
            color: "#e51f272b"
            radius: 8
            border.color: username.activeFocus ? "#ff96a5" : "#536066"
            TextInput {
                id: username
                x: 14
                width: parent.width - 28 - (users.count > 1 ? 80 : 0)
                anchors.verticalCenter: parent.verticalCenter
                activeFocusOnTab: true
                Accessible.name: strings.userName
                color: "white"
                font.pixelSize: 16
                clip: true
                selectByMouse: true
                onTextChanged: password.clear()
                onAccepted: password.forceActiveFocus()
                Text { text: strings.userName; visible: !username.text; color: "#bec7cb"; font: username.font }
            }
            Row {
                anchors.right: parent.right
                visible: users.count > 1
                Repeater {
                    model: ["‹", "›"]
                    Text {
                        width: 40; height: 44
                        text: modelData
                        color: "white"
                        font.pixelSize: 24
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        MouseArea {
                            anchors.fill: parent
                            onClicked: {
                                users.currentIndex = (users.currentIndex + users.count + (index ? 1 : -1)) % users.count
                                password.forceActiveFocus()
                            }
                        }
                    }
                }
            }
            ListView {
                id: users
                visible: false
                width: 1; height: 1
                model: userModel
                currentIndex: Math.max(0, userModel.lastIndex)
                delegate: Item { width: 1; height: 1; property string loginName: model.name }
                onCurrentItemChanged: if (currentItem) username.text = currentItem.loginName
            }
        }
        Rectangle {
            width: parent.width
            height: 44
            color: "#e51f272b"
            radius: 8
            border.color: password.activeFocus ? "#ff96a5" : "#536066"
            TextInput {
                id: password
                x: 14
                width: parent.width - 28
                anchors.verticalCenter: parent.verticalCenter
                echoMode: TextInput.Password
                activeFocusOnTab: true
                readOnly: root.pending
                Accessible.name: strings.password
                color: "white"
                font.pixelSize: 16
                clip: true
                onAccepted: root.login()
                Text { text: strings.password; visible: !password.text; color: "#bec7cb"; font: password.font }
            }
        }
        ActionButton {
            width: parent.width
            primary: true
            text: strings.login
            enabled: !root.pending
            opacity: enabled ? 1 : 0.6
            onClicked: root.login()
        }
        Text {
            width: parent.width
            height: 32
            wrapMode: Text.Wrap
            color: "#ff9baa"
            textFormat: Text.PlainText
            text: root.message || (keyboard.capsLock ? strings.capslockWarning : "")
        }
    }

    Row {
        x: root.inset
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Math.min(42, root.height * 0.05)
        spacing: 12
        ActionButton { visible: sddm.canReboot; text: strings.reboot; onClicked: sddm.reboot() }
        ActionButton { visible: sddm.canPowerOff; text: strings.shutdown; onClicked: sddm.powerOff() }
    }
    Component.onCompleted: {
        if (username.text) password.forceActiveFocus()
        else username.forceActiveFocus()
    }
}
