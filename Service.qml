import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons

Item {
  id: root

  readonly property int minimumInterval: 1
  readonly property int maximumInterval: 1440
  readonly property string defaultFeedUrl: "https://www.heise.de/security/Alerts/feed.xml"
  readonly property int maximumFeedUrlLength: 2048
  property string feedUrl: defaultFeedUrl
  property bool notifications: true
  property int intervalMinutes: 5
  property bool ready: false
  property bool saveFailed: false
  readonly property bool saving: pendingSettings !== null
  readonly property bool checking: worker.running

  property var pendingSettings: null
  property bool checkAfterExit: false
  readonly property string configHome: {
    const configured = Quickshell.env("XDG_CONFIG_HOME") || ""
    return configured.startsWith("/") ? configured : Quickshell.env("HOME") + "/.config"
  }
  readonly property string backend: decodeURIComponent(String(Qt.resolvedUrl("check_feed.py")).replace(/^file:\/\//, ""))

  function validInterval(minutes) {
    return Number.isInteger(minutes) && minutes >= minimumInterval && minutes <= maximumInterval
  }

  function validFeedUrl(url) {
    if (typeof url !== "string" || url.length > maximumFeedUrlLength || /[^\x21-\x7e]/.test(url)) return false
    if (/%(?![0-9a-f]{2})|%(?:0[0-9a-f]|1[0-9a-f]|25|5c|7f)/i.test(url)) return false
    const parts = /^https:\/\/(?:[A-Za-z0-9.-]+|\[[A-Fa-f0-9:.]+\])(?::([0-9]{1,5}))?(?:[/?][^#\\]*)?$/i.exec(url)
    return !!parts && (!parts[1] || (Number(parts[1]) >= 1 && Number(parts[1]) <= 65535))
  }

  function loadSettings(data) {
    if (ready) return
    if (data) {
      try {
        const settings = JSON.parse(data)
        if (settings && typeof settings.notifications === "boolean")
          notifications = settings.notifications
        if (settings && validInterval(settings.intervalMinutes))
          intervalMinutes = settings.intervalMinutes
        if (settings && validFeedUrl(settings.feedUrl))
          feedUrl = settings.feedUrl
      } catch (error) {
        console.warn("Heise Security Alerts: settings could not be read:", error)
      }
    }
    ready = true
    checkNow()
  }

  function saveSettings(notify, minutes, url) {
    if (!ready || saving || typeof notify !== "boolean" || !validInterval(minutes) || !validFeedUrl(url)) return false
    saveFailed = false
    pendingSettings = { notifications: notify, intervalMinutes: minutes, feedUrl: url }
    config.setText(JSON.stringify(pendingSettings, null, 2) + "\n")
    return true
  }

  function applySavedSettings() {
    if (!saving) return
    const stopNotifying = notifications && !pendingSettings.notifications
    const feedChanged = feedUrl !== pendingSettings.feedUrl
    const changed = feedChanged || notifications !== pendingSettings.notifications || intervalMinutes !== pendingSettings.intervalMinutes
    notifications = pendingSettings.notifications
    intervalMinutes = pendingSettings.intervalMinutes
    feedUrl = pendingSettings.feedUrl
    pendingSettings = null
    if (!changed) return
    pollTimer.restart()
    if (worker.running) {
      checkAfterExit = true
      if (stopNotifying || feedChanged) worker.running = false
    } else {
      checkNow()
    }
  }

  function checkNow() {
    if (!ready || worker.running) return
    worker.command = ["python3", backend, "--notifications", notifications ? "on" : "off",
      "--feed-url", feedUrl, "--action-label", strings.t("openArticle", "Open article")]
    worker.running = true
  }

  Commons.Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  FileView {
    id: config
    path: root.configHome + "/omarchy/mbinder.heise-alerts.json"
    preload: true
    atomicWrites: true
    printErrors: false
    onLoaded: root.loadSettings(text())
    onLoadFailed: root.loadSettings("")
    onSaved: root.applySavedSettings()
    onSaveFailed: function(error) {
      console.warn("Heise Security Alerts: settings could not be saved:", error)
      root.saveFailed = true
      root.pendingSettings = null
    }
  }

  Timer {
    id: pollTimer
    interval: root.intervalMinutes * 60000
    running: root.ready
    repeat: true
    onTriggered: root.checkNow()
  }

  Process {
    id: worker

    stderr: SplitParser {
      onRead: function(line) { console.warn("Heise Security Alerts:", line) }
    }

    onExited: {
      if (root.checkAfterExit) {
        root.checkAfterExit = false
        Qt.callLater(root.checkNow)
      }
    }
  }
}
