import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons

Item {
  id: root

  property var shell: null
  property string omarchyPath: ""

  readonly property string homeDir: Quickshell.env("HOME") || ""
  readonly property string pluginDir: String(Qt.resolvedUrl(".")).replace(/^file:\/\//, "").replace(/\/+$/, "")
  readonly property string stateDir: homeDir + "/.local/state/omarchy/wrapped"
  readonly property string usageDir: homeDir + "/.local/state/omarchy/agents/usage"

  // Config state (backed by ~/.local/state/omarchy/wrapped/config.json)
  property string code: ""
  property string mode: "manual"
  property string reviewRunner: "t3"
  property int refreshDays: 7
  property string machineName: ""

  // Runtime status state (backed by ~/.local/state/omarchy/wrapped/status.json)
  property bool syncing: false
  property bool reviewLaunching: false
  property bool updatingScripts: false
  property bool configuring: false
  property bool keyed: false
  property string lastSyncAt: ""
  property bool lastSyncOk: true
  property string lastSyncTrigger: ""
  property string lastError: ""
  property string lastReviewAt: ""
  property string lastReviewRunner: ""
  property int responses: 0
  property int sessions: 0
  property real costUsd: 0
  property string dateFrom: ""
  property string dateTo: ""
  property string topModel: ""
  property real topModelShare: 0
  property int machinesCount: 1
  property string machinesLabel: ""
  property int limitReadingsCount: 0
  property string lastLimitRecordedAt: ""
  property var trackedProviders: []

  readonly property bool hasError: !lastSyncOk || lastError !== ""
  readonly property string wrappedUrl: code !== "" ? ("https://wrappedbyadam.com/w/" + encodeURIComponent(code)) : "https://wrappedbyadam.com"

  function scriptPath(name) {
    return pluginDir + "/scripts/" + name
  }

  function applyConfig(raw) {
    if (!raw || raw.trim() === "") return
    try {
      const cfg = JSON.parse(raw)
      if (!cfg || typeof cfg !== "object") return
      if (typeof cfg.code === "string" && cfg.code.length > 0) code = cfg.code
      if (cfg.mode === "auto" || cfg.mode === "manual") mode = cfg.mode
      if (cfg.reviewRunner === "t3" || cfg.reviewRunner === "omarchy") reviewRunner = cfg.reviewRunner
      if (typeof cfg.refreshDays === "number" && cfg.refreshDays >= 1) refreshDays = Math.floor(cfg.refreshDays)
      if (typeof cfg.machineName === "string") machineName = cfg.machineName
    } catch (e) {
      // Ignore transient partial reads
    }
  }

  function applyStatus(raw) {
    if (!raw || raw.trim() === "") return
    try {
      const st = JSON.parse(raw)
      if (!st || typeof st !== "object") return
      syncing = Boolean(st.syncing) || syncProc.running
      reviewLaunching = Boolean(st.reviewLaunching) || reviewProc.running
      updatingScripts = Boolean(st.updatingScripts) || updateProc.running
      keyed = Boolean(st.keyed)
      lastSyncAt = String(st.lastSyncAt || "")
      lastSyncOk = st.lastSyncOk !== false
      lastSyncTrigger = String(st.lastSyncTrigger || "")
      lastError = String(st.lastError || "")
      lastReviewAt = String(st.lastReviewAt || "")
      lastReviewRunner = String(st.lastReviewRunner || "")
      responses = Number(st.responses || 0)
      sessions = Number(st.sessions || 0)
      costUsd = Number(st.costUsd || 0)
      dateFrom = String(st.dateFrom || "")
      dateTo = String(st.dateTo || "")
      topModel = String(st.topModel || "")
      topModelShare = Number(st.topModelShare || 0)
      machinesCount = Number(st.machinesCount || 1)
      machinesLabel = String(st.machinesLabel || "")
      limitReadingsCount = Number(st.limitReadingsCount || 0)
      lastLimitRecordedAt = String(st.lastLimitRecordedAt || "")
      trackedProviders = Array.isArray(st.trackedProviders) ? st.trackedProviders : []
    } catch (e) {
      // Ignore transient partial reads
    }
  }

  function isAutoSyncDue() {
    if (code === "" || mode !== "auto") return false
    if (syncing || syncProc.running) return false
    if (!lastSyncAt) return true
    var parsed = Date.parse(lastSyncAt)
    if (isNaN(parsed)) return true
    var ageMs = Date.now() - parsed
    return ageMs >= refreshDays * 86400 * 1000
  }

  function recordLimitsNow() {
    if (recordProc.running) return
    recordProc.command = ["python3", scriptPath("record_limits.py")]
    recordProc.running = true
  }

  function refreshSummary() {
    if (code === "" || refreshProc.running || syncProc.running) return false
    refreshProc.command = ["python3", scriptPath("sync.py"), "refresh-summary"]
    refreshProc.running = true
    return true
  }

  function syncNow(isAuto) {
    if (syncProc.running) return false
    syncing = true
    lastError = ""
    var args = ["python3", scriptPath("sync.py"), "sync"]
    if (isAuto) args.push("--auto")
    syncProc.command = args
    syncProc.running = true
    return true
  }

  function configure(rawText) {
    var trimmed = String(rawText || "").trim()
    if (trimmed === "" || configProc.running) return false
    configuring = true
    lastError = ""
    configProc.command = ["python3", scriptPath("sync.py"), "configure", trimmed]
    configProc.running = true
    return true
  }

  function copyLinkPrompt() {
    if (linkProc.running) return false
    linkProc.command = ["python3", scriptPath("sync.py"), "copy-link"]
    linkProc.running = true
    return true
  }

  function setMode(nextMode) {
    var clean = String(nextMode || "").toLowerCase()
    if (clean !== "auto" && clean !== "manual") return false
    mode = clean
    if (modeProc.running) modeProc.running = false
    modeProc.command = ["python3", scriptPath("sync.py"), "set-mode", clean]
    modeProc.running = true
    if (clean === "auto" && isAutoSyncDue()) {
      autoDueTimer.restart()
    }
    return true
  }

  function setReviewRunner(nextRunner) {
    var clean = String(nextRunner || "").toLowerCase()
    if (clean !== "t3" && clean !== "omarchy") return false
    reviewRunner = clean
    if (runnerProc.running) runnerProc.running = false
    runnerProc.command = ["python3", scriptPath("sync.py"), "set-runner", clean]
    runnerProc.running = true
    return true
  }

  function triggerFullReview(runnerOverride) {
    if (reviewProc.running) return false
    reviewLaunching = true
    lastError = ""
    var args = ["python3", scriptPath("trigger_full_review.py")]
    var r = String(runnerOverride || reviewRunner || "t3").toLowerCase()
    if (r === "t3" || r === "omarchy") {
      args.push("--runner")
      args.push(r)
    }
    reviewProc.command = args
    reviewProc.running = true
    return true
  }

  function updateScripts() {
    if (updateProc.running) return false
    updatingScripts = true
    lastError = ""
    updateProc.command = ["python3", scriptPath("sync.py"), "update-scripts"]
    updateProc.running = true
    return true
  }

  function openWrapped() {
    if (openProc.running) return
    openProc.command = ["xdg-open", wrappedUrl]
    openProc.running = true
  }

  function statusJson() {
    return JSON.stringify({
      code: code,
      keyed: keyed,
      mode: mode,
      reviewRunner: reviewRunner,
      refreshDays: refreshDays,
      machineName: machineName,
      syncing: syncing,
      reviewLaunching: reviewLaunching,
      updatingScripts: updatingScripts,
      lastSyncAt: lastSyncAt,
      lastSyncOk: lastSyncOk,
      lastError: lastError,
      responses: responses,
      sessions: sessions,
      costUsd: costUsd,
      topModel: topModel,
      machinesCount: machinesCount,
      machinesLabel: machinesLabel,
      limitReadingsCount: limitReadingsCount,
      trackedProviders: trackedProviders
    })
  }

  // Reactive watchers for plugin config and status files.
  WatchedFile {
    id: configFile
    path: root.stateDir + "/config.json"
    onTextChanged: root.applyConfig(text)
  }

  WatchedFile {
    id: statusFile
    path: root.stateDir + "/status.json"
    onTextChanged: root.applyStatus(text)
  }

  // Zero-polling watchers on Omarchy's built-in omarchy.agents usage state.
  WatchedFile {
    path: root.usageDir + "/agy.json"
    onTextChanged: if (text !== "") limitDebounce.restart()
  }
  WatchedFile {
    path: root.usageDir + "/claude.json"
    onTextChanged: if (text !== "") limitDebounce.restart()
  }
  WatchedFile {
    path: root.usageDir + "/opencode.json"
    onTextChanged: if (text !== "") limitDebounce.restart()
  }
  WatchedFile {
    path: root.usageDir + "/codex.json"
    onTextChanged: if (text !== "") limitDebounce.restart()
  }
  WatchedFile {
    path: root.usageDir + "/grok.json"
    onTextChanged: if (text !== "") limitDebounce.restart()
  }

  Timer {
    id: limitDebounce
    interval: 2000
    repeat: false
    onTriggered: root.recordLimitsNow()
  }

  // Startup: record current limits, pull latest merged /api/summary, and auto-sync if due.
  Timer {
    id: startupTimer
    interval: 6000
    repeat: false
    running: true
    onTriggered: {
      root.recordLimitsNow()
      root.refreshSummary()
      if (root.isAutoSyncDue()) autoDueTimer.restart()
    }
  }

  Timer {
    id: autoDueTimer
    interval: 5000
    repeat: false
    onTriggered: if (root.isAutoSyncDue()) root.syncNow(true)
  }

  // Hourly check: refresh merged summary (+ rebuild --if-stale when keyed) and auto-sync if due.
  Timer {
    id: scheduleTimer
    interval: 3600000
    repeat: true
    running: true
    onTriggered: {
      root.refreshSummary()
      if (root.isAutoSyncDue()) root.syncNow(true)
    }
  }

  Process {
    id: recordProc
    onExited: root.applyStatus(statusFile.text)
  }

  Process {
    id: refreshProc
    onExited: root.applyStatus(statusFile.text)
  }

  Process {
    id: syncProc
    onExited: {
      root.syncing = false
      root.applyStatus(statusFile.text)
    }
  }

  Process {
    id: configProc
    onExited: {
      root.configuring = false
      root.applyConfig(configFile.text)
      root.applyStatus(statusFile.text)
    }
  }

  Process {
    id: linkProc
    onExited: root.applyStatus(statusFile.text)
  }

  Process {
    id: modeProc
    onExited: root.applyConfig(configFile.text)
  }

  Process {
    id: runnerProc
    onExited: root.applyConfig(configFile.text)
  }

  Process {
    id: reviewProc
    onExited: {
      root.reviewLaunching = false
      root.applyStatus(statusFile.text)
    }
  }

  Process {
    id: updateProc
    onExited: {
      root.updatingScripts = false
      root.applyStatus(statusFile.text)
    }
  }

  Process {
    id: openProc
  }

  IpcHandler {
    target: "reuben.wrapped"

    function sync() {
      root.syncNow(false)
    }

    function refresh() {
      root.refreshSummary()
    }

    function record() {
      root.recordLimitsNow()
    }

    function configure(text: string) {
      root.configure(text)
    }

    function copyLink() {
      root.copyLinkPrompt()
    }

    function fullReview() {
      root.triggerFullReview("")
    }

    function setMode(nextMode: string) {
      root.setMode(nextMode)
    }

    function setRunner(nextRunner: string) {
      root.setReviewRunner(nextRunner)
    }

    function updateScripts() {
      root.updateScripts()
    }

    function status(): string {
      return root.statusJson()
    }
  }

  Component.onCompleted: {
    applyConfig(configFile.text)
    applyStatus(statusFile.text)
  }
}
