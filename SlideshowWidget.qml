import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Ui as Ui
import "TextSafety.js" as TextSafety

Ui.BarWidget {
    id: root
    moduleName: "seth.wallpaper-slideshow"
    readonly property var service: bar?.shell?.serviceFor(moduleName) || null
    property bool opened: false
    function open() { opened = true }
    function close() { opened = false }
    IpcHandler {
        target: "wallpaper-slideshow-controls"
        function open(): void { root.open() }
        function close(): void { root.close() }
        function status(): string {
            return JSON.stringify({opened: root.opened, serviceAvailable: root.service !== null})
        }
    }
    function pasteMinutes() {
        if (clipboardRead.running || !root.service) return
        clipboardRead.command = ["python3", root.service.helper, "clipboard-minutes"]
        clipboardRead.running = true
    }
    Process {
        id: clipboardRead
        stdout: StdioCollector {
            onStreamFinished: {
                if (/^[0-9]{1,4}\s*$/.test(text) && Number(text) >= 1 && Number(text) <= 1440) {
                    minutesInput.text = text.trim()
                    root.service?.setMinutes(Number(text))
                }
            }
        }
    }
    implicitWidth: button.implicitWidth
    implicitHeight: button.implicitHeight
    Ui.WidgetButton {
        id: button
        anchors.fill: parent
        bar: root.bar
        text: root.service?.paused ? "󰏤" : "󰸉"
        tooltipText: "OmaWallSwitcher" + (root.service?.folder ? "\n" + TextSafety.tooltip(root.service.folder) : "\nChoose a folder to start")
                     + (root.service?.error ? "\n" + TextSafety.tooltip(root.service.error) : "")
                     + "\nClick to open slideshow controls"
        onPressed: function(b) {
            if (!root.service) return
            if (b === Qt.RightButton) root.service.configure()
            else if (b === Qt.MiddleButton) root.service.toggle()
            else root.opened = !root.opened
        }
    }
    Ui.KeyboardPanel {
        id: popup
        focusTarget: minutesInput
        anchorItem: button
        bar: root.bar
        owner: root
        open: root.opened
        contentWidth: popup.fittedContentWidth(Style.space(300))
        contentHeight: popup.fittedContentHeight(column.implicitHeight)
        Column {
            id: column
            anchors.fill: parent
            spacing: Style.space(10)
            Text {
                text: "OmaWallSwitcher"
                textFormat: Text.PlainText
                color: root.bar.foreground
                font.family: Style.font.family
                font.pixelSize: Style.font.subtitle
            }
            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.service?.lockError || root.service?.error || root.service?.folder || "Choose an image folder to start."
                elide: Text.ElideMiddle
                color: root.bar.foreground
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
            }
            Text {
                visible: !!root.service?.folder && !root.service?.error
                textFormat: Text.PlainText
                text: (root.service?.paused ? "Paused" : "Playing") + " · Every "
                      + (root.service?.minutes || 5) + (root.service?.minutes === 1 ? " minute" : " minutes")
                color: root.bar.foreground
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
            }
            Text {
                width: parent.width
                visible: !!root.service?.folder && root.service?.count < 2
                textFormat: Text.PlainText
                text: "Add more images for different wallpapers."
                wrapMode: Text.WordWrap
                color: root.bar.foreground
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
            }
            Row {
                width: parent.width
                spacing: Style.space(8)
                Ui.Button {
                    width: (parent.width - parent.spacing * 2) / 3
                    text: "Choose…"
                    tooltipText: "Choose a wallpaper folder"
                    foreground: root.bar.foreground
                    bordered: true
                    onClicked: { root.opened = false; root.service?.configure() }
                }
                Ui.Button {
                    width: (parent.width - parent.spacing * 2) / 3
                    text: "Theme"
                    tooltipText: "Use the current theme’s wallpaper folder"
                    foreground: root.bar.foreground
                    bordered: true
                    onClicked: root.service?.useThemeFolder()
                }
                Ui.Button {
                    width: (parent.width - parent.spacing * 2) / 3
                    text: "Clear"
                    tooltipText: "Stop the slideshow and reveal the normal background"
                    foreground: root.bar.foreground
                    bordered: true
                    enabled: !!root.service?.folder
                    onClicked: root.service?.clearFolder()
                }
            }
            Text {
                text: "Minutes between wallpapers (1–1440)"
                textFormat: Text.PlainText
                color: root.bar.foreground
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
            }
            Ui.TextField {
                id: minutesInput
                Keys.priority: Keys.BeforeItem
                Keys.onPressed: function(event) {
                    if (event.matches(StandardKey.Paste)
                        || (event.key === Qt.Key_Insert && (event.modifiers & Qt.ShiftModifier))) {
                        event.accepted = true
                        root.pasteMinutes()
                    }
                }
                // Prevent native context-menu and primary-selection paste paths.
                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.RightButton | Qt.MiddleButton
                    onClicked: function(mouse) { mouse.accepted = true }
                }
                maximumLength: 4
                width: parent.width
                text: String(root.service?.minutes || 5)
                foreground: root.bar.foreground
                validator: IntValidator { bottom: 1; top: 1440 }
                inputMethodHints: Qt.ImhDigitsOnly
                onEditingFinished: {
                    if (acceptableInput) root.service?.setMinutes(Number(text))
                }
            }
            Text {
                text: "Wallpaper fitting"
                textFormat: Text.PlainText
                color: root.bar.foreground
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
            }
            Grid {
                width: parent.width
                columns: 2
                spacing: Style.space(8)
                Repeater {
                    model: [
                        { value: "normal", label: "Normal" },
                        { value: "vertical", label: "Fit vertical" },
                        { value: "horizontal", label: "Fit horizontal" },
                        { value: "stretch", label: "Stretch" }
                    ]
                    Ui.Button {
                        required property var modelData
                        width: (parent.width - parent.spacing) / 2
                        text: modelData.label
                        foreground: root.bar.foreground
                        bordered: true
                        selected: (root.service?.fit || "normal") === modelData.value
                        onClicked: root.service?.setFit(modelData.value)
                    }
                }
            }
            Row {
                Ui.Button {
                    text: "Lock screen wallpaper"
                    tooltipText: "Sync the current slideshow wallpaper to Omarchy’s lock screen"
                    foreground: root.bar.foreground
                    bordered: true
                    selected: root.service?.lockScreenSupport || false
                    onClicked: root.service?.setLockScreenSupport(!root.service.lockScreenSupport)
                }
            }
            Row {
                spacing: Style.space(8)
                Ui.Button {
                    text: root.service?.paused ? "Resume" : "Pause"
                    foreground: root.bar.foreground
                    enabled: !!root.service?.folder
                    onClicked: root.service?.toggle()
                }
                Ui.Button {
                    text: "Next"
                    foreground: root.bar.foreground
                    enabled: !!root.service?.folder
                    onClicked: root.service?.next()
                }
            }
        }
    }
}
