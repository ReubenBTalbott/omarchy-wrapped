import QtQuick
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons

BarWidget {
  id: root
  moduleName: "reuben.wrapped"

  property var wrappedService: null
  property int _serviceResolveTries: 0
  readonly property string homeDir: Quickshell.env("HOME") || ""
  readonly property string stateDir: homeDir + "/.local/state/omarchy/wrapped"

  function resolveService() {
    if (!root.bar || !root.bar.shell || typeof root.bar.shell.serviceFor !== "function") {
      wrappedService = null
      return
    }
    const svc = root.bar.shell.serviceFor("reuben.wrapped")
    if (svc) {
      wrappedService = svc
      serviceRetryTimer.stop()
    } else if (_serviceResolveTries < 12) {
      serviceRetryTimer.restart()
    }
  }

  onBarChanged: {
    _serviceResolveTries = 0
    resolveService()
  }

  onUnderFullscreenChanged: {
    if (root.underFullscreen) root.close()
  }

  Timer {
    id: serviceRetryTimer
    interval: 250
    repeat: false
    onTriggered: {
      root._serviceResolveTries += 1
      root.resolveService()
    }
  }

  property bool popupOpen: false
  property bool codeInputOpen: false
  function close() {
    popupOpen = false
    codeInputOpen = false
  }

  // Optional overrides for offscreen visual testing (`omarchy agent look plugin --set ...`).
  property string previewMode: ""
  property string previewRunner: ""
  property int previewKeyed: -1
  property bool previewSyncing: false
  property bool previewReviewLaunching: false
  property string previewError: ""
  property int previewResponses: -1
  property int previewSessions: -1
  property real previewCostUsd: -1
  property int previewLimitReadings: -1
  property string previewTopModel: ""
  property string previewMachinesLabel: ""
  property string previewLastSyncAt: ""

  // Fallback state file readers when rendered standalone without Service.qml (e.g., look plugin).
  property var _fallbackCfg: ({})
  property var _fallbackSt: ({})

  Commons.Translations {
    id: tr
    directory: Qt.resolvedUrl("i18n")
  }

  Commons.WatchedFile {
    id: fallbackConfigFile
    path: root.wrappedService ? "" : (root.stateDir + "/config.json")
    onTextChanged: root.parseFallbackConfig(text)
  }

  Commons.WatchedFile {
    id: fallbackStatusFile
    path: root.wrappedService ? "" : (root.stateDir + "/status.json")
    onTextChanged: root.parseFallbackStatus(text)
  }

  function parseFallbackConfig(raw) {
    if (!raw || raw.trim() === "") return
    try {
      const parsed = JSON.parse(raw)
      if (parsed && typeof parsed === "object") _fallbackCfg = parsed
    } catch (e) {}
  }

  function parseFallbackStatus(raw) {
    if (!raw || raw.trim() === "") return
    try {
      const parsed = JSON.parse(raw)
      if (parsed && typeof parsed === "object") _fallbackSt = parsed
    } catch (e) {}
  }

  readonly property color popupText: Commons.Color.popups.text
  readonly property color popupMuted: Qt.alpha(Commons.Color.popups.text, 0.65)
  readonly property string uiFont: root.bar && root.bar.fontFamily ? root.bar.fontFamily : Style.font.family

  readonly property string currentMode: previewMode !== ""
    ? previewMode
    : (wrappedService ? wrappedService.mode : String(_fallbackCfg.mode || "auto"))
  readonly property string currentRunner: previewRunner !== ""
    ? previewRunner
    : (wrappedService ? wrappedService.reviewRunner : String(_fallbackCfg.reviewRunner || "t3"))
  readonly property string currentCode: wrappedService
    ? wrappedService.code
    : String(_fallbackCfg.code || "")
  readonly property bool isKeyed: previewKeyed >= 0
    ? previewKeyed > 0
    : (wrappedService ? wrappedService.keyed : Boolean(_fallbackSt.keyed))

  readonly property bool isSyncing: previewSyncing || (wrappedService ? wrappedService.syncing : Boolean(_fallbackSt.syncing))
  readonly property bool isReviewLaunching: previewReviewLaunching || (wrappedService ? wrappedService.reviewLaunching : Boolean(_fallbackSt.reviewLaunching))
  readonly property bool isUpdatingScripts: wrappedService ? wrappedService.updatingScripts : Boolean(_fallbackSt.updatingScripts)
  readonly property bool isConfiguring: wrappedService ? wrappedService.configuring : false
  readonly property string currentError: previewError !== ""
    ? previewError
    : (wrappedService ? wrappedService.lastError : String(_fallbackSt.lastError || ""))
  readonly property bool hasError: currentError !== "" || (wrappedService ? !wrappedService.lastSyncOk : (_fallbackSt.lastSyncOk === false))

  readonly property int responsesCount: previewResponses >= 0
    ? previewResponses
    : (wrappedService ? wrappedService.responses : Number(_fallbackSt.responses || 0))
  readonly property int sessionsCount: previewSessions >= 0
    ? previewSessions
    : (wrappedService ? wrappedService.sessions : Number(_fallbackSt.sessions || 0))
  readonly property real costUsdValue: previewCostUsd >= 0
    ? previewCostUsd
    : (wrappedService ? wrappedService.costUsd : Number(_fallbackSt.costUsd || 0))
  readonly property int limitReadingsCount: previewLimitReadings >= 0
    ? previewLimitReadings
    : (wrappedService ? wrappedService.limitReadingsCount : Number(_fallbackSt.limitReadingsCount || 0))
  readonly property string topModelLabel: previewTopModel !== ""
    ? previewTopModel
    : (wrappedService ? wrappedService.topModel : String(_fallbackSt.topModel || ""))
  readonly property int machinesCount: wrappedService
    ? wrappedService.machinesCount
    : Number(_fallbackSt.machinesCount || 1)
  readonly property string machinesLabel: previewMachinesLabel !== ""
    ? previewMachinesLabel
    : (wrappedService ? wrappedService.machinesLabel : String(_fallbackSt.machinesLabel || ""))
  readonly property string lastSyncAt: previewLastSyncAt !== ""
    ? previewLastSyncAt
    : (wrappedService ? wrappedService.lastSyncAt : String(_fallbackSt.lastSyncAt || ""))

  function sanitizeMarkup(text) {
    return String(text || "")
      .replace(/[<>&]/g, " ")
      .replace(/[\x00-\x1f\x7f]+/g, " ")
      .replace(/\s+/g, " ")
      .trim()
  }

  function formatCost(amount) {
    var n = Number(amount || 0)
    if (!isFinite(n) || n < 0) n = 0
    return tr.t("stats.costUsd").arg(Commons.I18n.formatNumber(n, 2))
  }

  function formatRelativeSync(iso) {
    if (!iso) return tr.t("status.neverSynced")
    var ts = Date.parse(iso)
    if (isNaN(ts)) return sanitizeMarkup(iso)
    var diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000))
    if (diffSec < 60) return tr.t("time.justNow")
    var mins = Math.floor(diffSec / 60)
    if (mins < 60) return tr.tn("time.minutesAgo", mins).arg(Commons.I18n.formatNumber(mins))
    var hrs = Math.floor(mins / 60)
    if (hrs < 24) return tr.tn("time.hoursAgo", hrs).arg(Commons.I18n.formatNumber(hrs))
    var days = Math.floor(hrs / 24)
    if (days < 14) return tr.tn("time.daysAgo", days).arg(Commons.I18n.formatNumber(days))
    return Qt.locale(Commons.I18n.formatLocale).toString(new Date(ts), Locale.ShortFormat)
  }

  function buildTooltip() {
    if (isSyncing) return sanitizeMarkup(tr.t("tooltip.syncing"))
    if (hasError && currentError !== "") {
      return sanitizeMarkup(tr.t("tooltip.error").arg(sanitizeMarkup(currentError)))
    }
    var modeText = currentMode === "auto" ? tr.t("mode.auto") : tr.t("mode.manual")
    var respText = Commons.I18n.formatNumber(responsesCount)
    return sanitizeMarkup(tr.t("tooltip.summary").arg(modeText).arg(respText))
  }

  function badgeText() {
    if (isSyncing) return tr.t("status.syncing")
    if (isReviewLaunching) return tr.t("status.launchingReview")
    if (isUpdatingScripts) return tr.t("status.updatingScripts")
    if (hasError) return tr.t("status.error")
    return currentMode === "auto" ? tr.t("mode.auto") : tr.t("mode.manual")
  }

  implicitWidth: root.vertical ? root.barSize : button.implicitWidth
  implicitHeight: root.vertical ? button.implicitHeight : root.barSize

  WidgetButton {
    id: button
    bar: root.bar
    width: root.vertical ? root.barSize : implicitWidth
    height: root.vertical ? implicitHeight : root.barSize
    x: root.vertical ? 0
      : (root.fixedEdge === "start" ? 0
        : (root.fixedEdge === "end" ? Math.max(0, root.width - width) : Math.max(0, (root.width - width) / 2)))
    y: !root.vertical ? 0
      : (root.fixedEdge === "start" ? 0
        : (root.fixedEdge === "end" ? Math.max(0, root.height - height) : Math.max(0, (root.height - height) / 2)))
    foreground: root.bar ? root.bar.barForeground : Commons.Color.foreground
    text: root.isSyncing ? "󰓦" : "󰊡"
    fontSize: Style.font.icon
    centerFigures: false
    active: root.hasError
    concealed: root.underFullscreen
    tooltipText: root.buildTooltip()

    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) {
        if (root.wrappedService) root.wrappedService.syncNow(false)
      } else {
        root.popupOpen = !root.popupOpen
      }
    }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(324))
    contentHeight: popup.fittedContentHeight(column.implicitHeight)

    Column {
      id: column
      width: parent.width
      spacing: Style.space(10)

      // Header row: title + code/key status + live status badge.
      Item {
        width: parent.width
        height: Math.max(headerLeft.implicitHeight, statusPill.implicitHeight)

        Row {
          id: headerLeft
          anchors.left: parent.left
          anchors.verticalCenter: parent.verticalCenter
          spacing: Style.space(8)

          PlainText {
            anchors.verticalCenter: parent.verticalCenter
            text: "󰊡"
            color: root.hasError ? Commons.Color.urgent : Commons.Color.accent
            font.family: root.uiFont
            font.pixelSize: Style.font.iconLarge
          }

          Column {
            spacing: Style.space(1)

            PlainText {
              text: tr.t("title")
              color: root.popupText
              font.family: root.uiFont
              font.pixelSize: Style.font.subtitle
              font.bold: true
            }

            PlainText {
              text: root.currentCode === ""
                ? tr.t("code.unconfigured")
                : (root.isKeyed ? tr.t("code.keyed") : tr.t("code.legacy")).arg(root.sanitizeMarkup(root.currentCode))
              color: root.popupMuted
              font.family: root.uiFont
              font.pixelSize: Style.font.caption
            }
          }
        }

        BorderSurface {
          id: statusPill
          anchors.right: parent.right
          anchors.verticalCenter: parent.verticalCenter
          radius: Style.cornerRadius > 0 ? Style.space(10) : 0
          color: root.hasError
            ? Style.selectedFillFor(Commons.Color.urgent, Commons.Color.urgent)
            : Style.normalFillFor(root.popupText, Commons.Color.accent)
          borderSpec: Border.controlSpec(
            root.hasError ? "focus" : "normal",
            root.hasError ? Commons.Color.urgent : root.popupText,
            root.hasError ? Commons.Color.urgent : Commons.Color.accent
          )
          implicitWidth: pillLabel.implicitWidth + Style.space(14)
          implicitHeight: pillLabel.implicitHeight + Style.space(6)

          PlainText {
            id: pillLabel
            anchors.centerIn: parent
            text: root.badgeText()
            color: root.hasError ? Commons.Color.urgent : root.popupText
            font.family: root.uiFont
            font.pixelSize: Style.font.caption
            font.bold: true
          }
        }
      }

      // Mode switch: Automatic vs Manual
      Column {
        width: parent.width
        spacing: Style.space(5)

        Item {
          width: parent.width
          height: Math.max(modeLbl.implicitHeight, modeGroup.implicitHeight)

          PlainText {
            id: modeLbl
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            text: tr.t("mode.label")
            color: root.popupMuted
            font.family: root.uiFont
            font.pixelSize: Style.font.bodySmall
          }

          ButtonGroup {
            id: modeGroup
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            value: root.currentMode
            foreground: root.popupText
            background: root.bar ? root.bar.background : Commons.Color.background
            accent: Commons.Color.accent
            fontFamily: root.uiFont
            fontSize: Style.font.caption
            options: [
              { value: "auto", label: tr.t("mode.auto") },
              { value: "manual", label: tr.t("mode.manual") }
            ]
            onChanged: function(nextVal) {
              if (root.wrappedService) root.wrappedService.setMode(nextVal)
            }
          }
        }

        PlainText {
          width: parent.width
          wrapMode: Text.WordWrap
          text: root.currentMode === "auto" ? tr.t("mode.autoHint") : tr.t("mode.manualHint")
          color: root.popupMuted
          font.family: root.uiFont
          font.pixelSize: Style.font.caption
        }
      }

      // Summary metrics card
      BorderSurface {
        width: parent.width
        implicitHeight: statsCol.implicitHeight + Style.space(16)
        radius: Style.cornerRadius
        color: Style.normalFillFor(root.popupText, Commons.Color.accent)
        borderSpec: Border.controlSpec("normal", root.popupText, Commons.Color.accent)

        Column {
          id: statsCol
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.top: parent.top
          anchors.margins: Style.space(8)
          spacing: Style.space(8)

          Row {
            width: parent.width

            Column {
              width: parent.width / 3
              spacing: Style.space(2)

              PlainText {
                text: Commons.I18n.formatNumber(root.responsesCount)
                color: root.popupText
                font.family: root.uiFont
                font.pixelSize: Style.font.subtitle
                font.bold: true
              }

              PlainText {
                text: tr.t("stats.responses")
                color: root.popupMuted
                font.family: root.uiFont
                font.pixelSize: Style.font.caption
              }
            }

            Column {
              width: parent.width / 3
              spacing: Style.space(2)

              PlainText {
                text: Commons.I18n.formatNumber(root.sessionsCount)
                color: root.popupText
                font.family: root.uiFont
                font.pixelSize: Style.font.subtitle
                font.bold: true
              }

              PlainText {
                text: tr.t("stats.sessions")
                color: root.popupMuted
                font.family: root.uiFont
                font.pixelSize: Style.font.caption
              }
            }

            Column {
              width: parent.width / 3
              spacing: Style.space(2)

              PlainText {
                text: root.formatCost(root.costUsdValue)
                color: root.popupText
                font.family: root.uiFont
                font.pixelSize: Style.font.subtitle
                font.bold: true
              }

              PlainText {
                text: tr.t("stats.listCost")
                color: root.popupMuted
                font.family: root.uiFont
                font.pixelSize: Style.font.caption
              }
            }
          }

          PanelSeparator {
            width: parent.width
            foreground: root.popupText
          }

          // Compact detail rows
          Column {
            width: parent.width
            spacing: Style.space(4)

            Item {
              width: parent.width
              height: lastSyncLbl.implicitHeight

              PlainText {
                id: lastSyncLbl
                anchors.left: parent.left
                text: tr.t("stats.lastSync")
                color: root.popupMuted
                font.family: root.uiFont
                font.pixelSize: Style.font.bodySmall
              }

              PlainText {
                anchors.right: parent.right
                text: root.formatRelativeSync(root.lastSyncAt)
                color: root.popupText
                font.family: root.uiFont
                font.pixelSize: Style.font.bodySmall
              }
            }

            Item {
              width: parent.width
              height: machinesLbl.implicitHeight

              PlainText {
                id: machinesLbl
                anchors.left: parent.left
                text: tr.t("stats.machines")
                color: root.popupMuted
                font.family: root.uiFont
                font.pixelSize: Style.font.bodySmall
              }

              PlainText {
                anchors.right: parent.right
                text: root.machinesLabel !== ""
                  ? root.sanitizeMarkup(root.machinesLabel)
                  : tr.tn("stats.machineCount", root.machinesCount).arg(Commons.I18n.formatNumber(root.machinesCount))
                color: root.popupText
                font.family: root.uiFont
                font.pixelSize: Style.font.bodySmall
              }
            }

            Item {
              width: parent.width
              height: limitsLbl.implicitHeight

              PlainText {
                id: limitsLbl
                anchors.left: parent.left
                text: tr.t("stats.limits")
                color: root.popupMuted
                font.family: root.uiFont
                font.pixelSize: Style.font.bodySmall
              }

              PlainText {
                anchors.right: parent.right
                text: tr.tn("stats.readingsLive", root.limitReadingsCount).arg(Commons.I18n.formatNumber(root.limitReadingsCount))
                color: root.popupText
                font.family: root.uiFont
                font.pixelSize: Style.font.bodySmall
              }
            }

            Item {
              width: parent.width
              height: topModelLbl.implicitHeight
              visible: root.topModelLabel !== ""

              PlainText {
                id: topModelLbl
                anchors.left: parent.left
                text: tr.t("stats.topModel")
                color: root.popupMuted
                font.family: root.uiFont
                font.pixelSize: Style.font.bodySmall
              }

              PlainText {
                anchors.right: parent.right
                width: parent.width * 0.62
                horizontalAlignment: Text.AlignRight
                elide: Text.ElideRight
                text: root.sanitizeMarkup(root.topModelLabel)
                color: root.popupText
                font.family: root.uiFont
                font.pixelSize: Style.font.bodySmall
              }
            }
          }
        }
      }

      // Error banner (only visible on error)
      BorderSurface {
        visible: root.hasError && root.currentError !== ""
        width: parent.width
        implicitHeight: errorText.implicitHeight + Style.space(12)
        radius: Style.cornerRadius
        color: Style.selectedFillFor(Commons.Color.urgent, Commons.Color.urgent)
        borderSpec: Border.controlSpec("focus", Commons.Color.urgent, Commons.Color.urgent)

        PlainText {
          id: errorText
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.top: parent.top
          anchors.margins: Style.space(6)
          wrapMode: Text.WordWrap
          text: root.sanitizeMarkup(root.currentError)
          color: Commons.Color.urgent
          font.family: root.uiFont
          font.pixelSize: Style.font.caption
        }
      }

      PanelSeparator {
        width: parent.width
        foreground: root.popupText
      }

      // Action 1: On-demand numbers sync (native per-machine slot + merge when keyed)
      Button {
        width: parent.width
        bordered: true
        iconText: "󰑐"
        iconSpinning: root.isSyncing
        text: root.isSyncing ? tr.t("actions.syncing") : tr.t("actions.syncNow")
        foreground: root.popupText
        accent: Commons.Color.accent
        fontFamily: root.uiFont
        enabled: !root.isSyncing && root.currentCode !== ""
        opacity: enabled ? 1.0 : 0.65
        onClicked: {
          if (root.wrappedService) root.wrappedService.syncNow(false)
        }
      }

      // Action 2: Trigger Full 7-day LLM privacy review (prefers T3 Code, falls back to Omarchy)
      Button {
        width: parent.width
        bordered: true
        active: !root.isReviewLaunching
        iconText: "󰙴"
        text: root.isReviewLaunching ? tr.t("actions.launchingReview") : tr.t("actions.fullReview")
        foreground: root.popupText
        accent: Commons.Color.accent
        fontFamily: root.uiFont
        enabled: !root.isReviewLaunching && root.currentCode !== ""
        opacity: enabled ? 1.0 : 0.65
        onClicked: {
          if (root.wrappedService) {
            root.wrappedService.triggerFullReview(root.currentRunner)
            root.popupOpen = false
          }
        }
      }

      // Review runner selector (T3 Code vs Omarchy default agent)
      Item {
        width: parent.width
        height: Math.max(runnerLbl.implicitHeight, runnerGroup.implicitHeight)

        PlainText {
          id: runnerLbl
          anchors.left: parent.left
          anchors.verticalCenter: parent.verticalCenter
          text: tr.t("actions.reviewVia")
          color: root.popupMuted
          font.family: root.uiFont
          font.pixelSize: Style.font.caption
        }

        ButtonGroup {
          id: runnerGroup
          anchors.right: parent.right
          anchors.verticalCenter: parent.verticalCenter
          value: root.currentRunner
          foreground: root.popupText
          background: root.bar ? root.bar.background : Commons.Color.background
          accent: Commons.Color.accent
          fontFamily: root.uiFont
          fontSize: Style.font.caption
          options: [
            { value: "t3", label: tr.t("actions.runnerT3") },
            { value: "omarchy", label: tr.t("actions.runnerOmarchy") }
          ]
          onChanged: function(nextVal) {
            if (root.wrappedService) root.wrappedService.setReviewRunner(nextVal)
          }
        }
      }

      PanelSeparator {
        width: parent.width
        foreground: root.popupText
      }

      // Native WBA/WBK multi-machine code & key configuration
      Column {
        width: parent.width
        spacing: Style.space(6)

        // When keyed: Copy Link Prompt + Change Code/Key
        Row {
          visible: root.isKeyed && !root.codeInputOpen
          width: parent.width
          spacing: Style.space(6)

          Button {
            width: (parent.width - Style.space(6)) * 0.58
            bordered: true
            text: tr.t("link.copyPrompt")
            foreground: root.popupText
            accent: Commons.Color.accent
            fontFamily: root.uiFont
            fontSize: Style.font.bodySmall
            onClicked: {
              if (root.wrappedService) root.wrappedService.copyLinkPrompt()
            }
          }

          Button {
            width: (parent.width - Style.space(6)) * 0.42
            bordered: true
            text: tr.t("link.changeCode")
            foreground: root.popupText
            accent: Commons.Color.accent
            fontFamily: root.uiFont
            fontSize: Style.font.bodySmall
            onClicked: {
              root.codeInputOpen = true
              codeField.text = ""
              codeField.forceActiveFocus()
            }
          }
        }

        // When legacy (no WBK key yet): single button to paste a keyed code
        Button {
          visible: !root.isKeyed && !root.codeInputOpen
          width: parent.width
          bordered: true
          text: tr.t("link.setCodeKey")
          foreground: root.popupText
          accent: Commons.Color.accent
          fontFamily: root.uiFont
          fontSize: Style.font.bodySmall
          onClicked: {
            root.codeInputOpen = true
            codeField.text = ""
            codeField.forceActiveFocus()
          }
        }

        // Inline input: accepts WBA-…, WBA-… WBK-…, or full site prompt
        Column {
          visible: root.codeInputOpen
          width: parent.width
          spacing: Style.space(6)

          TextField {
            id: codeField
            width: parent.width
            placeholderText: tr.t("link.placeholder")
            foreground: root.popupText
            accent: Commons.Color.accent
            font.family: root.uiFont
            font.pixelSize: Style.font.caption
            onAccepted: {
              if (root.wrappedService && text.trim() !== "") {
                root.wrappedService.configure(text.trim())
                root.codeInputOpen = false
              }
            }
          }

          Row {
            width: parent.width
            spacing: Style.space(6)

            Button {
              width: (parent.width - Style.space(6)) / 2
              bordered: true
              active: true
              text: tr.t("link.save")
              foreground: root.popupText
              accent: Commons.Color.accent
              fontFamily: root.uiFont
              fontSize: Style.font.bodySmall
              enabled: !root.isConfiguring && codeField.text.trim() !== ""
              opacity: enabled ? 1.0 : 0.55
              onClicked: {
                if (root.wrappedService) {
                  root.wrappedService.configure(codeField.text.trim())
                  root.codeInputOpen = false
                }
              }
            }

            Button {
              width: (parent.width - Style.space(6)) / 2
              bordered: true
              text: tr.t("link.cancel")
              foreground: root.popupText
              accent: Commons.Color.accent
              fontFamily: root.uiFont
              fontSize: Style.font.bodySmall
              onClicked: root.codeInputOpen = false
            }
          }
        }
      }

      PanelSeparator {
        width: parent.width
        foreground: root.popupText
      }

      // Footer utilities: Open Wrapped + Update Scripts
      Row {
        width: parent.width
        spacing: Style.space(6)

        Button {
          width: (parent.width - Style.space(6)) / 2
          bordered: true
          iconText: "󰏌"
          text: tr.t("actions.openWrapped")
          foreground: root.popupText
          accent: Commons.Color.accent
          fontFamily: root.uiFont
          fontSize: Style.font.bodySmall
          onClicked: {
            if (root.wrappedService) root.wrappedService.openWrapped()
            root.popupOpen = false
          }
        }

        Button {
          width: (parent.width - Style.space(6)) / 2
          bordered: true
          iconText: "󰇚"
          text: tr.t("actions.updateScripts")
          foreground: root.popupText
          accent: Commons.Color.accent
          fontFamily: root.uiFont
          fontSize: Style.font.bodySmall
          enabled: !root.isUpdatingScripts
          opacity: enabled ? 1.0 : 0.65
          onClicked: {
            if (root.wrappedService) root.wrappedService.updateScripts()
          }
        }
      }
    }
  }

  Component.onCompleted: {
    resolveService()
    if (!wrappedService) {
      parseFallbackConfig(fallbackConfigFile.text)
      parseFallbackStatus(fallbackStatusFile.text)
    }
  }
}
