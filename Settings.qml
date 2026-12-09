import QtQuick
import QtQuick.Layouts
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Item {
  id: root

  property var shell: null
  property var service: null
  property bool opened: false
  property bool recentView: false
  property bool draftNotifications: true
  property int draftInterval: 5
  property string draftFeedUrl: ""
  property bool waitingForSave: false
  property string errorKey: ""

  function open(payloadJson) {
    if (waitingForSave) return
    let showRecent = false
    if (payloadJson) {
      try {
        const payload = JSON.parse(payloadJson)
        showRecent = payload && payload.view === "recent"
      } catch (_) {}
    }
    if (showRecent) {
      recentView = true
      opened = true
      window.visible = true
      recent.refresh()
      Qt.callLater(() => focusScope.forceActiveFocus())
      return
    }
    if (!opened || recentView) {
      errorKey = ""
      if (service && service.ready) resetDraft()
    }
    recentView = false
    opened = true
    window.visible = true
    Qt.callLater(() => notificationToggle.forceActiveFocus())
  }

  function close() {
    opened = false
    window.visible = false
  }

  function dismiss() {
    if (opened && shell && shell.hide("mbinder.heise-alerts")) return
    close()
  }

  function resetDraft() {
    draftNotifications = service.notifications
    draftInterval = service.intervalMinutes
    draftFeedUrl = service.feedUrl
  }

  function save() {
    const field = intervalField.field
    const minutes = field.valueFromText(field.contentItem.text, field.locale)
    const url = draftFeedUrl.trim()
    if (!service.validFeedUrl(url)) {
      errorKey = "invalidFeedUrl"
      feedField.forceActiveFocus()
      return
    }
    if (!service.validInterval(minutes)) {
      errorKey = "invalidInterval"
      return
    }
    errorKey = ""
    if (draftNotifications === service.notifications && minutes === service.intervalMinutes && url === service.feedUrl) {
      dismiss()
      return
    }
    waitingForSave = true
    if (!service.saveSettings(draftNotifications, minutes, url)) {
      waitingForSave = false
      errorKey = "saveFailed"
    }
  }

  Commons.Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  Connections {
    target: root.service
    function onReadyChanged() {
      if (root.service.ready) root.resetDraft()
    }
    function onSavingChanged() {
      if (!root.waitingForSave || root.service.saving) return
      root.waitingForSave = false
      if (root.service.saveFailed) root.errorKey = "saveFailed"
      else root.dismiss()
    }
  }

  FloatingWindow {
    id: window
    title: "Heise Security Alerts"
    color: Commons.Color.background
    implicitWidth: Style.space(500)
    implicitHeight: (root.recentView ? recent.implicitHeight : content.implicitHeight) + 2 * Style.space(24)
    minimumSize: Qt.size(implicitWidth, implicitHeight)
    maximumSize: minimumSize
    visible: false

    onVisibleChanged: {
      if (!visible && root.opened) root.dismiss()
    }

    FocusScope {
      id: focusScope
      anchors.fill: parent
      focus: true
      Keys.onEscapePressed: root.dismiss()

      RecentEntries {
        id: recent
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: Style.space(24)
        service: root.service
        visible: root.recentView
        active: root.opened && root.recentView
        onArticleOpened: root.dismiss()
      }

      ColumnLayout {
        id: content
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: Style.space(24)
        spacing: Style.spacing.lg
        visible: !root.recentView
        enabled: !!root.service && root.service.ready && !root.waitingForSave
        LayoutMirroring.enabled: Commons.I18n.rightToLeft
        LayoutMirroring.childrenInherit: true

        Text {
          Layout.fillWidth: true
          text: window.title
          textFormat: Text.PlainText
          color: Commons.Color.foreground
          font.family: Style.font.family
          font.pixelSize: Style.font.title
          font.bold: true
          wrapMode: Text.WordWrap
        }

        ColumnLayout {
          Layout.fillWidth: true
          spacing: Style.spacing.md

          Text {
            text: strings.t("feedUrl")
            textFormat: Text.PlainText
            color: Qt.darker(Commons.Color.foreground, 1.4)
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
          }

          TextField {
            id: feedField
            Layout.fillWidth: true
            text: root.draftFeedUrl
            maximumLength: root.service ? root.service.maximumFeedUrlLength : 2048
            inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
            Accessible.name: strings.t("feedUrl")
            onTextEdited: root.draftFeedUrl = text
          }
        }

        Toggle {
          id: notificationToggle
          Layout.fillWidth: true
          label: strings.t("notifications")
          checked: root.draftNotifications
          onClicked: root.draftNotifications = !root.draftNotifications
        }

        NumberField {
          id: intervalField
          label: strings.t("interval")
          from: root.service ? root.service.minimumInterval : 1
          to: root.service ? root.service.maximumInterval : 1440
          value: root.draftInterval
          onModified: function(value) { root.draftInterval = value }
        }

        Text {
          Layout.fillWidth: true
          visible: root.errorKey !== ""
          text: root.errorKey !== "" ? strings.t(root.errorKey) : ""
          textFormat: Text.PlainText
          color: Commons.Color.urgent
          font.family: Style.font.family
          font.pixelSize: Style.font.body
          wrapMode: Text.WordWrap
        }

        RowLayout {
          Layout.alignment: Qt.AlignRight
          spacing: Style.spacing.md

          Button {
            text: strings.t("cancel")
            bordered: true
            focusable: true
            onClicked: root.dismiss()
          }

          Button {
            text: strings.t("save")
            bordered: true
            focusable: true
            onClicked: root.save()
          }
        }
      }
    }
  }
}
