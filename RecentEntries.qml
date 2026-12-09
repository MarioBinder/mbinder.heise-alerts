import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

ColumnLayout {
  id: root

  property var service: null
  property bool active: false
  property string status: "recentLoading"
  property var entries: []

  signal articleOpened()

  function refresh() {
    if (!active || request.running) return
    entries = []
    status = "recentLoading"
    if (!service || !service.ready || service.checking) return
    request.command = ["python3", service.backend, "--recent", "--feed-url", service.feedUrl]
    request.running = true
  }

  function validArticleUrl(url) {
    return typeof url === "string" && url.length <= service.maximumFeedUrlLength
      && !/[\x00-\x20\x7f\\<>"']/.test(url) && service.validFeedUrl(url.split("#", 1)[0])
  }

  function finish(exitCode, output) {
    if (!active) return
    try {
      if (exitCode !== 0 || output.length > 20000) throw new Error("request failed")
      const articles = JSON.parse(output)
      if (!Array.isArray(articles)) throw new Error("invalid output")
      entries = articles.slice(0, 5).filter(entry => entry && typeof entry.title === "string"
        && entry.title.trim() !== "" && validArticleUrl(entry.url))
      status = entries.length === 0 ? "recentEmpty" : ""
    } catch (error) {
      entries = []
      status = "recentFailed"
    }
  }

  onActiveChanged: {
    if (!active && request.running) request.running = false
  }

  spacing: Style.spacing.lg
  LayoutMirroring.enabled: Commons.I18n.rightToLeft
  LayoutMirroring.childrenInherit: true

  Commons.Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  Connections {
    target: root.service
    function onCheckingChanged() {
      if (!root.service.checking && root.status === "recentLoading") root.refresh()
    }
  }

  Process {
    id: request
    stdout: StdioCollector { id: output; waitForEnd: true }
    onExited: function(exitCode) { root.finish(exitCode, output.text) }
  }

  Text {
    Layout.fillWidth: true
    text: strings.t("recentTitle")
    textFormat: Text.PlainText
    color: Commons.Color.foreground
    font.family: Style.font.family
    font.pixelSize: Style.font.title
    font.bold: true
    wrapMode: Text.WordWrap
  }

  Text {
    Layout.fillWidth: true
    visible: root.status !== ""
    text: root.status ? strings.t(root.status) : ""
    textFormat: Text.PlainText
    color: Commons.Color.foreground
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    wrapMode: Text.WordWrap
  }

  Repeater {
    model: root.entries

    QQC.AbstractButton {
      id: row
      required property var modelData

      Layout.fillWidth: true
      padding: Style.space(10)
      hoverEnabled: true
      text: modelData.title.slice(0, 240)

      background: CursorSurface {
        hasCursor: row.hovered || row.visualFocus
        bordered: true
      }

      contentItem: Text {
        text: row.text
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        maximumLineCount: 3
        elide: Text.ElideRight
        color: Commons.Color.foreground
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        verticalAlignment: Text.AlignVCenter
      }

      Keys.onReturnPressed: click()
      onClicked: {
        if (!root.validArticleUrl(modelData.url)) return
        Quickshell.execDetached(["xdg-open", modelData.url])
        root.articleOpened()
      }
    }
  }
}
