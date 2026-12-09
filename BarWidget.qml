import QtQuick
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root

  moduleName: "mbinder.heise-alerts"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  Commons.Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "\uDB81\uDC6B"
    tooltipText: strings.t("barTooltip")
    pressFeedbackButtons: Qt.LeftButton | Qt.RightButton
    onPressed: function(mouseButton) {
      if (!root.bar || !root.bar.shell) return
      if (mouseButton === Qt.LeftButton)
        root.bar.shell.summon(root.moduleName, "{}")
      else if (mouseButton === Qt.RightButton)
        root.bar.shell.summon(root.moduleName, JSON.stringify({ view: "recent" }))
    }
  }
}
