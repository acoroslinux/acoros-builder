// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick 2.12
import calamares.slideshow 1.0

Presentation {
    id: presentation
    objectName: "acorosSlideshow"
    mouseNavigation: false
    arrowNavigation: true
    loopSlides: true
    allowDelay: false

    function onActivate() {
        currentSlide = 0
        activatedInCalamares = true
    }
    function onLeave() {
        activatedInCalamares = false
        advanceTimer.stop()
    }
    Timer {
        id: advanceTimer
        objectName: "slideTimer"
        interval: 9000
        running: presentation.activatedInCalamares && presentation.visible
        repeat: true
        onTriggered: presentation.goToNextSlide()
    }

    FeatureSlide {
        category: qsTr("WELCOME TO AÇOROS")
        heading: qsTr("A fresh start,\nrooted in the Atlantic.")
        description: qsTr("AçorOS brings the stability of Debian and Devuan together with an island-inspired desktop made for everyday work.")
        detail: qsTr("OPEN SOURCE  /  BUILT FOR THE AZORES  /  YOUR SYSTEM")
        artwork: "slide_future.jpg"
    }
    FeatureSlide {
        category: qsTr("YOUR WORKSPACE")
        heading: qsTr("A desktop that\nworks your way.")
        description: qsTr("Arrange your workspace, choose the applications you like and make the desktop your own.")
        detail: qsTr("WORK  /  CREATE  /  EXPLORE")
        artwork: "slide_speed.jpg"
        accent: "#f08b96"
    }
    FeatureSlide {
        category: qsTr("APPLICATIONS AND TOOLS")
        heading: qsTr("Everything you need\nto get started.")
        description: qsTr("Discover the applications included with AçorOS and explore the software available from Debian or Devuan repositories.")
        detail: qsTr("APPLICATIONS  /  MEDIA  /  DEVELOPMENT")
        artwork: "slide_future.jpg"
        accent: "#f5b0b8"
    }
    FeatureSlide {
        category: qsTr("SECURITY AND CARE")
        heading: qsTr("Keep your system\nready for the days ahead.")
        description: qsTr("Install updates regularly, use strong passwords and keep a backup of important files. Store any disk-encryption passphrase safely.")
        detail: qsTr("UPDATES  /  PASSWORDS  /  BACKUPS")
        artwork: "slide_security.jpg"
    }
    FeatureSlide {
        category: qsTr("INSTALLATION COMPLETE")
        heading: qsTr("Welcome to\nyour new AçorOS system.")
        description: qsTr("When installation finishes, restart the computer and remove the installation medium when prompted. Then sign in and make yourself at home.")
        detail: qsTr("THANK YOU FOR CHOOSING AÇOROS")
        artwork: "slide_speed.jpg"
        accent: "#f08b96"
    }

    Rectangle {
        z: 10
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 52
        color: "#ed0c1525"
        Text {
            anchors.left: parent.left
            anchors.leftMargin: 26
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Discover AçorOS")
            color: "#97adc9"
            font.pixelSize: 11
        }
        Row {
            anchors.right: parent.right
            anchors.rightMargin: 26
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            Repeater {
                model: presentation.slides.length
                Rectangle {
                    width: 20
                    height: 20
                    radius: 10
                    color: "transparent"
                    Accessible.role: Accessible.Button
                    Accessible.name: qsTr("Show slide %1").arg(index + 1)
                    Accessible.onPressAction: presentation.currentSlide = index
                    Rectangle {
                        anchors.centerIn: parent
                        width: 7
                        height: 7
                        radius: 4
                        color: presentation.currentSlide === index ? "#da4453" : "#75555a"
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            presentation.currentSlide = index
                            if (presentation.activatedInCalamares)
                                advanceTimer.restart()
                        }
                    }
                }
            }
        }
    }
}
