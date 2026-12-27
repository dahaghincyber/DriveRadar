/* DriveRadar v3.7.0 - bilingual desktop web UI (vanilla JS, zero dependencies) */

const ICONS = {
  radar: `<circle cx="12" cy="12" r="9"></circle><circle cx="12" cy="12" r="4"></circle><line x1="12" y1="12" x2="17" y2="7"></line>`,
  drive: `<line x1="22" y1="12" x2="2" y2="12"></line><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"></path><line x1="6" y1="16" x2="6.01" y2="16"></line><line x1="10" y1="16" x2="10.01" y2="16"></line>`,
  play: `<polygon points="6 4 20 12 6 20 6 4"></polygon>`,
  pause: `<rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect>`,
  shield: `<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path>`,
  edit: `<path d="M12 20h9"></path><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path>`,
  folder: `<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path>`,
  tree: `<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="8" y1="13" x2="16" y2="13"></line><line x1="8" y1="17" x2="13" y2="17"></line>`,
  moreV: `<circle cx="12" cy="5" r="1"></circle><circle cx="12" cy="12" r="1"></circle><circle cx="12" cy="19" r="1"></circle>`,
  undo: `<path d="M3 7v6h6"></path><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"></path>`,
  sun: `<circle cx="12" cy="12" r="4"></circle><path d="M12 2v2"></path><path d="M12 20v2"></path><path d="m4.93 4.93 1.41 1.41"></path><path d="m17.66 17.66 1.41 1.41"></path><path d="M2 12h2"></path><path d="M20 12h2"></path><path d="m6.34 17.66-1.41 1.41"></path><path d="m19.07 4.93-1.41 1.41"></path>`,
  moon: `<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>`,
  arrowRight: `<line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline>`,
  chevronUp: `<polyline points="18 15 12 9 6 15"></polyline>`,
  chevronDown: `<polyline points="6 9 12 15 18 9"></polyline>`,
  close: `<line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line>`,
  check: `<polyline points="20 6 9 17 4 12"></polyline>`,
  plus: `<line x1="12" y1="5" x2="12" y2="19"></line><line x1="5" y1="12" x2="19" y2="12"></line>`,
  link: `<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path>`,
  clock: `<circle cx="12" cy="12" r="9"></circle><polyline points="12 7 12 12 15 15"></polyline>`,
  trash: `<polyline points="3 6 5 6 21 6"></polyline><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"></path><path d="M10 11v6"></path><path d="M14 11v6"></path><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"></path>`,
  download: `<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line>`,
  folderOpen: `<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path><line x1="12" y1="11" x2="12" y2="17"></line><polyline points="9 14 12 11 15 14"></polyline>`,
  reveal: `<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path><circle cx="13" cy="13" r="2.5"></circle><line x1="14.8" y1="14.8" x2="17.5" y2="17.5"></line>`,
  copy: `<rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>`,
};

function iconSvg(name, size = 16, cls = "") {
  const body = ICONS[name] || "";
  const cAttr = cls ? ` class="${cls}"` : "";
  return `<svg${cAttr} viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
}

const I18N = {
  en: {
    navGroupMain: "Main",
    navGroupTools: "Tools",
    quickTools: "Quick Tools",
    menu: "Menu", refresh: "Refresh", cancel: "Cancel", btnPause: "Pause", btnResume: "Resume from here", btnDiscard: "Discard",
    language: "Language", calendar: "Calendar",
    calendarShamsi: "Shamsi", calendarGregorian: "Gregorian", settings: "Settings",
    fontSize: "Font Size", fontSmall: "Small", fontMedium: "Medium", fontLarge: "Large", fontXL: "XL",
    theme: "Theme", themeDark: "Dark", themeLight: "Light",
    undoHistory: "Undo History", undoHistoryShort: "Undo History",
    csvExport: "Excel Output (CSV)", ffprobeTool: "Video Durations (FFprobe)",
    scanFolder: "Scan a Specific Folder…", registerDrive: "Register Offline Drive", about: "About DriveRadar",
    close: "Close", save: "Save", clear: "Clear", register: "Register", undo: "Undo",
    navDrives: "Drives", navFindings: "Radar Findings", navAi: "AI Assistant", navQueue: "Execution Queue",
    driveCount: "{n} drives", filesWord: "files", opsWord: "operations", bytesWord: "bytes",
    reclaimableLabel: "reclaimable",
    batchPhaseA: "Batch A", batchPhaseB: "Batch B",
    fleetTitle: "Drive Fleet",
    fleetSubtitle: "Hardware volume-serial identity, live USB status and single-pass drive maps.",
    heroFleetOverview: "Fleet Overview",
    summaryCardTitle: "Storage & Radar Summary",
    summaryTotalCapacity: "Connected Capacity",
    summaryIndexedFiles: "Scanned Files",
    summaryReclaimable: "Reclaimable Space",
    analyzeFleet: "Analyze Fleet", fleetProgressLoading: "Reading drive fleet…",
    mappedDrives: "{mapped}/{total} drives mapped",
    mappedPill: "{mapped}/{total} mapped",
    connectedCount: "{n} connected",
    fleetGuide: "Plug in next drive → Scan → Done. Safely eject and plug in the next drive.",
    fleetPendingNames: "Registered, waiting for drive: {names}",
    fleetOfflineNames: "Mapped but unplugged: {names}",
    fleetNoRegistered: "No drives registered yet. Plug in a drive or register a drive name to start the fleet.",
    fleetConnectedNotScanned: "{n} drive(s) connected — click Scan Drive to begin.",
    fleetAllMapped: "All registered drives are mapped. Safely plug the next drive when ready.",
    localDisk: "Local Disk",
    badgeOnline: "ONLINE", badgeOffline: "OFFLINE", badgePending: "WAITING",
    badgeIndexed: "INDEXED", badgeScanning: "SCANNING", badgeUnindexed: "NOT SCANNED",
    scanDrive: "Scan Drive", rescanDrive: "Rescan", scanning: "Scanning…",
    etaEstimate: "Estimated scan time: ~{eta}", prevScanDuration: "Previous scan: {d}",
    scanningBtn: "Scanning…",
    queuedBtn: "In queue (#{n} · ~{eta})",
    addToQueueBtn: "Add to scan queue (~{eta})",
    verifySha: "Verify SHA-256 Only", verifyShaBusy: "Queued SHA-256 verification",
    toggleAutoShaOff: "Disable Auto SHA-256", toggleAutoShaOn: "Enable Auto SHA-256",
    shaAutoOff: "Auto SHA off",
    shadeActive: "Active Scan", shadeTitle: "Activity & Scan Queue", shadeEtaBadge: "Total ETA: ~{eta}",
    shadeEmptyQueue: "Scan queue is empty.", shadePauseBtn: "Pause", shadeCancelBtn: "Cancel",
    shadeResumeBtn: "Resume from here", pausedReadyStage: "Paused — ready to resume",
    shadeDrive: "Drive:", shadeSerial: "Serial:", shadeStage: "Stage:",
    shadeCurrentFile: "Current file:", shadeProgress: "Progress:", shadeElapsed: "Elapsed",
    shadeRemaining: "Remaining ETA", shadeTimeout: "Safety scan ceiling:", shadeCancelScan: "Stop active scan",
    shadeQueueTotal: "Total estimated time until queue finishes:", shadeQueueTitle: "Queued Drives",
    shadeQueueAll: "Queue All Drives", shadeClear: "Clear queue",
    queueAllQueued: "Added {n} drive(s) to the scan queue.", queueAllNone: "No online drives available to queue.",
    queueMoveUp: "Move up", queueMoveDown: "Move down", queueItemRemove: "Remove from queue",
    scanHistoryHint: "Scan history: durations, file counts, speeds (MB/s) and timeout flags. Used for smart ETA estimation.",
    scanHistoryEmpty: "No scan history recorded yet.",
    shHistoryDrive: "Drive", shHistorySerial: "Serial", shHistoryDuration: "Duration", shHistoryFiles: "Files",
    shHistorySpeed: "MB/s", shHistoryTimedOut: "Timed out", shHistoryAt: "Scanned at",
    yesWord: "Yes", noWord: "No",
    menuScanHistory: "Scan History & Timings",
    viewMap: "View Tree Map", bindDrive: "Bind Drive",
    cardMenu: "More actions", menuVerifySha: "Verify SHA-256 Only",
    menuToggleAutoSha: "Toggle Auto SHA-256", menuRename: "Rename Drive", menuViewMap: "View Tree Map",
    menuRevealCatalog: "Reveal Catalog File",
    menuDeleteCatalog: "Delete Drive Catalog",
    catalogSize: "Catalog size",
    catalogStorageTitle: "Catalog Storage",
    catalogsFolderLabel: "Catalogs folder:",
    openCatalogsFolder: "Open Catalogs Folder",
    compactDatabases: "Compact Databases",
    catalogFleetDbLabel: "Central fleet DB ({name}): {size}",
    catalogStorageEmpty: "No per-drive catalog shards created yet.",
    catalogDeleteBtn: "Delete",
    catalogRevealBtn: "Reveal",
    confirmDeleteCatalog: "Delete the SQLite catalog for «{name}»?\n\nThis removes only its database file ({file}) to reclaim disk space immediately. Your actual files on the drive will NOT be touched.",
    toastCatalogDeleted: "Catalog deleted for «{name}».",
    toastVacuumDone: "Compacted {n} database(s): {before} → {after} (saved {saved}).",
    toastVacuumRunning: "Compacting databases…",
    pendingBindHint: "Waiting for this drive to be plugged in. Open Bind to attach a connected drive.",
    neverScanned: "Never", lastScan: "Last scan", files: "Files", indexed: "Indexed",
    serial: "Serial", total: "Total", free: "Free", used: "Used",
    quickHashes: "Quick hashes", fullHashes: "Full SHA-256",
    plugInToScan: "Plug in to rescan", discoveredDrive: "Discovered",
    findingsTitle: "Radar Findings",
    findingsSubtitle: "Auto-Radar detects duplicates, protected Collect assets, trims and single-copy risks.",
    refreshFindings: "Refresh Findings",
    statClusters: "Duplicate clusters", statReclaimable: "Reclaimable", statUniqueCollect: "Protected Collect assets",
    statCollisions: "Trims / collisions", statSingleCopy: "Single-copy risk folders", statUnverified: "Unverified candidates",
    statFiles: "Indexed files", statIndexedSize: "Indexed size", statVerified: "{n} full SHA-256 verified",
    statReadOnly: "read-only warnings", statZeroBackup: "zero backup elsewhere", statNeedOnline: "need full SHA-256",
    tabClusters: "Duplicate Clusters", tabUnique: "Unique Collect (Protected)", tabCollisions: "Trims & Collisions (Read-only)",
    tabSingleCopy: "Single-Copy Risk", tabUnverified: "Unverified",
    emptyFindings: "No radar findings yet. Scan drives and press Analyze Fleet.",
    emptyClusters: "No verified exact duplicate clusters found.",
    emptyUnique: "No unique assets inside Collect/Cleanup folders.",
    emptyCollisions: "No suspected trimmed clips or camera filename collisions.",
    emptySingleCopy: "No single-copy high-risk folders above the configured threshold.",
    emptyUnverified: "No unverified duplicate candidates. Every candidate has full SHA-256 verification.",
    clusterLabel: "Cluster", master: "MASTER", duplicate: "DUPLICATE", shaVerified: "SHA-256 VERIFIED",
    quickVerified: "Exact Size + 3-Point Hash",
    unverifiedBadge: "UNVERIFIED", protectedBadge: "PROTECTED", collectBadge: "COLLECT",
    quarantinableBadge: "QUARANTINABLE", readOnlyBadge: "READ-ONLY", reclaimable: "{size} reclaimable",
    openInExplorer: "Reveal", reason: "Reason",
    uniqueNote: "Protected unique asset inside a Collect/Cleanup folder — NEVER quarantined; rescue/backup only.",
    masterLarger: "MASTER · LARGER", smallerOther: "OTHER · SMALLER / READ-ONLY",
    collisionNote: "Read-only warning: never overwrite the larger/longer master and never auto-quarantine either file.",
    ratio: "ratio {pct}%", duration: "duration", largerDuration: "larger", otherDuration: "smaller",
    singleCopyNote: "Large folder exists on ONLY one drive with zero backup on any other drive in the fleet.",
    backupZero: "0% backup", folderFiles: "{n} files", highRisk: "HIGH RISK",
    unverifiedNote: "Full SHA-256 verification is required before quarantine. Reconnect the drive or rescan, then run Analyze Fleet again.",
    categoryCamera: "Camera filename collision", categoryTrim: "Premiere trim suspect",
    categorySuspectedTrim: "Suspected trim", categorySameName: "Same name, different content",
    aiTitle: "AI Brain Bridge",
    aiSubtitle: "Two-way copy/paste or file-upload workflow with any online LLM. Hard safety guardrails enforced.",
    aiExportTitle: "Export AI Brief",
    aiExportDesc: "Creates a multi-file report bundle (one main fleet summary + one separate .txt per drive) with capacity, folder-level duplicate matrix, top clusters, protected assets and a strict prompt.",
    reportModeSummary: "Summary (LLM-Friendly)",
    reportModeDetailed: "Detailed (Full Archive)",
    reportModeHint: "In both modes, every drive gets its own separate .txt file inside the exported report folder.",
    exportBrief: "Export Report Bundle",
    chooseFolderExport: "Choose Folder & Export…",
    revealBrief: "Reveal Report in Folder",
    copyBrief: "Copy Summary Brief",
    saveBriefAs: "Save As…", briefPreview: "Brief preview",
    briefExported: "Report bundle saved to {path}",
    briefRevealEmpty: "Export a report bundle first.",
    aiImportTitle: "Import AI Plan JSON",
    aiImportDesc: "Paste the LLM response containing a DriveRadar Plan JSON block (schema_version 1.0) or upload the file. Unsafe commands are rejected clearly.",
    uploadPlanFile: "Upload Plan File", validatePlan: "Validate Plan",
    planPlaceholder: 'Paste the online AI response here — it may contain prose plus a ```json DriveRadar Plan JSON``` block with "schema_version": "1.0".',
    briefExported: "AI Brief exported to {path}",
    briefCopied: "AI Brief copied to clipboard.",
    briefCopyFailed: "Could not copy automatically. Brief preview opened for manual copy.",
    planImported: "Plan parsed: {safe} safe action(s), {rejected} rejected.",
    planResultTitle: "Validation result",
    safeBadge: "SAFE", rejectedBadge: "REJECTED",
    safeActions: "Safe actions ({n})", rejectedActions: "Rejected unsafe commands ({n})",
    sendToQueue: "Send {n} Safe Action(s) to Execution Queue",
    noSafeActions: "No safe actions to enqueue.",
    ruleLabel: "Rule",
    clusterFiles: "Cluster #{id} · {n} file(s)",
    filesInAction: "Files",
    queueTitle: "Execution Queue",
    queueSubtitle: "Batch A runs single-drive ops first, then Batch B two-drive copies.",
    refreshQueue: "Refresh Queue", drivesConnected: "{n} connected",
    queueSummaryTitle: "Minimized-Swap Wizard",
    guide1: "1 · Plug in next drive → Scan → Done! Safely eject and plug in the next drive.",
    guide2: "2 · Batch A: single-drive operations first (instant same-drive quarantine moves + undo manifest).",
    guide3: "3 · Batch B: two-drive copy + streaming SHA-256 verify; MOVE_PROJECT quarantines source only after verification.",
    queueEmpty: "No batches queued yet.",
    queueEmptyDesc: "Import an AI plan above and send its safe actions to the queue. DriveRadar groups single-drive operations first, then two-drive operations.",
    batchLabel: "{phase} #{id}", singleDrive: "Single-drive", twoDrive: "Two-drive",
    statusPending: "PENDING", statusReady: "READY", statusWaiting: "WAITING FOR DRIVE", statusInProgress: "IN PROGRESS",
    statusPaused: "PAUSED — RESUMABLE", statusCompleted: "COMPLETED", statusFailed: "FAILED",
    requiredDrives: "Required drives", onlineDrive: "ONLINE", offlineDrive: "OFFLINE",
    startBatch: "Start This Batch", resumeBatch: "Resume This Batch", runningBatch: "Running…",
    waitingForDrives: "Waiting for drive(s): {drives}",
    batchCompleted: "Completed", manifestLabel: "Undo manifest", filesProgress: "{done}/{total} files",
    opsLabel: "{done}/{total} operations", batchReadyHint: "Required drive(s) online — ready to start.",
    batchWaitingHint: "Plug in the missing drive(s); the button lights up automatically.",
    pausedHint: "Interrupted safely. Reconnect the required drive(s) and resume from the exact next file.",
    failedHint: "Stopped on an error. Review details before retrying.",
    opPending: "pending", opInProgress: "in progress", opDone: "done", opFailed: "failed", opCopied: "copied",
    verificationModeLabel: "Duplicate Verification Level",
    vmodeSmartHybrid: "Smart Hybrid",
    vmodeQuickHash: "Fast (3-Point Hash)",
    vmodeStrictSha: "Strict (Full SHA-256)",
    smartShaMaxMbLabel: "Full SHA-256 Size Threshold (MB)",
    verificationModeHint: "In Smart Hybrid mode, files smaller than 500 MB are verified with full SHA-256, while large videos are verified via exact byte size + 3-point quick hash (192 KB).",
    largeFolderThreshold: "Single-copy high-risk folder threshold (GB)",
    settingsHint: "Changes apply to new scans, tree maps and AI briefs. Run Analyze Fleet again after changing the threshold.",
    saveSettingsDone: "Settings saved.",
    driveDisplayName: "Drive display name", bindConnectedDrive: "Bind a connected drive now (optional)",
    bindLater: "Bind later by volume label when plugged",
    registerHint: "Letters can shift when swapping USB drives. DriveRadar identifies drives permanently by hardware Volume Serial Number. Leave unbound to bind automatically by label when plugged.",
    registerDone: "Drive added to fleet.",
    registerNameRequired: "Enter a drive display name.",
    undoHint: "Every quarantine move writes a JSON manifest. One click restores the original files to their exact previous paths.",
    noUndo: "No undo manifests yet.",
    undoRun: "Undo", undoDone: "Quarantine restored from manifest.",
    undoneBadge: "UNDONE", browseManifest: "Open Manifest File…",
    cancelDone: "Cancel requested.",
    toastPaused: "Progress saved — you can turn off the PC and resume later.",
    toastResumed: "Resumed from where it left off.",
    toastDiscarded: "Paused job discarded.",
    resumeBanner: "Saved paused job: «{name}» ({pct} done)",
    resumeBannerQueuedSuffix: " — {n} more in scan queue",
    resumeBannerLabel: "Saved paused job:",
    resumeBannerQueued: "more in scan queue:",
    badgePaused: "Paused ({pct}%)",
    badgeIncomplete: "Incomplete ({pct}%)",
    badgeQueued: "Queued #{n}",
    btnResumeScan: "Resume Scan ({pct}%)",
    menuRestartScan: "Rescan from Scratch",
    verifyShaStarted: "SHA-256 verification started for this drive.",
    verifyShaDone: "SHA-256 verification complete. Radar findings updated.",
    mapCopied: "Tree map copied to clipboard.",
    mapTruncatedNotice: "Showing first {shown} of {total} lines for instant preview (saved file & Copy contain the full map).",
    showFullMap: "Show Full Map ({total} lines)",
    showMoreFindings: "Show {more} More ({shown} of {total})",
    jobAnalyzeTitle: "Analyze Fleet",
    jobBatchTitle: "Execution Batch #{id}",
    jobUndoTitle: "Undo Quarantine",
    jobFfprobeTitle: "Video Duration Probe",
    shaTaskBadge: "SHA-256",
    aboutP1: "Public open-source Windows archival radar, AI-assisted organizer and multi-drive orchestrator for video/media archives.",
    aboutP2: "Hardware drive identity via Windows Volume Serial Number — never drive letters.",
    aboutP3: "Zero hard deletes. Duplicates move to _DRIVERADAR_QUARANTINE_ with 1-click JSON Undo.",
    aboutP4: "Mandatory full SHA-256 verification for duplicate quarantine and MOVE_PROJECT source quarantine.",
    aboutP5: "Local HTTP server + native desktop window, zero pip dependencies, MIT License.",
    footerTagline: "Local-first Windows archival radar · MIT License · zero pip dependencies",
    toastScanStarted: "Scan started. One pass builds the tree map and indexes files.",
    toastScanDone: "Scan complete: tree map, SQLite index and Auto-Radar findings updated.",
    toastAnalyzeStarted: "Analyzing fleet…",
    toastAnalyzeDone: "Fleet analysis complete. Radar findings refreshed.",
    toastBatchStarted: "Batch started.",
    toastCsvExported: "CSV exported to {path}",
    toastFfprobeStarted: "Probing media durations with ffprobe…",
    toastFfprobeDone: "Duration probing finished for {n} collision(s).",
    toastQueueEnqueued: "{n} operation(s) queued in {b} batch(es).",
    toastUndoStarted: "Restoring files from manifest…",
    toastFolderScanCancelled: "Folder selection cancelled.",
    toastRequestFailed: "Request failed: {msg}",
    toastConnectedLost: "Cannot reach local DriveRadar server.",
    mapTitle: "Tree Map — {name}", mapEmpty: "No tree map stored for this drive yet.",
    mapLoading: "Loading tree map…",
    actionQuarantine: "QUARANTINE_DUPLICATES", actionCopyBackup: "COPY_BACKUP",
    actionMoveProject: "MOVE_PROJECT", actionRescueUnique: "RESCUE_UNIQUE",
    ruleNoHardDelete: "no_hard_delete", guardRejected: "Rejected by hard safety guardrail.",
    applyAutoRefresh: "Live — auto-refresh every 2s",
    dataFolder: "Data Folder",
    openDataFolder: "Open Data Folder",
    treeMapsFolder: "Tree Maps Folder",
    mapSavedTo: "Saved to:",
    mapReveal: "Reveal in Folder",
    mapCopy: "Copy Map",
    mapSaveAs: "Save As…",
    rename: "Rename",
  },
  fa: {
    navGroupMain: "اصلی",
    navGroupTools: "ابزارها",
    quickTools: "ابزارهای سریع",
    menu: "منو", refresh: "بازخوانی", cancel: "لغو", btnPause: "توقف موقت", btnResume: "ادامه از همین مرحله", btnDiscard: "صرف‌نظر",
    language: "زبان", calendar: "تقویم",
    calendarShamsi: "شمسی", calendarGregorian: "میلادی", settings: "تنظیمات",
    fontSize: "اندازه فونت", fontSmall: "کوچک", fontMedium: "متوسط", fontLarge: "بزرگ", fontXL: "خیلی بزرگ",
    theme: "پوسته", themeDark: "تیره", themeLight: "روشن",
    undoHistory: "تاریخچه بازگردانی (Undo)", undoHistoryShort: "تاریخچه بازگردانی (Undo)",
    csvExport: "خروجی اکسل (CSV)", ffprobeTool: "محاسبه زمان ویدیوها (FFprobe)",
    scanFolder: "اسکن یک پوشه خاص…", registerDrive: "ثبت نام هارد آفلاین", about: "درباره DriveRadar",
    close: "بستن", save: "ذخیره", clear: "پاک کردن", register: "ثبت", undo: "بازگردانی",
    navDrives: "هاردها و درایوها", navFindings: "یافته‌های رادار",
    navAi: "مشاوره با هوش مصنوعی", navQueue: "صف اجرا",
    driveCount: "{n} درایو", filesWord: "فایل", opsWord: "عملیات", bytesWord: "بایت",
    reclaimableLabel: "قابل آزادسازی",
    batchPhaseA: "مرحله اول (تک‌هارد)", batchPhaseB: "مرحله دوم (انتقال بین دو هارد)",
    fleetTitle: "هاردها و درایوها",
    fleetSubtitle: "شناسه سخت‌افزاری با شماره سریال والیوم، وضعیت زنده USB و نقشه هارد در یک گذر.",
    heroFleetOverview: "وضعیت کلی ناوگان",
    summaryCardTitle: "خلاصه ظرفیت و رادار",
    summaryTotalCapacity: "ظرفیت کل متصل",
    summaryIndexedFiles: "فایل‌های اسکن‌شده",
    summaryReclaimable: "فضای قابل آزادسازی",
    analyzeFleet: "تحلیل کل هاردها", fleetProgressLoading: "در حال خواندن هاردها و درایوها…",
    mappedDrives: "{mapped}/{total} درایو نقشه‌برداری شد",
    mappedPill: "{mapped}/{total} نقشه‌برداری‌شده",
    connectedCount: "{n} متصل",
    fleetGuide: "هارد بعدی را وصل کنید ← اسکن ← تمام! سپس به صورت ایمن جدا کنید.",
    fleetPendingNames: "ثبت‌شده و منتظر اتصال: {names}",
    fleetOfflineNames: "نقشه‌برداری‌شده ولی جدا شده: {names}",
    fleetNoRegistered: "هنوز هاردی ثبت نشده است. یک هارد وصل کنید یا نام هارد را ثبت کنید.",
    fleetConnectedNotScanned: "تعداد {n} هارد متصل است — برای شروع، روی «اسکن هارد» بزنید.",
    fleetAllMapped: "همه هاردهای ثبت‌شده نقشه‌برداری شدند. هر وقت آماده بودید هارد بعدی را وصل کنید.",
    localDisk: "درایو محلی",
    badgeOnline: "متصل", badgeOffline: "آفلاین", badgePending: "در انتظار",
    badgeIndexed: "بررسی‌شده", badgeScanning: "در حال اسکن", badgeUnindexed: "اسکن‌نشده",
    scanDrive: "اسکن هارد", rescanDrive: "اسکن مجدد", scanning: "در حال اسکن…",
    etaEstimate: "تخمین زمان اسکن: ~{eta}", prevScanDuration: "مدت اسکن قبلی: {d}",
    scanningBtn: "در حال اسکن…",
    queuedBtn: "در صف اسکن (#{n} · ~{eta})",
    addToQueueBtn: "افزودن به صف اسکن (~{eta})",
    verifySha: "تایید فقط SHA-256 این هارد", verifyShaBusy: "تایید SHA-256 در صف",
    toggleAutoShaOff: "غیرفعال کردن SHA خودکار", toggleAutoShaOn: "فعال کردن SHA خودکار",
    shaAutoOff: "SHA خودکار غیرفعال",
    shadeActive: "در حال انجام", shadeTitle: "فعالیت و صف اسکن", shadeEtaBadge: "مجموع زمان تخمینی: ~{eta}",
    shadeEmptyQueue: "صف اسکن خالی است.", shadePauseBtn: "توقف موقت", shadeCancelBtn: "لغو",
    shadeResumeBtn: "ادامه از همین مرحله", pausedReadyStage: "متوقف‌شده — آماده ادامه",
    shadeDrive: "هارد:", shadeSerial: "سریال:", shadeStage: "مرحله:",
    shadeCurrentFile: "فایل فعلی:", shadeProgress: "پیشرفت:", shadeElapsed: "زمان سپری‌شده",
    shadeRemaining: "مانده تخمینی", shadeTimeout: "حداکثر زمان ایمنی اسکن:", shadeCancelScan: "توقف اسکن فعلی",
    shadeQueueTotal: "مجموع زمان تخمینی تا پایان صف:", shadeQueueTitle: "در صف انتظار",
    shadeQueueAll: "افزودن همه هاردها به صف", shadeClear: "پاک کردن صف",
    queueAllQueued: "{n} هارد متصل به صف اسکن اضافه شد.", queueAllNone: "هارد متصلی برای افزودن به صف وجود ندارد.",
    queueMoveUp: "انتقال به بالا", queueMoveDown: "انتقال به پایین", queueItemRemove: "حذف از صف",
    scanHistoryHint: "تاریخچه اسکن‌ها، مدت‌ها، سرعت‌ها (MB/s) و پرچم‌های تایم‌وت. برای تخمین هوشمند اسکن‌های بعدی استفاده می‌شود.",
    scanHistoryEmpty: "هنوز تاریخچه اسکنی ثبت نشده است.",
    shHistoryDrive: "هارد", shHistorySerial: "سریال", shHistoryDuration: "مدت", shHistoryFiles: "فایل‌ها",
    shHistorySpeed: "سرعت", shHistoryTimedOut: "تایم‌وت", shHistoryAt: "تاریخ اسکن",
    yesWord: "بله", noWord: "خیر",
    menuScanHistory: "تاریخچه و زمان اسکن‌ها",
    viewMap: "نمایش نقشه درختی", bindDrive: "اتصال هارد",
    cardMenu: "عملیات بیشتر", menuVerifySha: "تایید SHA-256 این هارد",
    menuToggleAutoSha: "تغییر SHA خودکار", menuRename: "تغییر نام نمایشی", menuViewMap: "نمایش نقشه درختی",
    menuRevealCatalog: "نمایش فایل کاتالوگ در پوشه",
    menuDeleteCatalog: "حذف کاتالوگ این هارد",
    catalogSize: "حجم کاتالوگ",
    catalogStorageTitle: "مدیریت فضای دیتابیس و کاتالوگ‌ها",
    catalogsFolderLabel: "پوشه کاتالوگ‌ها:",
    openCatalogsFolder: "باز کردن پوشه کاتالوگ‌ها",
    compactDatabases: "فشرده‌سازی دیتابیس‌ها",
    catalogFleetDbLabel: "دیتابیس مرکزی ناوگان ({name}): {size}",
    catalogStorageEmpty: "هنوز فایل کاتالوگی برای هاردها ساخته نشده است.",
    catalogDeleteBtn: "حذف",
    catalogRevealBtn: "نمایش در پوشه",
    confirmDeleteCatalog: "آیا کاتالوگ SQLite مربوط به «{name}» حذف شود؟\n\nاین کار فقط فایل دیتابیس ({file}) را حذف می‌کند تا فضای دیسک فوراً آزاد شود و هیچ فایلی روی خود هارد دست‌کاری یا حذف نمی‌شود.",
    toastCatalogDeleted: "کاتالوگ «{name}» با موفقیت حذف شد.",
    toastVacuumDone: "تعداد {n} دیتابیس فشرده شد: {before} ← {after} (آزادشده: {saved}).",
    toastVacuumRunning: "در حال فشرده‌سازی دیتابیس‌ها…",
    pendingBindHint: "منتظر اتصال این هارد. برای اتصال به هارد متصل فعلی، دکمه اتصال را بزنید.",
    neverScanned: "هرگز", lastScan: "آخرین اسکن", files: "فایل‌ها", indexed: "بررسی‌شده",
    serial: "سریال", total: "کل", free: "خالی", used: "پرشده",
    quickHashes: "هش‌های سریع", fullHashes: "SHA-256 کامل",
    plugInToScan: "برای اسکن وصل کنید", discoveredDrive: "کشف‌شده",
    findingsTitle: "یافته‌های رادار",
    findingsSubtitle: "تشخیص خودکار تکراری‌ها، دارایی‌های محافظت‌شده Collect، تریم‌ها و پوشه‌های تک‌نسخه.",
    refreshFindings: "بازخوانی یافته‌ها",
    statClusters: "خوشه‌های تکراری", statReclaimable: "فضای قابل آزادسازی", statUniqueCollect: "دارایی‌های محافظت‌شده Collect",
    statCollisions: "تریم / برخورد نام", statSingleCopy: "پوشه‌های تک‌نسخه پرخطر", statUnverified: "موارد در انتظار تایید",
    statFiles: "فایل‌های بررسی‌شده", statIndexedSize: "حجم بررسی‌شده", statVerified: "{n} مورد تایید کامل SHA-256",
    statReadOnly: "هشدار فقط‌خواندنی", statZeroBackup: "بدون پشتیبان جای دیگر", statNeedOnline: "نیازمند SHA-256 کامل",
    tabClusters: "خوشه‌های تکراری", tabUnique: "دارایی‌های یکتای Collect (محافظت‌شده)", tabCollisions: "تریم‌ها و برخوردها (فقط‌خواندنی)",
    tabSingleCopy: "ریسک تک‌نسخه", tabUnverified: "در انتظار تایید",
    emptyFindings: "هنوز یافته‌ای وجود ندارد. هاردها را اسکن کنید و «تحلیل کل هاردها» را بزنید.",
    emptyClusters: "هیچ خوشه تکراری دقیق تاییدشده‌ای پیدا نشد.",
    emptyUnique: "هیچ دارایی یکتایی داخل پوشه‌های Collect/Cleanup پیدا نشد.",
    emptyCollisions: "هیچ کلیپ تریم‌شده مشکوک یا برخورد نام دوربین پیدا نشد.",
    emptySingleCopy: "هیچ پوشه تک‌نسخه پرخطری بالای آستانه تنظیم‌شده وجود ندارد.",
    emptyUnverified: "هیچ موردی در انتظار تایید وجود ندارد. همه موارد تایید کامل SHA-256 دارند.",
    clusterLabel: "خوشه", master: "نسخه اصلی", duplicate: "تکراری", shaVerified: "تاییدشده با SHA-256",
    quickVerified: "بایت دقیق + هش ۳ نقطه‌ای",
    unverifiedBadge: "در انتظار تایید", protectedBadge: "محافظت‌شده", collectBadge: "Collect",
    quarantinableBadge: "قابل قرنطینه", readOnlyBadge: "فقط‌خواندنی", reclaimable: "{size} قابل آزادسازی", reclaimableLabel: "قابل آزادسازی",
    openInExplorer: "نمایش در پوشه", reason: "دلیل",
    uniqueNote: "دارایی یکتای محافظت‌شده داخل پوشه Collect/Cleanup — هرگز قرنطینه نمی‌شود؛ فقط نجات/پشتیبان‌گیری.",
    masterLarger: "نسخه اصلی · بزرگ‌تر", smallerOther: "مورد دیگر · کوچک‌تر / فقط‌خواندنی",
    collisionNote: "هشدار فقط‌خواندنی: هرگز نسخه اصلی بزرگ‌تر/بلندتر را بازنویسی نکنید و هیچ‌کدام را خودکار قرنطینه نکنید.",
    ratio: "نسبت {pct}%", duration: "مدت", largerDuration: "بزرگ‌تر", otherDuration: "کوچک‌تر",
    singleCopyNote: "پوشه بزرگ فقط روی یک هارد وجود دارد و هیچ پشتیبانی روی هاردهای دیگر ندارد.",
    backupZero: "۰٪ پشتیبان", folderFiles: "{n} فایل", highRisk: "ریسک بالا",
    unverifiedNote: "برای قرنطینه، تایید کامل SHA-256 الزامی است. هارد را وصل یا مجدد اسکن کنید و «تحلیل کل هاردها» را بزنید.",
    categoryCamera: "برخورد نام دوربین", categoryTrim: "احتمال تریم پریمیر",
    categorySuspectedTrim: "تریم مشکوک", categorySameName: "نام یکسان، محتوای متفاوت",
    aiTitle: "مشاوره با هوش مصنوعی",
    aiSubtitle: "گردش کار دوطرفه کپی/جای‌گذاری یا بارگذاری فایل با هر LLM آنلاین و قوانین ایمنی سخت‌گیرانه.",
    aiExportTitle: "ساخت گزارش برای هوش مصنوعی",
    aiExportDesc: "یک بسته گزارش چندفایلی (یک فایل خلاصه اصلی + یک فایل جداگانه برای هر هارد) در پوشه انتخاب‌شده می‌سازد؛ شامل جدول ظرفیت، ماتریس تکراری‌های سطح پوشه، خوشه‌های مهم، دارایی‌های محافظت‌شده و درخواست سخت‌گیرانه.",
    reportModeSummary: "خلاصه (مناسب هوش مصنوعی آنلاین)",
    reportModeDetailed: "مفصل (آرشیو کامل)",
    reportModeHint: "در هر دو حالت، هر هارد یک فایل .txt جداگانه در پوشه گزارش دریافت می‌کند.",
    exportBrief: "ساخت گزارش در پوشه پیش‌فرض",
    chooseFolderExport: "انتخاب پوشه و ذخیره گزارش‌ها…",
    revealBrief: "نمایش گزارش در پوشه",
    copyBrief: "کپی گزارش خلاصه",
    saveBriefAs: "ذخیره به‌عنوان…", briefPreview: "پیش‌نمایش گزارش",
    briefRevealEmpty: "ابتدا یک بسته گزارش بسازید.",
    aiImportTitle: "ورود نقشه اقدام (JSON)",
    aiImportDesc: "پاسخ LLM شامل بلوک JSON نقشه اقدام DriveRadar را جای‌گذاری کنید یا فایل را بارگذاری کنید. دستورات ناامن واضح رد می‌شوند.",
    uploadPlanFile: "بارگذاری فایل نقشه", validatePlan: "بررسی و تایید نقشه",
    planPlaceholder: "پاسخ هوش مصنوعی آنلاین را اینجا جای‌گذاری کنید — می‌تواند متن راهنما به‌همراه یک بلوک JSON برای نقشه اقدام DriveRadar باشد.",
    briefExported: "گزارش برای هوش مصنوعی در {path} ذخیره شد",
    briefCopied: "گزارش در کلیپ‌بورد کپی شد.",
    briefCopyFailed: "کپی خودکار ممکن نشد. پیش‌نمایش گزارش برای کپی دستی باز شد.",
    planImported: "نقشه پردازش شد: {safe} اقدام امن، {rejected} ردشده.",
    planResultTitle: "نتیجه بررسی نقشه",
    safeBadge: "امن", rejectedBadge: "ردشده",
    safeActions: "اقدامات امن ({n})", rejectedActions: "دستورات ناامن ردشده ({n})",
    sendToQueue: "ارسال {n} اقدام امن به صف اجرا",
    noSafeActions: "هیچ اقدام امنی برای صف وجود ندارد.",
    ruleLabel: "قانون",
    clusterFiles: "خوشه #{id} · {n} فایل",
    filesInAction: "فایل‌ها",
    queueTitle: "صف اجرا",
    queueSubtitle: "مرحله اول عملیات تک‌هارد و مرحله دوم کپی‌های بین دو هارد با تایید SHA-256.",
    refreshQueue: "بازخوانی صف", drivesConnected: "{n} متصل",
    queueSummaryTitle: "راهنمای هوشمند کمترین تعویض هارد",
    guide1: "۱ · هارد بعدی را وصل کنید ← اسکن ← تمام! سپس به صورت ایمن جدا کنید و هارد بعدی را وصل کنید.",
    guide2: "۲ · مرحله اول (تک‌هارد): ابتدا عملیات تک‌هارد (انتقال آنی به قرنطینه همان هارد + مانیفست Undo).",
    guide3: "۳ · مرحله دوم (انتقال بین دو هارد): کپی بین دو هارد + تایید دقیق SHA-256؛ MOVE_PROJECT فقط بعد از تایید، مبدأ را قرنطینه می‌کند.",
    queueEmpty: "هنوز مرحله‌ای در صف نیست.",
    queueEmptyDesc: "نقشه هوش مصنوعی را در بخش «مشاوره با هوش مصنوعی» وارد کنید و اقدامات امن آن را به صف بفرستید.",
    batchLabel: "{phase} #{id}", singleDrive: "تک‌هارد", twoDrive: "انتقال بین دو هارد",
    statusPending: "در انتظار", statusReady: "آماده", statusWaiting: "منتظر هارد", statusInProgress: "در حال اجرا",
    statusPaused: "متوقف — قابل ادامه", statusCompleted: "تکمیل‌شده", statusFailed: "ناموفق",
    requiredDrives: "هاردهای لازم", onlineDrive: "متصل", offlineDrive: "آفلاین",
    startBatch: "شروع این مرحله", resumeBatch: "ادامه این مرحله", runningBatch: "در حال اجرا…",
    waitingForDrives: "منتظر هارد(ها): {drives}",
    batchCompleted: "تکمیل‌شده", manifestLabel: "مانیفست Undo", filesProgress: "{done}/{total} فایل",
    opsLabel: "{done}/{total} عملیات", batchReadyHint: "هارد(های) لازم متصل‌اند — آماده شروع.",
    batchWaitingHint: "هارد(های) جامانده را وصل کنید؛ دکمه شروع خودکار روشن می‌شود.",
    pausedHint: "ایمن متوقف شد. هارد(های) لازم را دوباره وصل کنید و از فایل بعدی دقیق ادامه دهید.",
    failedHint: "به‌دلیل خطا متوقف شد. قبل از تلاش مجدد جزئیات را ببینید.",
    opPending: "در انتظار", opInProgress: "در حال اجرا", opDone: "انجام‌شده", opFailed: "ناموفق", opCopied: "کپی‌شده",
    verificationModeLabel: "سطح تایید فایل‌های تکراری",
    vmodeSmartHybrid: "ترکیبی هوشمند (پیشنهادی)",
    vmodeQuickHash: "سریع (هش ۳ نقطه‌ای)",
    vmodeStrictSha: "سخت‌گیرانه (SHA-256 کامل)",
    smartShaMaxMbLabel: "آستانه حجم SHA-256 کامل (مگابایت)",
    verificationModeHint: "در حالت ترکیبی هوشمند، فایل‌های کوچک‌تر از ۵۰۰ مگابایت با SHA-256 کامل و ویدیوهای حجیم با بایت دقیق + هش سریع ۳ نقطه‌ای (۱۹۲ کیلوبایت) تایید می‌شوند.",
    largeFolderThreshold: "آستانه پوشه تک‌نسخه پرخطر (گیگابایت)",
    settingsHint: "تغییرات روی اسکن‌های جدید، نقشه‌های درختی و گزارش‌های هوش مصنوعی اعمال می‌شود. پس از تغییر آستانه، «تحلیل کل هاردها» را دوباره اجرا کنید.",
    saveSettingsDone: "تنظیمات ذخیره شد.",
    driveDisplayName: "نام نمایشی هارد", bindConnectedDrive: "اتصال به هارد متصل فعلی (اختیاری)",
    bindLater: "اتصال بعدی بر اساس برچسب والیوم هنگام اتصال",
    registerHint: "حروف درایو هنگام جابه‌جایی USB تغییر می‌کنند. DriveRadar هاردها را با شماره سریال سخت‌افزاری والیوم می‌شناسد. اگر خالی بگذارید، هنگام اتصال بر اساس برچسب متصل می‌شود.",
    registerDone: "هارد به فهرست اضافه شد.",
    registerNameRequired: "نام نمایشی هارد را وارد کنید.",
    undoHint: "هر انتقال به قرنطینه یک مانیفست JSON می‌سازد. با یک کلیک فایل‌ها دقیقاً به مسیر قبلی برمی‌گردند.",
    noUndo: "هنوز مانیفست Undo وجود ندارد.",
    undoRun: "بازگردانی", undoDone: "قرنطینه از مانیفست بازگردانی شد.",
    undoneBadge: "بازگردانی‌شده", browseManifest: "انتخاب فایل مانیفست…",
    cancelDone: "درخواست لغو ثبت شد.",
    toastPaused: "پیشرفت ذخیره شد — می‌توانید کامپیوتر را خاموش کنید و بعداً ادامه دهید.",
    toastResumed: "از نقطه قبلی ادامه داده شد.",
    toastDiscarded: "عملیات متوقف‌شده لغو و پاک شد.",
    resumeBanner: "عملیات ناتمام ذخیره شده است: «{name}» ({pct} انجام شده)",
    resumeBannerQueuedSuffix: "، {n} مورد هم در صف اسکن هستند",
    resumeBannerLabel: "عملیات ناتمام ذخیره‌شده:",
    resumeBannerQueued: "مورد دیگر در صف اسکن:",
    badgePaused: "متوقف‌شده ({pct}%)",
    badgeIncomplete: "اسکن ناتمام ({pct}%)",
    badgeQueued: "در صف #{n}",
    btnResumeScan: "ادامه اسکن ({pct}%)",
    menuRestartScan: "اسکن مجدد از ابتدا",
    verifyShaStarted: "تایید کامل SHA-256 برای این هارد شروع شد.",
    verifyShaDone: "تایید کامل SHA-256 کامل شد و یافته‌های رادار به‌روز شد.",
    mapCopied: "نقشه درختی در کلیپ‌بورد کپی شد.",
    mapTruncatedNotice: "نمایش {shown} خط اول از مجموع {total} خط برای باز شدن فوری (فایل ذخیره‌شده و کپی شامل کل نقشه هستند).",
    showFullMap: "نمایش کل نقشه ({total} خط)",
    showMoreFindings: "نمایش {more} مورد بعدی ({shown} از {total})",
    jobAnalyzeTitle: "تحلیل کل هاردها",
    jobBatchTitle: "اجرای مرحله #{id}",
    jobUndoTitle: "بازگردانی از قرنطینه",
    jobFfprobeTitle: "محاسبه مدت‌زمان ویدیوها",
    shaTaskBadge: "SHA-256",
    aboutP1: "رادار آرشیو ویندوزی متن‌باز، سازمان‌دهنده با کمک هوش مصنوعی و هماهنگ‌کننده چند‌هاردی برای آرشیو ویدیو/رسانه.",
    aboutP2: "شناسه سخت‌افزاری هارد با شماره سریال والیوم ویندوز — هرگز بر اساس حرف درایو.",
    aboutP3: "صفر حذف دائم. تکراری‌ها به _DRIVERADAR_QUARANTINE_ با Undo یک‌کلیکی JSON منتقل می‌شوند.",
    aboutP4: "تایید کامل SHA-256 اجباری برای قرنطینه تکراری و قرنطینه مبدأ MOVE_PROJECT.",
    aboutP5: "سرور محلی HTTP + پنجره بومی دسکتاپ، بدون وابستگی pip، مجوز MIT.",
    footerTagline: "رادار آرشیو ویندوزی محلی · مجوز MIT · بدون نیاز به نصب ابزار جانبی",
    toastScanStarted: "اسکن شروع شد. یک گذر نقشه درختی و ایندکس فایل‌ها را می‌سازد.",
    toastScanDone: "اسکن کامل شد: نقشه درختی، ایندکس SQLite و یافته‌های رادار خودکار به‌روز شد.",
    toastAnalyzeStarted: "در حال تحلیل کل هاردها…",
    toastAnalyzeDone: "تحلیل کل هاردها کامل شد. یافته‌های رادار به‌روز شد.",
    toastBatchStarted: "مرحله شروع شد.",
    toastCsvExported: "CSV در {path} ذخیره شد",
    toastFfprobeStarted: "در حال استخراج مدت‌زمان با ffprobe…",
    toastFfprobeDone: "استخراج مدت‌زمان برای {n} برخورد تمام شد.",
    toastQueueEnqueued: "{n} عملیات در {b} مرحله صف‌بندی شد.",
    toastUndoStarted: "در حال بازگردانی فایل‌ها از مانیفست…",
    toastFolderScanCancelled: "انتخاب پوشه لغو شد.",
    toastRequestFailed: "خطا: {msg}",
    toastConnectedLost: "ارتباط با سرور محلی DriveRadar برقرار نشد.",
    mapTitle: "نقشه درختی — {name}", mapEmpty: "هنوز نقشه درختی برای این درایو ذخیره نشده است.",
    mapLoading: "در حال بارگذاری نقشه درختی…",
    actionQuarantine: "QUARANTINE_DUPLICATES", actionCopyBackup: "COPY_BACKUP",
    actionMoveProject: "MOVE_PROJECT", actionRescueUnique: "RESCUE_UNIQUE",
    ruleNoHardDelete: "no_hard_delete", guardRejected: "توسط قوانین ایمنی سخت‌گیرانه رد شد.",
    applyAutoRefresh: "زنده — بازخوانی خودکار هر ۲ ثانیه",
    dataFolder: "پوشه داده‌ها",
    openDataFolder: "باز کردن پوشه داده‌ها",
    treeMapsFolder: "پوشه نقشه‌های درختی",
    mapSavedTo: "ذخیره شد در:",
    mapReveal: "نمایش در پوشه",
    mapCopy: "کپی نقشه",
    mapSaveAs: "ذخیره در مسیر دلخواه…",
    rename: "تغییر نام",
  }
};

const state = {
  lang: "fa",
  calendar: "shamsi",
  fontSizePx: 14,
  verificationMode: "smart_hybrid",
  smartShaMaxMb: 500,
  settings: null,
  drivesData: null,
  queueData: null,
  status: { busy: false, stage: "", percent: 0, last_error: "", last_action: "", last_result: null },
  findings: null,
  validation: null,
  activeSection: "fleet",
  activeTab: "clusters",
  briefMeta: null,
  briefText: "",
  reportMode: "summary",
  wasBusy: false,
  pollTimer: null,
  connectedLost: false,
  initialized: false,
  lastFleetSig: "",
  openMenuSerial: null,
  shadeOpen: false,
  lastQueueSig: "",
  findingsLimit: 100,
};

function t(key, params = {}) {
  const dict = I18N[state.lang] || I18N.en;
  let s = dict[key] ?? I18N.en[key] ?? key;
  for (const [k, v] of Object.entries(params)) {
    s = s.replace(new RegExp("\\{" + k + "\\}", "g"), String(v ?? ""));
  }
  return s;
}

function localizeError(msg) {
  const raw = String(msg ?? "").trim();
  if (!raw || state.lang !== "fa") return raw;
  const exact = {
    "No suspected trimmed clips or camera collisions to probe.": "هیچ کلیپ تریم‌شده مشکوک یا برخورد نام دوربینی برای بررسی وجود ندارد.",
    "Run Analyze Fleet first to generate radar findings.": "ابتدا «تحلیل کل هاردها» را اجرا کنید تا یافته‌های رادار ساخته شود.",
    "Another operation is already running.": "عملیات دیگری در حال اجرا است. لطفاً تا پایان آن صبر کنید.",
    "Paste DriveRadar Plan JSON or upload a plan file first.": "ابتدا فایل یا متن JSON نقشه اقدام DriveRadar را وارد کنید.",
    "No validated safe actions available. Import an AI plan first.": "هیچ اقدام امن تاییدشده‌ای وجود ندارد. ابتدا یک نقشه هوش مصنوعی وارد کنید.",
    "A drive or folder path is required for scanning.": "برای اسکن، انتخاب یک درایو یا پوشه الزامی است.",
    "Output CSV path is required.": "مسیر ذخیره فایل خروجی CSV مشخص نشده است.",
    "Path not found on this system.": "مسیر موردنظر روی این سیستم پیدا نشد.",
    "Native dialog dispatcher is not available.": "پنجره انتخاب فایل بومی در دسترس نیست.",
    "volume_serial required": "شماره سریال درایو الزامی است.",
    "large_folder_gb must be a positive number": "آستانه حجم پوشه باید یک عدد مثبت باشد.",
    "stall_timeout_sec must be a positive number": "زمان ایمنی توقف باید یک عدد مثبت باشد.",
    "font_size_px must be a number between 12 and 18": "اندازه فونت باید عددی بین ۱۲ تا ۱۸ پیکسل باشد.",
    "smart_sha_max_mb must be a number between 1 and 100000": "آستانه حجم SHA-256 کامل باید عددی بین ۱ تا ۱۰۰۰۰۰ مگابایت باشد.",
    "Cannot delete catalog while this drive is being scanned.": "در حین اسکن این هارد امکان حذف کاتالوگ آن وجود ندارد.",
    "queue item not found or invalid direction": "آیتم صف پیدا نشد یا جهت جابه‌جایی نامعتبر است.",
    "cannot move further in the queue": "جابه‌جایی بیشتر در این جهت ممکن نیست.",
    "Empty AI plan input.": "متن نقشه هوش مصنوعی خالی است.",
    "No valid DriveRadar Plan JSON block found in AI output.": "بلوک معتبر JSON نقشه اقدام DriveRadar در پاسخ هوش مصنوعی پیدا نشد.",
    "display_name is required": "نام نمایشی هارد الزامی است.",
  };
  if (exact[raw]) return exact[raw];
  const low = raw.toLowerCase();
  if (low.includes("ffprobe.exe was not found")) {
    return "فایل ffprobe.exe پیدا نشد. آن را کنار برنامه قرار دهید یا به PATH سیستم اضافه کنید.";
  }
  if (low.includes("no suspected trimmed clips")) {
    return "هیچ کلیپ تریم‌شده مشکوک یا برخورد نام دوربینی برای بررسی وجود ندارد.";
  }
  if (low.includes("run analyze fleet first")) {
    return "ابتدا «تحلیل کل هاردها» را اجرا کنید تا یافته‌های رادار ساخته شود.";
  }
  if (low.includes("another operation is already running")) {
    return "عملیات دیگری در حال اجرا است. لطفاً تا پایان آن صبر کنید.";
  }
  if (low.startsWith("required drive(s) not connected:")) {
    return "هارد(های) موردنیاز متصل نیستند: " + raw.split(":").slice(1).join(":").trim();
  }
  if (low.startsWith("drive disconnected")) {
    return "اتصال هارد قطع شده یا متصل نیست: " + raw.split(":").slice(1).join(":").trim();
  }
  if (low.includes("is already bound to")) {
    return "این شماره سریال قبلاً به نام دیگری ثبت شده است.";
  }
  if (low.includes("unsupported or missing schema_version")) {
    return "نسخه قالب JSON نقشه هوش مصنوعی نامعتبر است (باید schema_version برابر 1.0 باشد).";
  }
  if (low.includes("http 500")) return "خطای داخلی سرور محلی DriveRadar رخ داد.";
  if (low.includes("http 404")) return "مسیر درخواستی در سرور محلی پیدا نشد.";
  return raw;
}

function localizeReason(reason) {
  const raw = String(reason ?? "").trim();
  if (!raw || state.lang !== "fa") return raw;
  if (raw === "byte-identical SHA-256 match; shallower/original path kept as master") {
    return "تطابق دقیق بایت‌به‌بایت SHA-256؛ مسیر اصلی/کوتاه‌تر به‌عنوان نسخه اصلی نگه داشته شد";
  }
  if (raw === "Verified byte-identical SHA-256 match") {
    return "تطابق دقیق بایت‌به‌بایت تاییدشده با SHA-256";
  }
  if (raw === "exact byte size + 3-point quick hash match; shallower/original path kept as master") {
    return "تطابق بایت دقیق + هش سریع ۳ نقطه‌ای؛ مسیر اصلی/کوتاه‌تر به‌عنوان نسخه اصلی نگه داشته شد";
  }
  if (raw === "Verified exact byte size + 3-point 192KB quick hash (large file threshold)") {
    return "تاییدشده با بایت دقیق + هش سریع ۳ نقطه‌ای ۱۹۲ کیلوبایتی (آستانه فایل‌های حجیم)";
  }
  if (raw === "Verified exact byte size + 3-point 192KB quick hash") {
    return "تاییدشده با بایت دقیق + هش سریع ۳ نقطه‌ای ۱۹۲ کیلوبایتی";
  }
  if (raw.startsWith("cleanup folder marker:")) {
    const kw = raw.slice("cleanup folder marker:".length).trim();
    return `نشانگر پوشه پاک‌سازی/کالکت: ${kw}`;
  }
  if (raw.startsWith("master folder marker:")) {
    const kw = raw.slice("master folder marker:".length).trim();
    return `نشانگر پوشه اصلی (Master): ${kw}`;
  }
  return raw;
}

function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function numLtr(value) {
  return `<span class="num-ltr">${esc(value)}</span>`;
}

function ltr(value) {
  return `<span class="ltr">${esc(value)}</span>`;
}

function lri(value) {
  return `\u2066${String(value ?? "")}\u2069`;
}

function fileCountHtml(n) {
  return `${numLtr(n)} ${esc(t("filesWord"))}`;
}

function filesProgressHtml(done, total) {
  return `${numLtr(`${done}/${total}`)} ${esc(t("filesWord"))}`;
}

function opsProgressHtml(done, total) {
  return `${numLtr(`${done}/${total}`)} ${esc(t("opsWord"))}`;
}

function safeNum(n) { return Number.isFinite(Number(n)) ? Number(n) : 0; }

function fmtBytes(n) {
  n = safeNum(n);
  if (n < 1024) return `${Math.round(n)} B`;
  const units = ["KB", "MB", "GB", "TB", "PB"];
  let v = n;
  for (const u of units) {
    v /= 1024;
    if (v < 1024) return `${v.toFixed(u === "KB" || u === "MB" ? 1 : 2)} ${u}`;
  }
  return `${v.toFixed(2)} EB`;
}

function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso).replace("T", " ").slice(0, 19);
  try {
    const useShamsi = state.calendar === "shamsi";
    const loc = state.lang === "fa" ? "fa-IR" : "en-CA";
    const fmt = new Intl.DateTimeFormat(loc + "-u-ca-" + (useShamsi ? "persian" : "gregory"), {
      calendar: useShamsi ? "persian" : "gregory",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    });
    const parts = {};
    for (const p of fmt.formatToParts(d)) {
      if (p.type === "year" || p.type === "month" || p.type === "day") parts[p.type] = p.value;
    }
    if (parts.year && parts.month && parts.day) {
      return `${parts.year}/${parts.month}/${parts.day}`;
    }
    return fmt.format(d);
  } catch (e) {
    return d.toISOString().slice(0, 10);
  }
}

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {} };
  if (opts.body !== undefined) {
    init.method = opts.method || "POST";
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, init);
  let data = {};
  try { data = await res.json(); } catch (e) { data = {}; }
  if (!res.ok || data.error) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

function toast(msg, type = "info", ttl = 4800) {
  const stack = document.getElementById("toastStack");
  if (!stack) return;
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  stack.appendChild(el);
  setTimeout(() => { el.remove(); }, ttl);
}

function toastError(err, ttl = 6000) {
  const raw = err && err.message ? err.message : String(err || "");
  toast(t("toastRequestFailed", { msg: localizeError(raw) }), "error", ttl);
}

/* ---------------------------------------------------------------- drawer */
function openDrawer() {
  document.body.classList.add("sidebar-open");
  const backdrop = document.getElementById("sidebarBackdrop");
  const btn = document.getElementById("drawerToggleBtn");
  if (backdrop) backdrop.hidden = false;
  if (btn) btn.setAttribute("aria-expanded", "true");
}

function closeDrawer() {
  document.body.classList.remove("sidebar-open");
  const backdrop = document.getElementById("sidebarBackdrop");
  const btn = document.getElementById("drawerToggleBtn");
  if (backdrop) backdrop.hidden = true;
  if (btn) btn.setAttribute("aria-expanded", "false");
}

/* ---------------------------------------------------------------- main tabs & topbar */
const SECTION_BY_TAB = {
  fleet: "fleetSection",
  findings: "findingsSection",
  ai: "aiSection",
  queue: "queueSection",
};

const TOPBAR_META = {
  fleet: ["fleetTitle", "fleetSubtitle"],
  findings: ["findingsTitle", "findingsSubtitle"],
  ai: ["aiTitle", "aiSubtitle"],
  queue: ["queueTitle", "queueSubtitle"],
};

function updateTopbarMeta() {
  const [titleKey, subKey] = TOPBAR_META[state.activeSection] || TOPBAR_META.fleet;
  const titleEl = document.getElementById("topbarTitle");
  const subEl = document.getElementById("topbarSubtitle");
  if (titleEl) titleEl.textContent = t(titleKey);
  if (subEl) subEl.textContent = t(subKey);
}

function applyMainTab() {
  Object.entries(SECTION_BY_TAB).forEach(([tab, sectionId]) => {
    const el = document.getElementById(sectionId);
    if (el) el.hidden = tab !== state.activeSection;
  });
  document.querySelectorAll("#mainTabs button[data-main-tab]").forEach(btn => {
    const active = btn.dataset.mainTab === state.activeSection;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
  updateTopbarMeta();
}

/* ---------------------------------------------------------------- font size */
function normalizeFontSize(raw) {
  const val = parseFloat(raw);
  if (!Number.isFinite(val) || val < 12 || val > 18) return 14;
  return val;
}

function applyFontSize(px) {
  const size = normalizeFontSize(px);
  state.fontSizePx = size;
  document.documentElement.style.setProperty("--base-font-size", `${size}px`);
  document.querySelectorAll("#settingsFontSizeSeg button").forEach(b => {
    const bVal = parseFloat(b.dataset.fontSize);
    b.classList.toggle("active", Math.abs(bVal - size) < 0.05);
  });
}

async function setFontSize(px, persistRemote = true) {
  const size = normalizeFontSize(px);
  applyFontSize(size);
  try { localStorage.setItem("driveradar_font_size", String(size)); } catch (e) { }
  if (persistRemote) {
    try {
      state.settings = await api("/api/settings", { method: "POST", body: { font_size_px: size } });
    } catch (e) { }
  }
}

/* ---------------------------------------------------------------- i18n & theme */
function applyStaticI18n() {
  document.documentElement.lang = state.lang;
  document.documentElement.dir = state.lang === "fa" ? "rtl" : "ltr";
  document.querySelectorAll("[data-i18n]").forEach(el => {
    const key = el.getAttribute("data-i18n");
    el.textContent = t(key);
  });
  const refreshBtn = document.getElementById("refreshBtn");
  if (refreshBtn) {
    refreshBtn.title = t("refresh");
    refreshBtn.setAttribute("aria-label", t("refresh"));
  }
  const menuBtn = document.getElementById("menuBtn");
  if (menuBtn) {
    menuBtn.title = t("quickTools");
    menuBtn.setAttribute("aria-label", t("quickTools"));
  }
  const ta = document.getElementById("planText");
  if (ta) ta.placeholder = t("planPlaceholder");
  const nameInput = document.getElementById("registerNameInput");
  if (nameInput) nameInput.placeholder = state.lang === "fa" ? "آرشیو ۰۱" : "Archive 01";
  updateTopbarMeta();
  renderActiveSegs();
}

function renderActiveSegs() {
  document.querySelectorAll("#langSeg button, #settingsLangSeg button").forEach(b => {
    b.classList.toggle("active", b.dataset.lang === state.lang);
  });
  document.querySelectorAll("#calSeg button, #settingsCalSeg button").forEach(b => {
    b.classList.toggle("active", b.dataset.cal === state.calendar);
  });
  document.querySelectorAll("#settingsFontSizeSeg button").forEach(b => {
    const bVal = parseFloat(b.dataset.fontSize);
    b.classList.toggle("active", Math.abs(bVal - state.fontSizePx) < 0.05);
  });
  document.querySelectorAll("#settingsVerificationModeSeg button").forEach(b => {
    b.classList.toggle("active", b.dataset.vmode === state.verificationMode);
  });
  syncSmartShaThresholdVisibility();
}

function syncSmartShaThresholdVisibility() {
  const field = document.getElementById("smartShaThresholdField");
  const input = document.getElementById("settingSmartShaMaxMb");
  const isHybrid = state.verificationMode === "smart_hybrid";
  if (field) field.hidden = !isHybrid;
  if (input) input.disabled = !isHybrid;
}

function applyTheme() {
  const theme = document.documentElement.dataset.theme || "dark";
  const btn = document.getElementById("themeToggleBtn");
  if (btn) {
    btn.innerHTML = iconSvg(theme === "light" ? "moon" : "sun", 17);
    const label = theme === "light" ? t("themeDark") : t("themeLight");
    btn.title = label;
    btn.setAttribute("aria-label", label);
  }
  document.querySelectorAll("#settingsThemeSeg button").forEach(b => {
    b.classList.toggle("active", b.dataset.theme === theme);
  });
}

function persistTheme(theme) {
  try { localStorage.setItem("driveradar_theme", theme); } catch (e) { }
  document.documentElement.dataset.theme = theme;
  applyTheme();
}

function toggleTheme() {
  persistTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light");
}

async function setLanguage(lang) {
  if (state.lang === lang) return;
  closeCardContextMenu();
  state.lang = lang;
  applyStaticI18n();
  applyTheme();
  try {
    state.settings = await api("/api/settings", { method: "POST", body: { language: lang } });
  } catch (e) { }
  renderAll();
}

async function setCalendar(cal) {
  if (state.calendar === cal) return;
  state.calendar = cal;
  try {
    state.settings = await api("/api/settings", { method: "POST", body: { calendar: cal } });
  } catch (e) { }
  applyStaticI18n();
  renderAll();
}

function fmtDuration(sec) {
  const s = Math.max(0, Math.round(safeNum(sec)));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const pad = (n) => String(n).padStart(2, "0");
  if (h > 0) return `${pad(h)}:${pad(m)}:${pad(r)}`;
  return `${pad(m)}:${pad(r)}`;
}

function translateStage(rawStage) {
  const raw = String(rawStage || "").trim();
  if (!raw) return state.lang === "fa" ? "در حال پردازش…" : "Working…";
  if (state.lang !== "fa") return raw;
  const exact = {
    "Indexing files (3-point quick hash)": "در حال فهرست‌برداری و هش سریع فایل‌ها…",
    "Mapping folders": "در حال نقشه‌برداری پوشه‌ها…",
    "Verifying full SHA-256": "در حال تایید کامل SHA-256…",
    "Verifying SHA-256...": "در حال تایید کامل SHA-256…",
    "Preparing...": "در حال آماده‌سازی…",
    "Preparing": "در حال آماده‌سازی…",
    "Building tree map": "در حال ساخت نقشه درختی…",
    "Saving index": "در حال ذخیره ایندکس…",
    "Analyzing fleet": "در حال تحلیل کل هاردها…",
    "Scan complete": "اسکن کامل شد",
    "Radar analysis complete": "تحلیل رادار کامل شد",
    "Expanding operation": "در حال آماده‌سازی عملیات…",
    "Restoring quarantined files": "در حال بازگردانی فایل‌های قرنطینه‌شده…",
  };
  if (exact[raw]) return exact[raw];
  const low = raw.toLowerCase();
  if (low.includes("indexing files") || low.includes("3-point quick hash")) return "در حال فهرست‌برداری و هش سریع فایل‌ها…";
  if (low.includes("mapping folders")) return "در حال نقشه‌برداری پوشه‌ها…";
  if (low.includes("verifying full sha") || low.includes("verifying sha")) return "در حال تایید کامل SHA-256…";
  if (low.includes("preparing")) return "در حال آماده‌سازی…";
  if (low.includes("building tree map")) return "در حال ساخت نقشه درختی…";
  if (low.includes("saving index")) return "در حال ذخیره ایندکس…";
  if (low.includes("analyzing fleet")) return "در حال تحلیل کل هاردها…";
  if (low.includes("scan complete")) return "اسکن کامل شد";
  if (low.includes("radar analysis complete")) return "تحلیل رادار کامل شد";
  if (low.includes("expanding operation")) return "در حال آماده‌سازی عملیات…";
  if (low.includes("restoring quarantined")) return "در حال بازگردانی فایل‌های قرنطینه‌شده…";
  return raw;
}

/* ---------------------------------------------------------------- scan queue popover */
const QUEUE_RING_CIRCUMFERENCE = 2 * Math.PI * 16.5;

function positionScanShade() {
  const shade = document.getElementById("scanQueueShade");
  const btn = document.getElementById("queueBellBtn");
  if (!shade || !btn || shade.hidden) return;
  const rect = btn.getBoundingClientRect();
  const isRtl = document.documentElement.dir === "rtl";
  const margin = 12;
  const shadeW = Math.min(410, window.innerWidth - margin * 2);
  shade.style.width = `${Math.round(shadeW)}px`;

  let left = isRtl ? rect.left : (rect.right - shadeW);
  if (left + shadeW > window.innerWidth - margin) left = window.innerWidth - shadeW - margin;
  if (left < margin) left = margin;

  let top = rect.bottom + 8;
  const maxH = window.innerHeight - top - margin;
  if (maxH < 220) top = Math.max(margin, window.innerHeight - 240);
  shade.style.left = `${Math.round(left)}px`;
  shade.style.top = `${Math.round(top)}px`;
}

function openScanShade() {
  const shade = document.getElementById("scanQueueShade");
  const btn = document.getElementById("queueBellBtn");
  if (!shade || !btn) return;
  closeCardContextMenu();
  const topMenu = document.getElementById("menuPanel");
  if (topMenu) topMenu.hidden = true;
  state.shadeOpen = true;
  shade.hidden = false;
  btn.setAttribute("aria-expanded", "true");
  positionScanShade();
}

function closeScanShade() {
  const shade = document.getElementById("scanQueueShade");
  const btn = document.getElementById("queueBellBtn");
  state.shadeOpen = false;
  if (shade) shade.hidden = true;
  if (btn) btn.setAttribute("aria-expanded", "false");
}

function toggleScanShade() {
  if (state.shadeOpen) closeScanShade();
  else openScanShade();
}

function renderQueuePopover(status) {
  const busy = !!status.busy;
  const pct = Math.max(0, Math.min(100, safeNum(status.percent)));
  const queue = Array.isArray(status.scan_queue) ? status.scan_queue : [];
  const pausedJob = status.paused_job || null;
  const active = status.active_scan || null;
  const activeCount = busy ? 1 : 0;
  const totalBadgeCount = activeCount + queue.length;
  const ringPct = busy ? pct : (pausedJob ? Math.max(0, Math.min(100, safeNum(pausedJob.percent))) : 0);

  const bellBtn = document.getElementById("queueBellBtn");
  const ringFill = document.getElementById("queueRingFill");
  const countBadge = document.getElementById("queueCountBadge");
  if (bellBtn) {
    bellBtn.classList.toggle("is-running", busy);
    bellBtn.classList.toggle("is-paused", !busy && !!pausedJob);
    bellBtn.title = t("shadeTitle") + (totalBadgeCount > 0 ? ` (${totalBadgeCount})` : "");
    bellBtn.setAttribute("aria-label", bellBtn.title);
  }
  if (ringFill) {
    const offset = (busy || pausedJob)
      ? QUEUE_RING_CIRCUMFERENCE * (1 - ringPct / 100)
      : QUEUE_RING_CIRCUMFERENCE;
    ringFill.style.strokeDasharray = `${QUEUE_RING_CIRCUMFERENCE.toFixed(2)}`;
    ringFill.style.strokeDashoffset = `${offset.toFixed(2)}`;
  }
  if (countBadge) {
    if (totalBadgeCount > 0) {
      countBadge.textContent = String(totalBadgeCount);
      countBadge.classList.remove("is-paused-only");
      countBadge.hidden = false;
    } else if (pausedJob) {
      countBadge.innerHTML = iconSvg("pause", 9);
      countBadge.classList.add("is-paused-only");
      countBadge.hidden = false;
    } else {
      countBadge.hidden = true;
    }
  }

  const etaBadge = document.getElementById("shadeQueueTotalBadge");
  const totalRem = safeNum(status.queue_total_remaining_sec);
  if (etaBadge) {
    if ((busy || queue.length > 0) && totalRem > 0) {
      etaBadge.textContent = t("shadeEtaBadge", { eta: fmtDuration(totalRem) });
      etaBadge.hidden = false;
    } else {
      etaBadge.hidden = true;
    }
  }

  const activeCard = document.getElementById("shadeActiveCard");
  const driveNameEl = document.getElementById("shadeDriveName");
  const driveLetterEl = document.getElementById("shadeDriveLetter");
  const pctEl = document.getElementById("shadePct");
  const stageEl = document.getElementById("shadeStage");
  const detailEl = document.getElementById("shadeDetail");
  const fillEl = document.getElementById("shadeProgressFill");
  const metricsRow = document.getElementById("shadeMetricsRow");
  const elapsedEl = document.getElementById("shadeElapsed");
  const remainingEl = document.getElementById("shadeRemaining");
  const timeoutRow = document.getElementById("shadeTimeoutRow");
  const timeoutEl = document.getElementById("shadeTimeout");
  const activeActions = document.getElementById("shadeActiveActions");
  const pausedActions = document.getElementById("shadePausedActions");

  if (activeCard) {
    if (busy) {
      activeCard.hidden = false;
      activeCard.classList.remove("is-paused");
      const curJob = status.current_job || {};
      const jobType = String((active && active.task_type) || curJob.job_type || status.last_action || "scan");
      const rawName = (active && active.display_name) ? String(active.display_name).trim() : "";
      const rawSerial = (active && active.volume_serial) ? String(active.volume_serial).trim() : "";
      let fallbackJobTitle = "";
      if (jobType === "analyze") fallbackJobTitle = t("jobAnalyzeTitle");
      else if (jobType === "undo") fallbackJobTitle = t("jobUndoTitle");
      else if (jobType === "ffprobe") fallbackJobTitle = t("jobFfprobeTitle");
      else if (jobType === "batch" || jobType.startsWith("batch:")) {
        const bid = curJob.batch_id || jobType.split(":")[1] || "";
        fallbackJobTitle = t("jobBatchTitle", { id: bid });
      }
      const resolvedName = rawName || (rawSerial ? serialDisplayName(rawSerial) : "") || fallbackJobTitle || translateStage(status.stage);
      const rawLetter = active && active.letter ? String(active.letter).replace(/\\+$/, "").trim().toUpperCase() : "";
      const letterFmt = rawLetter ? (rawLetter.endsWith(":") ? rawLetter : `${rawLetter}:`) : "";

      if (driveNameEl) driveNameEl.textContent = resolvedName;
      if (driveLetterEl) {
        driveLetterEl.textContent = letterFmt;
        driveLetterEl.hidden = !letterFmt;
      }
      if (pctEl) pctEl.textContent = `${pct.toFixed(1)}%`;
      if (stageEl) stageEl.textContent = translateStage(status.stage);
      if (detailEl) {
        const dText = status.detail ? String(status.detail) : "";
        detailEl.textContent = dText;
        detailEl.title = dText;
        detailEl.hidden = !dText;
      }
      if (fillEl) {
        fillEl.style.width = `${pct}%`;
        fillEl.classList.remove("warn");
      }
      if (metricsRow) metricsRow.hidden = false;
      const elapsedSec = active && active.elapsed_sec != null
        ? safeNum(active.elapsed_sec)
        : (status.job_elapsed_sec != null
          ? safeNum(status.job_elapsed_sec)
          : (active && active.started_at ? Math.max(0, Date.now() / 1000 - safeNum(active.started_at)) : 0));
      if (elapsedEl) elapsedEl.textContent = fmtDuration(elapsedSec);
      const remSec = status.active_remaining_sec != null
        ? status.active_remaining_sec
        : (active && active.remaining_sec != null ? active.remaining_sec : null);
      if (remainingEl) remainingEl.textContent = remSec != null ? `~${fmtDuration(remSec)}` : "—";

      const maxSec = status.adaptive_max_sec != null
        ? status.adaptive_max_sec
        : (active && active.adaptive_max_sec != null ? active.adaptive_max_sec : null);
      if (timeoutRow) timeoutRow.hidden = maxSec == null;
      if (timeoutEl) timeoutEl.textContent = maxSec != null ? fmtDuration(maxSec) : "—";

      const pauseBtnEl = document.getElementById("pauseBtn");
      const canPause = jobType === "scan" || jobType === "analyze" || jobType === "verify_sha" || jobType.startsWith("scan:") || jobType.startsWith("verify_sha:");
      if (pauseBtnEl) pauseBtnEl.hidden = !canPause;
      if (activeActions) {
        activeActions.hidden = false;
        activeActions.style.gridTemplateColumns = canPause ? "1fr 1fr" : "1fr";
      }
      if (pausedActions) pausedActions.hidden = true;
    } else if (pausedJob) {
      activeCard.hidden = false;
      activeCard.classList.add("is-paused");
      const pName = String(pausedJob.display_name || pausedJob.volume_serial || t("localDisk"));
      const pLetterRaw = String(pausedJob.letter || "").replace(/\\+$/, "").trim().toUpperCase();
      const pLetterFmt = pLetterRaw ? (pLetterRaw.endsWith(":") ? pLetterRaw : `${pLetterRaw}:`) : "";
      const pPct = Math.max(0, Math.min(100, safeNum(pausedJob.percent)));

      if (driveNameEl) driveNameEl.textContent = pName;
      if (driveLetterEl) {
        driveLetterEl.textContent = pLetterFmt;
        driveLetterEl.hidden = !pLetterFmt;
      }
      if (pctEl) pctEl.textContent = `${pPct.toFixed(1)}%`;
      if (stageEl) stageEl.textContent = t("pausedReadyStage");
      if (detailEl) { detailEl.textContent = ""; detailEl.hidden = true; }
      if (fillEl) {
        fillEl.style.width = `${pPct}%`;
        fillEl.classList.add("warn");
      }
      if (metricsRow) metricsRow.hidden = true;
      if (timeoutRow) timeoutRow.hidden = true;
      if (activeActions) activeActions.hidden = true;
      if (pausedActions) pausedActions.hidden = false;
    } else {
      activeCard.hidden = true;
      activeCard.classList.remove("is-paused");
    }
  }

  const qCountEl = document.getElementById("shadeQueueCount");
  const qListEl = document.getElementById("shadeQueueList");
  const emptyEl = document.getElementById("shadeEmptyState");
  const clearBtn = document.getElementById("shadeClearBtn");

  if (qCountEl) qCountEl.textContent = String(queue.length);
  if (clearBtn) clearBtn.disabled = queue.length === 0;
  if (emptyEl) emptyEl.hidden = queue.length > 0;

  if (qListEl) {
    const qSig = JSON.stringify({
      lang: state.lang,
      items: queue.map(q => [q.id, q.volume_serial, q.display_name, q.letter, q.task_type, q.estimated_sec, q.estimated_fmt]),
    });
    if (qSig !== state.lastQueueSig) {
      state.lastQueueSig = qSig;
      qListEl.innerHTML = queue.map((q, idx) => {
        const name = q.display_name || serialDisplayName(q.volume_serial || "") || t("localDisk");
        const rawL = String(q.letter || "").replace(/\\+$/, "").trim().toUpperCase();
        const lFmt = rawL ? (rawL.endsWith(":") ? rawL : `${rawL}:`) : "";
        const isVerifyTask = q.task_type === "verify_sha";
        const etaText = isVerifyTask
          ? ""
          : (q.estimated_sec != null ? `~${fmtDuration(q.estimated_sec)}` : (q.estimated_fmt ? `~${q.estimated_fmt}` : "—"));
        const upDis = idx === 0 ? "disabled" : "";
        const downDis = idx === queue.length - 1 ? "disabled" : "";
        return `<div class="shade-queue-row" data-qid="${esc(q.id)}">
          <span class="shade-queue-idx num-ltr">${idx + 1}</span>
          <div class="shade-queue-info">
            <span class="shade-queue-name" title="${esc(name)}">${esc(name)}</span>
            ${lFmt ? `<span class="drive-letter-pill num-ltr">${esc(lFmt)}</span>` : ""}
            ${isVerifyTask ? `<span class="badge dim num-ltr">${esc(t("shaTaskBadge"))}</span>` : ""}
          </div>
          ${etaText ? `<span class="shade-queue-eta num-ltr">${esc(etaText)}</span>` : ""}
          <div class="shade-queue-actions">
            <button type="button" class="shade-icon-btn" data-qaction="up" data-qid="${esc(q.id)}" title="${esc(t("queueMoveUp"))}" ${upDis}>${iconSvg("chevronUp", 13)}</button>
            <button type="button" class="shade-icon-btn" data-qaction="down" data-qid="${esc(q.id)}" title="${esc(t("queueMoveDown"))}" ${downDis}>${iconSvg("chevronDown", 13)}</button>
            <button type="button" class="shade-icon-btn danger" data-qaction="remove" data-qid="${esc(q.id)}" title="${esc(t("queueItemRemove"))}">${iconSvg("close", 13)}</button>
          </div>
        </div>`;
      }).join("");
    }
  }

  if (state.shadeOpen) positionScanShade();
}

/* ---------------------------------------------------------------- busy */
function applyBusy(status) {
  const busy = !!status.busy;
  const gp = document.getElementById("globalProgress");
  if (gp) {
    gp.hidden = !busy;
    if (busy) {
      const fill = document.getElementById("globalProgressFill");
      if (fill) fill.style.width = `${Math.max(0, Math.min(100, safeNum(status.percent)))}%`;
    }
  }
  renderQueuePopover(status);
  if (state.wasBusy && !busy) {
    if (status.last_error) {
      toast(localizeError(status.last_error), "error", 6500);
    } else {
      const action = status.last_action || "";
      if (action.startsWith("scan:")) {
        toast(t("toastScanDone"), "info");
      } else if (action.startsWith("verify_sha:")) {
        toast(t("verifyShaDone"), "info");
      } else if (action === "analyze") {
        toast(t("toastAnalyzeDone"), "info");
      } else if (action.startsWith("batch:")) {
        const res = status.last_result || {};
        if (res.status === "completed") toast(t("batchCompleted"), "info");
        else if (res.status === "paused") toast(t("pausedHint"), "warn", 6500);
        else if (res.status === "failed") toast(localizeError(res.error || t("statusFailed")), "error", 6500);
      } else if (action === "undo") {
        toast(t("undoDone"), "info");
      } else if (action === "ffprobe" && status.last_result) {
        toast(t("toastFfprobeDone", { n: status.last_result.probed ?? 0 }), "info");
      }
    }
    refreshAfterJob();
  }
  state.wasBusy = busy;
  state.status = status;
}

async function refreshAfterJob() {
  await loadFindings();
  await poll();
  const undoModal = document.getElementById("undoModal");
  if (undoModal && !undoModal.hidden) loadUndoList();
}

/* ---------------------------------------------------------------- drive naming & floating menu */
function getDriveSerialShort(c) {
  return c.serial_short || (c.volume_serial ? c.volume_serial.slice(0, 4) + "-" + c.volume_serial.slice(4, 8) : "—");
}

function isRawSerialValue(name, serial, serialShort) {
  const n = String(name || "").trim();
  if (!n) return true;
  const nu = n.toUpperCase();
  const su = String(serial || "").trim().toUpperCase();
  const ssu = String(serialShort || "").trim().toUpperCase();
  if (su && nu === su) return true;
  if (ssu && ssu !== "—" && nu === ssu) return true;
  if (su && nu.replace(/-/g, "") === su.replace(/-/g, "")) return true;
  return false;
}

function getDriveCustomName(c) {
  const serialShort = getDriveSerialShort(c);
  const dn = String(c.display_name || "").trim();
  if (dn && !isRawSerialValue(dn, c.volume_serial, serialShort)) return dn;
  const lbl = String(c.label || "").trim();
  if (lbl && !isRawSerialValue(lbl, c.volume_serial, serialShort)) return lbl;
  return "";
}

function getDriveBaseName(c) {
  return getDriveCustomName(c) || t("localDisk");
}

function formatDriveLetter(c) {
  const raw = String(c.letter || "").replace(/\\+$/, "").trim().toUpperCase();
  if (!raw) return "";
  return raw.endsWith(":") ? raw : `${raw}:`;
}

function getDriveTitleText(c) {
  const baseName = getDriveBaseName(c);
  if (c.online && !c.pending_registration) {
    const letter = formatDriveLetter(c);
    if (letter) return `${baseName} (${letter})`;
  }
  return baseName;
}

function closeCardContextMenu() {
  const menu = document.getElementById("cardContextMenu");
  if (menu) {
    menu.hidden = true;
    menu.innerHTML = "";
  }
  document.querySelectorAll('.card-menu-btn[aria-expanded="true"]').forEach(b => {
    b.setAttribute("aria-expanded", "false");
  });
  state.openMenuSerial = null;
}

function positionCardContextMenu(menu, btn) {
  const rect = btn.getBoundingClientRect();
  const isRtl = document.documentElement.dir === "rtl";
  const margin = 8;
  const menuW = menu.offsetWidth || 224;
  const menuH = menu.offsetHeight || 160;

  let left = isRtl ? rect.left : (rect.right - menuW);
  if (left + menuW > window.innerWidth - margin) left = window.innerWidth - menuW - margin;
  if (left < margin) left = margin;

  let top = rect.bottom + 6;
  if (top + menuH > window.innerHeight - margin) {
    const above = rect.top - menuH - 6;
    top = above >= margin ? above : Math.max(margin, window.innerHeight - menuH - margin);
  }
  menu.style.left = `${Math.round(left)}px`;
  menu.style.top = `${Math.round(top)}px`;
}

function openCardContextMenu(btn, serial) {
  const menu = document.getElementById("cardContextMenu");
  if (!menu) return;
  const key = String(serial || "");
  if (!menu.hidden && state.openMenuSerial === key) {
    closeCardContextMenu();
    return;
  }
  closeCardContextMenu();
  const topMenu = document.getElementById("menuPanel");
  if (topMenu) topMenu.hidden = true;

  const cards = (state.drivesData && state.drivesData.drives) || [];
  const c = cards.find(d => String(d.volume_serial || "") === key);
  if (!c) return;

  const isPending = !!c.pending_registration;
  const skipAuto = Number(c.skip_auto_sha || 0) === 1;
  const customName = getDriveCustomName(c);
  const titleText = getDriveTitleText(c);
  const items = [];

  if (!isPending) {
    if (c.online && (c.scan_state === "paused" || c.scan_state === "incomplete")) {
      items.push(
        `<button type="button" class="card-menu-item" role="menuitem" data-action="restart-scan" data-serial="${esc(c.volume_serial)}"><span class="menu-ico">${iconSvg("radar", 15)}</span><span>${esc(t("menuRestartScan"))}</span></button>`
      );
    }
    items.push(
      `<button type="button" class="card-menu-item" role="menuitem" data-action="verify-sha" data-serial="${esc(c.volume_serial)}"><span class="menu-ico">${iconSvg("shield", 15)}</span><span>${esc(t("menuVerifySha"))}</span></button>`,
      `<button type="button" class="card-menu-item" role="menuitem" data-action="toggle-auto-sha" data-serial="${esc(c.volume_serial)}" data-skip="${skipAuto ? 1 : 0}"><span class="menu-ico">${iconSvg(skipAuto ? "play" : "pause", 15)}</span><span>${esc(skipAuto ? t("toggleAutoShaOn") : t("toggleAutoShaOff"))}</span></button>`,
      `<button type="button" class="card-menu-item" role="menuitem" data-action="rename" data-serial="${esc(c.volume_serial)}" data-name="${esc(customName)}"><span class="menu-ico">${iconSvg("edit", 15)}</span><span>${esc(t("menuRename"))}</span></button>`
    );
    if (c.has_tree_map) {
      items.push(
        `<button type="button" class="card-menu-item" role="menuitem" data-action="map" data-serial="${esc(c.volume_serial)}" data-name="${esc(titleText)}"><span class="menu-ico">${iconSvg("tree", 15)}</span><span>${esc(t("menuViewMap"))}</span></button>`
      );
    }
    if (c.db_path || c.indexed) {
      items.push(`<div class="card-menu-divider" role="separator"></div>`);
      if (c.db_path) {
        items.push(
          `<button type="button" class="card-menu-item" role="menuitem" data-action="reveal-catalog" data-path="${esc(c.db_path)}"><span class="menu-ico">${iconSvg("folder", 15)}</span><span>${esc(t("menuRevealCatalog"))}</span></button>`
        );
      }
      items.push(
        `<button type="button" class="card-menu-item danger" role="menuitem" data-action="delete-catalog" data-serial="${esc(c.volume_serial)}" data-name="${esc(titleText)}" data-file="${esc(c.db_filename || "")}"><span class="menu-ico">${iconSvg("trash", 15)}</span><span>${esc(t("menuDeleteCatalog"))}</span></button>`
      );
    }
  } else {
    items.push(
      `<button type="button" class="card-menu-item" role="menuitem" data-action="bind-pending" data-name="${esc(c.display_name || "")}"><span class="menu-ico">${iconSvg("link", 15)}</span><span>${esc(t("bindDrive"))}</span></button>`
    );
  }

  menu.innerHTML = items.join("");
  menu.hidden = false;
  btn.setAttribute("aria-expanded", "true");
  state.openMenuSerial = key;
  positionCardContextMenu(menu, btn);
}

/* ---------------------------------------------------------------- summary card */
function updateSummaryCard() {
  const data = state.drivesData || {};
  const cards = data.drives || [];
  const connected = cards.filter(c => c.online && !c.pending_registration);
  const totalBytes = connected.reduce((sum, c) => sum + safeNum(c.total_bytes), 0);
  const totalFiles = cards.reduce((sum, c) => sum + safeNum(c.file_count), 0);
  const stats = (state.findings && state.findings.stats) || {};
  const reclaimFmt = stats.reclaimable_fmt || "0 B";

  const capEl = document.getElementById("summaryTotalCap");
  const filesEl = document.getElementById("summaryScannedFiles");
  const recEl = document.getElementById("summaryReclaimable");
  if (capEl) capEl.textContent = fmtBytes(totalBytes);
  if (filesEl) filesEl.textContent = Number(stats.file_count ?? totalFiles).toLocaleString();
  if (recEl) recEl.textContent = reclaimFmt;
}

/* ---------------------------------------------------------------- fleet */
function barSeverityClass(pct) {
  if (pct > 93) return "danger";
  if (pct > 85) return "warn";
  return "";
}

function renderFleet() {
  const data = state.drivesData;
  if (!data) return;
  const fp = data.fleet_progress || { total: 0, mapped: 0, scanned: 0, mapped_label: "0/0", mapped_pct: 0 };
  const connectedLen = (data.connected_serials || []).length;
  const cards = data.drives || [];
  const scannedCount = safeNum(fp.scanned) || cards.filter(d => d.indexed).length;

  const pill = document.getElementById("fleetProgressPill");
  if (pill) pill.textContent = t("mappedPill", { mapped: fp.mapped, total: fp.total });
  const text = document.getElementById("fleetProgressText");
  if (text) {
    if (connectedLen > 0 && (safeNum(fp.mapped) === 0 || scannedCount === 0)) {
      text.textContent = t("fleetConnectedNotScanned", { n: connectedLen });
    } else if (!fp.total) {
      text.textContent = t("fleetNoRegistered");
    } else {
      text.textContent = t("mappedDrives", { mapped: fp.mapped, total: fp.total });
    }
  }
  const connEl = document.getElementById("connectedCount");
  if (connEl) connEl.textContent = t("connectedCount", { n: connectedLen });
  const barEl = document.getElementById("fleetProgressBar");
  if (barEl) barEl.style.width = `${Math.max(0, Math.min(100, fp.mapped_pct || 0))}%`;

  const pendingNames = fp.pending_names || [];
  const offlineNames = fp.offline_mapped_names || [];
  const hints = [];
  if (pendingNames.length) hints.push(t("fleetPendingNames", { names: pendingNames.join("، ") }));
  if (offlineNames.length) hints.push(t("fleetOfflineNames", { names: offlineNames.join("، ") }));
  if (!hints.length && fp.total) hints.push(t("fleetAllMapped"));
  const hintEl = document.getElementById("fleetPendingNames");
  if (hintEl) hintEl.textContent = hints.join(" · ");

  updateSummaryCard();

  const container = document.getElementById("driveCards");
  const navBadge = document.getElementById("navFleetBadge");
  if (navBadge) navBadge.textContent = String(cards.filter(c => c.online && !c.pending_registration).length);

  const scanQueue = (state.status && Array.isArray(state.status.scan_queue)) ? state.status.scan_queue : [];
  const queuePosBySerial = new Map();
  scanQueue.forEach((q, idx) => {
    const qs = String(q.volume_serial || "").toUpperCase();
    if (qs && q.task_type !== "verify_sha" && !queuePosBySerial.has(qs)) {
      queuePosBySerial.set(qs, { pos: idx + 1, eta: q.estimated_sec != null ? fmtDuration(q.estimated_sec) : (q.estimated_fmt || "—") });
    }
  });

  const fleetSig = JSON.stringify({
    lang: state.lang,
    cal: state.calendar,
    q: Array.from(queuePosBySerial.entries()),
    cards: cards.map(c => [
      c.volume_serial || "",
      c.display_name || "",
      c.label || "",
      c.letter || "",
      !!c.online,
      !!c.pending_registration,
      !!c.indexed,
      !!c.scanning,
      c.scan_state || "",
      c.paused_pct || 0,
      Number(c.skip_auto_sha || 0),
      c.used_bytes || 0,
      c.free_bytes || 0,
      c.total_bytes || 0,
      c.used_pct || 0,
      c.last_scan_at || "",
      c.file_count || 0,
      c.total_indexed_bytes || 0,
      c.quick_hashed_count || 0,
      c.full_sha_count || 0,
      !!c.has_tree_map,
      c.db_size_bytes || 0,
      c.db_filename || "",
    ]),
  });
  if (fleetSig === state.lastFleetSig) return;
  state.lastFleetSig = fleetSig;

  if (!cards.length) {
    container.innerHTML = `<div class="empty-state">${esc(t("fleetNoRegistered"))}</div>`;
    return;
  }
  container.innerHTML = cards.map(c => {
    const isPending = !!c.pending_registration;
    const classes = ["drive-card"];
    classes.push(isPending ? "pending" : (c.online ? "online" : "offline"));
    const isPaused = !c.scanning && c.scan_state === "paused";
    const isIncomplete = !c.scanning && (c.scan_state === "incomplete" || c.scan_state === "in_progress");
    const qInfo = !isPending && c.volume_serial ? queuePosBySerial.get(String(c.volume_serial).toUpperCase()) : null;
    if (c.scanning) classes.push("scanning");
    if (isPaused || isIncomplete) classes.push("paused");

    const badges = [];
    if (isPending) badges.push(`<span class="badge pending">${esc(t("badgePending"))}</span>`);
    else if (c.online) badges.push(`<span class="badge online"><span class="status-dot"></span>${esc(t("badgeOnline"))}</span>`);
    else badges.push(`<span class="badge offline"><span class="status-dot"></span>${esc(t("badgeOffline"))}</span>`);
    if (c.scanning) badges.push(`<span class="badge warn">${esc(t("badgeScanning"))}</span>`);
    else if (qInfo) badges.push(`<span class="badge pending num-ltr">${esc(t("badgeQueued", { n: qInfo.pos }))}</span>`);
    else if (isPaused) {
      const pausedPctText = safeNum(c.paused_pct).toFixed(1);
      badges.push(`<span class="badge-paused num-ltr">${esc(t("badgePaused", { pct: pausedPctText }))}</span>`);
    } else if (isIncomplete) {
      const incPctText = safeNum(c.paused_pct).toFixed(1);
      badges.push(`<span class="badge-paused num-ltr">${esc(t("badgeIncomplete", { pct: incPctText }))}</span>`);
    } else if (c.indexed) {
      badges.push(`<span class="badge dim">${esc(t("badgeIndexed"))}</span>`);
    }
    if (Number(c.skip_auto_sha || 0) === 1) badges.push(`<span class="badge sha-auto-off">${esc(t("shaAutoOff"))}</span>`);

    const serialShort = getDriveSerialShort(c);
    const baseName = getDriveBaseName(c);
    const letterPill = (!isPending && c.online) ? formatDriveLetter(c) : "";
    const titleText = getDriveTitleText(c);

    let body = "";
    if (isPending) {
      body = `<div class="drive-meta-grid">
          <div class="drive-meta-item"><span>${esc(t("lastScan"))}</span><strong>—</strong></div>
          <div class="drive-meta-item"><span>${esc(t("serial"))}</span><strong>—</strong></div>
        </div>
        <div class="finding-note">${esc(t("pendingBindHint"))}</div>`;
    } else {
      const pct = Math.max(0, Math.min(100, safeNum(c.used_pct)));
      const usedFmt = c.used_fmt || fmtBytes(c.used_bytes);
      const freeFmt = c.free_fmt || fmtBytes(c.free_bytes);
      const totalFmt = c.total_fmt || fmtBytes(c.total_bytes);
      const indexedFmt = c.total_indexed_fmt || fmtBytes(c.total_indexed_bytes);
      const scanText = c.last_scan_at ? numLtr(formatDate(c.last_scan_at)) : esc(t("neverScanned"));
      body = `
        <div class="cap-block">
          <div class="cap-row"><span>${esc(t("used"))} ${numLtr(usedFmt)}</span><span>${esc(t("free"))} ${numLtr(freeFmt)}</span></div>
          <div class="bar"><div class="bar-fill ${barSeverityClass(pct)}" style="width:${pct}%"></div></div>
          <div class="cap-row"><span>${esc(t("total"))} ${numLtr(totalFmt)}</span>${numLtr(`${pct.toFixed(1)}%`)}</div>
        </div>
        <div class="drive-meta-grid">
          <div class="drive-meta-item"><span>${esc(t("lastScan"))}</span><strong>${scanText}</strong></div>
          <div class="drive-meta-item"><span>${esc(t("files"))}</span><strong>${numLtr(Number(c.file_count || 0).toLocaleString())}</strong></div>
          <div class="drive-meta-item"><span>${esc(t("indexed"))}</span><strong>${numLtr(indexedFmt)}</strong></div>
          <div class="drive-meta-item"><span>${esc(t("quickHashes"))}</span><strong>${numLtr(Number(c.quick_hashed_count || 0).toLocaleString())}</strong></div>
          <div class="drive-meta-item"><span>${esc(t("fullHashes"))}</span><strong>${numLtr(Number(c.full_sha_count || 0).toLocaleString())}</strong></div>
          <div class="drive-meta-item"><span>${esc(t("serial"))}</span><strong class="mono">${ltr(serialShort)}</strong></div>
          ${c.indexed ? `<div class="drive-meta-item"><span>${esc(t("catalogSize"))}</span><strong>${numLtr(c.db_size_fmt || fmtBytes(c.db_size_bytes || 0))}</strong></div>` : ""}
        </div>`;
    }

    const actions = [];
    if (isPending) {
      actions.push(`<button type="button" class="btn accent small" data-action="bind-pending" data-name="${esc(c.display_name)}">${iconSvg("link", 14)}<span>${esc(t("bindDrive"))}</span></button>`);
    } else {
      if (c.online) {
        if (qInfo && !c.scanning) {
          actions.push(`<button type="button" class="btn ghost small" data-action="open-queue">${iconSvg("clock", 14)}<span>${esc(t("queuedBtn", { n: qInfo.pos, eta: qInfo.eta }))}</span></button>`);
        } else if (isPaused || isIncomplete) {
          const pausedPctText = safeNum(c.paused_pct).toFixed(1);
          actions.push(`<button type="button" class="btn accent small" data-action="resume-scan" data-serial="${esc(c.volume_serial)}">${iconSvg("play", 14)}<span>${esc(t("btnResumeScan", { pct: pausedPctText }))}</span></button>`);
        } else {
          actions.push(`<button type="button" class="btn ${c.indexed ? "ghost" : "accent"} small" data-action="scan" data-serial="${esc(c.volume_serial)}" ${c.scanning ? "disabled" : ""}>${iconSvg("radar", 14)}<span>${esc(c.scanning ? t("scanning") : (c.indexed ? t("rescanDrive") : t("scanDrive")))}</span></button>`);
        }
      } else if (c.indexed) {
        actions.push(`<button type="button" class="btn ghost small" disabled>${esc(t("plugInToScan"))}</button>`);
      }
      if (c.has_tree_map) {
        actions.push(`<button type="button" class="btn ghost small" data-action="map" data-serial="${esc(c.volume_serial)}" data-name="${esc(titleText)}">${iconSvg("tree", 14)}<span>${esc(t("viewMap"))}</span></button>`);
      }
    }
    const serialMeta = isPending ? esc(t("badgePending")) : ltr(`SN: ${serialShort}`);
    const isMenuOpen = state.openMenuSerial !== null && state.openMenuSerial === String(c.volume_serial || "");
    const menuBtnHtml = !isPending
      ? `<button type="button" class="card-menu-btn" data-menu-serial="${esc(c.volume_serial)}" aria-label="${esc(t("cardMenu"))}" aria-haspopup="menu" aria-expanded="${isMenuOpen ? "true" : "false"}">${iconSvg("moreV", 16)}</button>`
      : "";

    return `<div class="${classes.join(" ")}" data-serial="${esc(c.volume_serial)}">
      <div class="drive-card-head">
        <div class="drive-head-row1">
          <div class="drive-title-group">
            <span class="drive-icon-chip">${iconSvg("drive", 16)}</span>
            <span class="drive-title-text" title="${esc(titleText)}">${esc(baseName)}</span>
            ${letterPill ? `<span class="drive-letter-pill num-ltr">${esc(letterPill)}</span>` : ""}
          </div>
          ${menuBtnHtml}
        </div>
        <div class="drive-head-row2">
          <div class="drive-serial">${serialMeta}</div>
          <div class="drive-badges">${badges.join("")}</div>
        </div>
      </div>
      ${body}
      <div class="drive-actions">${actions.join("")}</div>
    </div>`;
  }).join("");
}

async function handleDriveAction(action, el) {
  const serial = el.dataset.serial || "";
  if (action === "scan" || action === "restart-scan") {
    try {
      await api("/api/scan/start", { body: { volume_serial: serial, resume: false } });
      toast(t("toastScanStarted"), "info");
      await poll();
    } catch (e) { toastError(e); }
  } else if (action === "resume-scan") {
    try {
      const res = await api("/api/resume", { method: "POST", body: { volume_serial: serial } });
      if (res && res.resumed) toast(t("toastResumed"), "info");
      else {
        await api("/api/scan/start", { body: { volume_serial: serial, resume: true } });
        toast(t("toastResumed"), "info");
      }
      await poll();
    } catch (e) { toastError(e); }
  } else if (action === "open-queue") {
    openScanShade();
  } else if (action === "map") {
    await openMapModal(serial, el.dataset.name || serial);
  } else if (action === "rename") {
    openRegisterModal(el.dataset.name || "", serial);
  } else if (action === "verify-sha") {
    try {
      const res = await api("/api/verify-sha/start", { method: "POST", body: { volume_serial: serial } });
      toast(res.queued ? t("verifyShaBusy") : t("verifyShaStarted"), "info");
      await poll();
    } catch (e) { toastError(e); }
  } else if (action === "toggle-auto-sha") {
    const skip = el.dataset.skip === "1";
    try {
      await api("/api/drives/toggle-auto-sha", { method: "POST", body: { volume_serial: serial, skip_auto_sha: !skip } });
      toast(!skip ? t("toggleAutoShaOff") : t("toggleAutoShaOn"), "info");
      await poll();
    } catch (e) { toastError(e); }
  } else if (action === "reveal-catalog") {
    const p = el.dataset.path || "";
    if (!p) return;
    try { await api("/api/open-explorer", { body: { path: p } }); }
    catch (e) { toastError(e); }
  } else if (action === "delete-catalog") {
    await confirmAndDeleteCatalog(serial, el.dataset.name || serial, el.dataset.file || "");
  } else if (action === "bind-pending") {
    openRegisterModal(el.dataset.name || "", "");
  }
}

async function confirmAndDeleteCatalog(serial, name, filename) {
  if (!serial) return;
  const msg = t("confirmDeleteCatalog", { name: name || serial, file: filename || `${serial}.db` });
  if (!window.confirm(msg)) return;
  try {
    await api("/api/drives/delete-catalog", { method: "POST", body: { volume_serial: serial } });
    toast(t("toastCatalogDeleted", { name: name || serial }), "info");
    await loadFindings();
    await poll();
    const settingsModal = document.getElementById("settingsModal");
    if (settingsModal && !settingsModal.hidden) await loadDbStats();
  } catch (e) { toastError(e); }
}

/* ---------------------------------------------------------------- findings */
async function loadFindings() {
  try {
    const data = await api("/api/findings");
    state.findings = data;
    if (data.ai_validation) state.validation = data.ai_validation;
    if (!state.briefMeta && data.last_brief_dir) {
      state.briefMeta = {
        dir: data.last_brief_dir || "",
        main_file: data.last_brief_main_file || "",
        files: data.last_brief_files || [],
        total_bytes: (data.last_brief_files || []).reduce((s, f) => s + (f.size_bytes || 0), 0),
        total_size_fmt: "",
        mode: "summary",
      };
      renderBriefMeta();
    }
    updateSummaryCard();
    renderFindings();
    renderPlanResult();
  } catch (e) { }
}

function statCard(label, valueHtml, cls = "", subHtml = "") {
  return `<div class="stat-card">
    <div class="stat-label">${esc(label)}</div>
    <div class="stat-value ${cls}">${valueHtml}</div>
    ${subHtml ? `<div class="stat-sub">${subHtml}</div>` : ""}
  </div>`;
}

function categoryLabel(cat) {
  const map = {
    camera_collision: "categoryCamera",
    premiere_trim_suspect: "categoryTrim",
    suspected_trim: "categorySuspectedTrim",
    same_name_diff_content: "categorySameName",
  };
  return t(map[cat] || "categorySameName");
}

function renderFindings() {
  const f = state.findings;
  if (!f) return;
  const stats = f.stats || {};
  const navBadge = document.getElementById("navFindingsBadge");
  if (navBadge) navBadge.textContent = String(stats.duplicate_clusters ?? (f.clusters || []).length ?? 0);
  const statGrid = document.getElementById("statGrid");
  const filesSub = state.lang === "fa"
    ? `${numLtr(stats.total_indexed_fmt || "0 B")} · ${esc(t("driveCount", { n: stats.drive_count ?? 0 }))}`
    : `${esc(t("driveCount", { n: stats.drive_count ?? 0 }))} · ${numLtr(stats.total_indexed_fmt || "0 B")}`;
  statGrid.innerHTML = [
    statCard(t("statClusters"), numLtr(stats.duplicate_clusters ?? 0), "yellow", esc(t("statVerified", { n: stats.verified_duplicate_clusters ?? 0 }))),
    statCard(t("statReclaimable"), numLtr(stats.reclaimable_fmt || "0 B"), "teal", numLtr(`${stats.reclaimable_bytes ?? 0} B`)),
    statCard(t("statUniqueCollect"), numLtr(stats.unique_collect_assets ?? 0), "teal", esc(t("uniqueNote"))),
    statCard(t("statCollisions"), numLtr(stats.suspected_collisions ?? 0), "warn", esc(t("statReadOnly"))),
    statCard(t("statSingleCopy"), numLtr(stats.single_copy_folders ?? 0), "danger", esc(t("statZeroBackup"))),
    statCard(t("statUnverified"), numLtr(stats.unverified_clusters ?? 0), (stats.unverified_clusters ?? 0) > 0 ? "danger" : "", esc(t("statNeedOnline"))),
    statCard(t("statFiles"), numLtr(Number(stats.file_count ?? 0).toLocaleString()), "", filesSub),
  ].join("");

  const tabs = [
    ["clusters", "tabClusters", (f.clusters || []).length],
    ["unique", "tabUnique", (f.unique_collect_assets || []).length],
    ["collisions", "tabCollisions", (f.suspected_collisions || []).length],
    ["single", "tabSingleCopy", (f.single_copy_folders || []).length],
    ["unverified", "tabUnverified", (f.unverified_clusters || []).length],
  ];
  document.getElementById("findingsTabs").innerHTML = tabs.map(([id, key, count]) =>
    `<button type="button" class="tab-btn ${state.activeTab === id ? "active" : ""}" data-tab="${id}">${esc(t(key))} <span class="tab-count num-ltr">${count}</span></button>`
  ).join("");

  const panel = document.getElementById("findingsPanel");
  const empty = !f.generated_at && !(stats.file_count > 0);
  const limit = Math.max(100, state.findingsLimit || 100);
  const moreFooter = (total, shown) => {
    if (total <= shown) return "";
    const step = Math.min(100, total - shown);
    return `<div class="findings-more-wrap"><button type="button" class="btn ghost small" data-action="more-findings">${esc(t("showMoreFindings", { more: step, shown, total }))}</button></div>`;
  };
  let html = "";
  if (state.activeTab === "clusters") {
    const clusters = f.clusters || [];
    if (!clusters.length) {
      html = `<div class="empty-state">${esc(empty ? t("emptyFindings") : t("emptyClusters"))}</div>`;
    } else {
      const visible = clusters.slice(0, limit);
      html = visible.map(c => {
        const master = c.master || {};
        const dups = c.duplicates || [];
        const vMethod = c.verification_method || c.verification || "full_sha256";
        const isQuickTier = vMethod === "quick_hash_large" || vMethod === "quick_hash";
        const vBadgeCls = !c.verified ? "danger" : (isQuickTier ? "info" : "ok");
        const vBadgeText = !c.verified ? t("unverifiedBadge") : (isQuickTier ? t("quickVerified") : t("shaVerified"));
        const hashLabel = c.sha256
          ? `sha256: ${(c.sha256 || "").slice(0, 16)}…`
          : `quick: ${(c.quick_hash || master.quick_hash || "").slice(0, 16)}…`;
        return `<div class="finding-card">
          <div class="finding-head">
            <div class="finding-title">
              <span>${esc(t("clusterLabel"))} ${numLtr(`#${c.cluster_id}`)}</span>
              <span class="pill num-ltr">${esc(c.size_fmt || "")}</span>
              <span class="pill yellow">${numLtr(c.reclaimable_fmt || "")} ${esc(t("reclaimableLabel"))}</span>
              <span class="badge ${vBadgeCls}">${esc(vBadgeText)}</span>
            </div>
            <span class="mono muted">${ltr(hashLabel)}</span>
          </div>
          <div class="path-row master">
            <div class="path-badges"><span class="badge ok">${esc(t("master"))}</span><span class="badge dim">${ltr(master.drive_label || master.volume_serial || "")}</span></div>
            <span class="path-text">${ltr(master.full_path || "")}</span>
            <button type="button" class="btn small ghost" data-action="reveal" data-path="${esc(master.full_path || "")}">${esc(t("openInExplorer"))}</button>
          </div>
          ${dups.map(d => {
            const file = d.file || {};
            const badges = [`<span class="badge warn">${esc(t("duplicate"))}</span>`];
            if (d.is_collect) badges.push(`<span class="badge collect">${esc(t("collectBadge"))}</span>`);
            if (d.is_protected || !d.can_quarantine) badges.push(`<span class="badge danger">${esc(t("protectedBadge"))}</span>`);
            else badges.push(`<span class="badge warn">${esc(t("quarantinableBadge"))}</span>`);
            badges.push(`<span class="badge dim">${ltr(file.drive_label || file.volume_serial || "")}</span>`);
            return `<div class="path-row other">
              <div class="path-badges">${badges.join("")}</div>
              <span class="path-text">${ltr(file.full_path || "")}</span>
              <button type="button" class="btn small ghost" data-action="reveal" data-path="${esc(file.full_path || "")}">${esc(t("openInExplorer"))}</button>
            </div>
            <div class="finding-note">${esc(t("reason"))}: ${esc(localizeReason(d.reason || c.reason || ""))}</div>`;
          }).join("")}
        </div>`;
      }).join("") + moreFooter(clusters.length, visible.length);
    }
  } else if (state.activeTab === "unique") {
    const assets = f.unique_collect_assets || [];
    if (!assets.length) html = `<div class="empty-state">${esc(t("emptyUnique"))}</div>`;
    else {
      const visible = assets.slice(0, limit);
      html = visible.map(a => {
        const file = a.file || {};
        return `<div class="finding-card">
          <div class="finding-head">
            <div class="finding-title">
              <span class="badge ok">${esc(t("protectedBadge"))}</span>
              <span>${esc(file.name || "")}</span>
              <span class="pill num-ltr">${esc(file.size_fmt || "")}</span>
              <span class="badge dim">${ltr(file.drive_label || file.volume_serial || "")}</span>
            </div>
            <button type="button" class="btn small ghost" data-action="reveal" data-path="${esc(file.full_path || "")}">${esc(t("openInExplorer"))}</button>
          </div>
          <div class="path-row other"><span class="path-text">${ltr(file.full_path || "")}</span></div>
          <div class="finding-note">${esc(t("uniqueNote"))}</div>
        </div>`;
      }).join("") + moreFooter(assets.length, visible.length);
    }
  } else if (state.activeTab === "collisions") {
    const collisions = f.suspected_collisions || [];
    if (!collisions.length) html = `<div class="empty-state">${esc(t("emptyCollisions"))}</div>`;
    else {
      const visible = collisions.slice(0, limit);
      html = visible.map(c => {
        const master = c.master_file || {};
        const other = c.other_file || {};
        const durMaster = c.master_duration_fmt && c.master_duration_fmt !== "—" ? ` · ${esc(t("duration"))}: ${numLtr(c.master_duration_fmt)}` : "";
        const durOther = c.other_duration_fmt && c.other_duration_fmt !== "—" ? ` · ${esc(t("duration"))}: ${numLtr(c.other_duration_fmt)}` : "";
        return `<div class="finding-card">
          <div class="finding-head">
            <div class="finding-title">
              <span class="badge warn">${esc(t("readOnlyBadge"))}</span>
              <span class="mono">${ltr(c.filename || "")}</span>
              <span class="badge danger">${esc(categoryLabel(c.category))}</span>
              <span class="pill warn num-ltr">${esc(t("ratio", { pct: c.size_ratio_pct }))}</span>
            </div>
          </div>
          <div class="path-row master">
            <div class="path-badges"><span class="badge ok">${esc(t("masterLarger"))}</span><span class="badge dim">${ltr(master.drive_label || master.volume_serial || "")}</span></div>
            <span class="path-text">${ltr(c.larger_path || master.full_path || "")}${durMaster}</span>
            <button type="button" class="btn small ghost" data-action="reveal" data-path="${esc(c.larger_path || master.full_path || "")}">${esc(t("openInExplorer"))}</button>
          </div>
          <div class="path-row other">
            <div class="path-badges"><span class="badge warn">${esc(t("smallerOther"))}</span><span class="badge dim">${ltr(other.drive_label || other.volume_serial || "")}</span></div>
            <span class="path-text">${ltr(c.smaller_path || other.full_path || "")}${durOther}</span>
            <button type="button" class="btn small ghost" data-action="reveal" data-path="${esc(c.smaller_path || other.full_path || "")}">${esc(t("openInExplorer"))}</button>
          </div>
          <div class="finding-note">${esc(t("collisionNote"))}</div>
        </div>`;
      }).join("") + moreFooter(collisions.length, visible.length);
    }
  } else if (state.activeTab === "single") {
    const folders = f.single_copy_folders || [];
    if (!folders.length) html = `<div class="empty-state">${esc(t("emptySingleCopy"))}</div>`;
    else {
      const visible = folders.slice(0, limit);
      html = visible.map(fo => `<div class="finding-card risk-card">
        <div class="finding-head">
          <div class="finding-title">
            <span class="badge danger">${esc(t("highRisk"))}</span>
            <span>${esc(fo.name || fo.rel_path || "")}</span>
            <span class="pill num-ltr">${esc(fo.size_fmt || "")}</span>
            <span class="pill danger">${esc(t("backupZero"))}</span>
            <span class="badge dim">${ltr(fo.drive_label || fo.volume_serial || "")}</span>
          </div>
          ${fo.full_path ? `<button type="button" class="btn small ghost" data-action="reveal" data-path="${esc(fo.full_path)}">${esc(t("openInExplorer"))}</button>` : ""}
        </div>
        <div class="path-row other"><span class="path-text">${ltr(fo.full_path || fo.rel_path || "")} · ${esc(t("folderFiles", { n: fo.file_count ?? 0 }))}</span></div>
        <div class="finding-note">${esc(t("singleCopyNote"))}</div>
      </div>`).join("") + moreFooter(folders.length, visible.length);
    }
  } else if (state.activeTab === "unverified") {
    const items = f.unverified_clusters || [];
    if (!items.length) html = `<div class="empty-state">${esc(t("emptyUnverified"))}</div>`;
    else {
      const visible = items.slice(0, limit);
      html = visible.map(u => `<div class="finding-card">
        <div class="finding-head">
          <div class="finding-title">
            <span class="badge danger">${esc(t("unverifiedBadge"))}</span>
            <span class="pill num-ltr">${esc(u.size_fmt || "")}</span>
            <span class="mono muted">${ltr(`quick: ${(u.quick_hash || "").slice(0, 12)}…`)}</span>
            <span class="badge dim">${esc(t("folderFiles", { n: (u.files || []).length }))}</span>
          </div>
        </div>
        ${(u.files || []).map(file => `<div class="path-row other">
          <span class="badge dim">${ltr(file.drive_label || file.volume_serial || "")}</span>
          <span class="path-text">${ltr(file.full_path || "")}</span>
          ${file.full_path ? `<button type="button" class="btn small ghost" data-action="reveal" data-path="${esc(file.full_path)}">${esc(t("openInExplorer"))}</button>` : ""}
        </div>`).join("")}
        <div class="finding-note">${esc(t("unverifiedNote"))}</div>
      </div>`).join("") + moreFooter(items.length, visible.length);
    }
  }
  panel.innerHTML = html;
}

/* ---------------------------------------------------------------- AI bridge */
function updateRevealBriefButton() {
  const btn = document.getElementById("revealBriefBtn");
  if (!btn) return;
  const ready = !!(state.briefMeta && (state.briefMeta.dir || state.briefMeta.main_file));
  btn.disabled = !ready;
}

function renderBriefMeta() {
  const el = document.getElementById("briefMeta");
  if (!el) return;
  updateRevealBriefButton();
  if (!state.briefMeta) {
    el.innerHTML = "";
    return;
  }
  const files = state.briefMeta.files || [];
  const dirLine = state.briefMeta.dir
    ? `<div class="brief-dir-line"><span class="mono">${ltr(state.briefMeta.dir)}</span></div>`
    : "";
  const rows = files.map(f => `<div class="brief-file-row">
      <span class="brief-file-name mono">${esc(f.name || "")}</span>
      <span class="brief-file-size badge dim num-ltr">${esc(f.size_fmt || "")}</span>
    </div>`).join("");
  const total = state.briefMeta.total_size_fmt
    ? `<div class="brief-total-line">${esc(t("bytesWord"))}: <span class="num-ltr">${esc(state.briefMeta.total_size_fmt)}</span></div>`
    : "";
  el.innerHTML = `${dirLine}<div class="brief-files">${rows}</div>${total}`;
}

function renderReportModeSeg() {
  const seg = document.getElementById("reportModeSeg");
  if (!seg) return;
  seg.querySelectorAll("button[data-report-mode]").forEach(b => {
    b.classList.toggle("active", b.dataset.reportMode === state.reportMode);
  });
}

async function exportBrief(chooseFolder = false) {
  try {
    const body = { mode: state.reportMode || "summary" };
    if (chooseFolder) body.choose_folder = true;
    const res = await api("/api/ai/export-brief", { body });
    if (res.cancelled) return;
    state.briefMeta = {
      dir: res.output_dir || "",
      main_file: res.main_file || "",
      files: res.files || [],
      total_bytes: res.total_bytes || 0,
      total_size_fmt: res.total_size_fmt || "",
      mode: res.mode || body.mode,
    };
    renderBriefMeta();
    if (res.preview) {
      const wrap = document.getElementById("briefPreviewWrap");
      const pre = document.getElementById("briefPreview");
      if (wrap && pre) {
        pre.textContent = res.preview;
        wrap.hidden = false;
      }
    }
    toast(t("briefExported", { path: lri(res.output_dir || res.main_file || "") }), "info", 7000);
  } catch (e) { toastError(e); }
}

async function revealBrief() {
  if (!state.briefMeta) {
    toast(t("briefRevealEmpty"), "warn");
    return;
  }
  try {
    await api("/api/ai/reveal-brief", { body: {} });
  } catch (e) { toastError(e); }
}

async function loadBriefText(showPreview = false) {
  const res = await api("/api/ai/brief-preview?mode=summary");
  state.briefText = res.text || "";
  if (showPreview && state.briefText) {
    const wrap = document.getElementById("briefPreviewWrap");
    wrap.hidden = false;
    wrap.open = true;
    document.getElementById("briefPreview").textContent = state.briefText;
  }
  return state.briefText;
}

async function copyBrief() {
  try {
    const text = await loadBriefText(true);
    let copied = false;
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch (e) {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      try { copied = document.execCommand("copy"); } catch (err) { copied = false; }
      ta.remove();
    }
    if (copied) toast(t("briefCopied"), "info");
    else toast(t("briefCopyFailed"), "warn");
  } catch (e) { toastError(e); }
}

function actionTypeLabel(type) {
  const map = {
    QUARANTINE_DUPLICATES: "actionQuarantine",
    COPY_BACKUP: "actionCopyBackup",
    MOVE_PROJECT: "actionMoveProject",
    RESCUE_UNIQUE: "actionRescueUnique",
  };
  return t(map[type] || "actionQuarantine");
}

function renderSafeAction(a) {
  const type = a.action || "";
  let detail = "";
  if (type === "QUARANTINE_DUPLICATES") {
    const files = a.files || [];
    const hashChip = a.sha256
      ? `sha ${(a.sha256 || "").slice(0, 12)}…`
      : `quick ${(a.quick_hash || "").slice(0, 12)}…`;
    detail = `<div class="action-detail"><strong>${esc(t("clusterFiles", { id: a.cluster_id, n: files.length }))}</strong> · <span class="mono">${ltr(hashChip)}</span></div>` +
      files.map(f => `<div class="path-row other"><span class="path-text">${ltr(`${f.volume_serial || ""} :: ${f.rel_path || f.full_path || ""}`)}</span></div>`).join("");
  } else {
    detail = `<div class="action-detail"><span class="ltr mono">${esc(`${a.source_drive || ""} :: ${a.source_path || ""} → ${a.dest_drive || ""} :: ${a.dest_path || ""}`)}</span></div>`;
  }
  const reason = a.reason ? `<div class="action-detail">${esc(t("reason"))}: ${esc(a.reason)}</div>` : "";
  return `<div class="action-item safe">
    <div class="action-head"><span class="badge ok">${esc(t("safeBadge"))}</span><span class="mono">${esc(actionTypeLabel(type))}</span></div>
    ${detail}${reason}
  </div>`;
}

function renderRejected(r) {
  return `<div class="action-item rejected">
    <div class="action-head"><span class="badge danger">${esc(t("rejectedBadge"))}</span><span class="mono">${ltr(r.action_type || "(missing)")}</span></div>
    <div class="action-detail">${esc(r.reason || t("guardRejected"))}</div>
    <div class="action-rule">${esc(t("ruleLabel"))}: ${ltr(r.rule || "")}</div>
  </div>`;
}

function renderPlanResult() {
  const box = document.getElementById("planResult");
  if (!box) return;
  const v = state.validation;
  if (!v) { box.innerHTML = ""; return; }
  const safe = v.safe_actions || [];
  const rejected = v.rejected || [];
  const plan = v.plan || {};
  const bannerClass = rejected.length ? "flagged" : "safe";
  const banner = `<div class="validation-banner ${bannerClass}">
    <div>
      <strong>${esc(t("planResultTitle"))}</strong><br>
      <span class="muted">${esc(t("safeActions", { n: safe.length }))} · <span style="color:${rejected.length ? "var(--danger)" : "var(--muted)"}">${esc(t("rejectedActions", { n: rejected.length }))}</span></span>
    </div>
    ${safe.length ? `<button type="button" class="btn accent small" data-action="send-queue">${iconSvg("arrowRight", 14)}<span>${esc(t("sendToQueue", { n: safe.length }))}</span></button>` : `<span class="muted">${esc(t("noSafeActions"))}</span>`}
  </div>`;
  const summary = plan.summary ? `<div class="finding-note"><strong>${esc(plan.summary)}</strong></div>` : "";
  const advice = (plan.advice || []).length
    ? `<ul class="advice-list">${plan.advice.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
  const safeHtml = safe.length ? `<div class="action-list">${safe.map(renderSafeAction).join("")}</div>` : "";
  const rejectedHtml = rejected.length
    ? `<h3 style="margin:14px 0 8px;font-size:0.9rem;color:var(--danger)">${esc(t("rejectedActions", { n: rejected.length }))}</h3>
       <div class="action-list">${rejected.map(renderRejected).join("")}</div>` : "";
  box.innerHTML = `<div class="plan-result">${banner}${summary}${advice}${safeHtml}${rejectedHtml}</div>`;
}

async function importPlan() {
  const text = document.getElementById("planText").value;
  try {
    const res = await api("/api/ai/import-plan", { body: { text } });
    state.validation = res;
    renderPlanResult();
    toast(t("planImported", { safe: res.safe_count ?? 0, rejected: res.rejected_count ?? 0 }), res.rejected_count ? "warn" : "info");
  } catch (e) { toastError(e, 6500); }
}

async function sendToQueue() {
  try {
    const res = await api("/api/queue/enqueue", { body: {} });
    toast(t("toastQueueEnqueued", { n: res.operations_queued ?? 0, b: (res.batch_ids || []).length }), "info");
    state.activeSection = "queue";
    applyMainTab();
    await poll();
    document.getElementById("queueSection").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { toastError(e); }
}

/* ---------------------------------------------------------------- queue */
function serialDisplayName(serial) {
  const drives = (state.drivesData && state.drivesData.drives) || [];
  const found = drives.find(d => (d.volume_serial || "").toUpperCase() === String(serial || "").toUpperCase());
  if (found) return getDriveBaseName(found);
  const fleet = (state.drivesData && state.drivesData.fleet) || [];
  const f = fleet.find(r => (r.volume_serial || "").toUpperCase() === String(serial || "").toUpperCase());
  return f ? f.display_name : serial;
}

function opStatusBadge(status) {
  const map = {
    pending: ["muted-pill", "opPending"],
    in_progress: ["warn", "opInProgress"],
    done: ["ok", "opDone"],
    failed: ["danger", "opFailed"],
    copied: ["warn", "opCopied"],
    skipped: ["ok", "opDone"],
    undone: ["warn", "opPending"],
  };
  const [cls, key] = map[status] || ["muted-pill", "opPending"];
  return `<span class="badge ${cls}">${esc(t(key))}</span>`;
}

function renderQueue() {
  const data = state.queueData;
  if (!data) return;
  const connected = (data.connected_serials || []).map(s => String(s).toUpperCase());
  document.getElementById("queueConnectedPill").textContent = t("drivesConnected", { n: connected.length });

  const summary = document.getElementById("queueSummary");
  const fp = data.fleet_progress || { mapped: 0, total: 0, mapped_pct: 0 };
  summary.innerHTML = `
    <div class="finding-head" style="margin-bottom:8px">
      <div class="finding-title">${esc(t("queueSummaryTitle"))}</div>
      <span class="pill yellow num-ltr">${esc(t("mappedDrives", { mapped: fp.mapped, total: fp.total }))}</span>
    </div>
    <div class="queue-guide">
      <span class="guide-step">${esc(t("guide1"))}</span>
      <span class="guide-step">${esc(t("guide2"))}</span>
      <span class="guide-step">${esc(t("guide3"))}</span>
    </div>`;

  const list = document.getElementById("batchList");
  const batches = data.batches || [];
  const navBadge = document.getElementById("navQueueBadge");
  if (navBadge) navBadge.textContent = String(batches.filter(b => (b.status || "pending") !== "completed").length);
  if (!batches.length) {
    list.innerHTML = `<div class="empty-state"><strong>${esc(t("queueEmpty"))}</strong><br>${esc(t("queueEmptyDesc"))}</div>`;
    return;
  }

  list.innerHTML = batches.map(b => {
    const phase = b.phase || "A";
    const isReady = !!b.ready;
    const canStart = !!b.can_start;
    const status = b.status || "pending";
    let statusBadge = "";
    if (status === "completed") statusBadge = `<span class="badge ok">${esc(t("statusCompleted"))}</span>`;
    else if (status === "failed") statusBadge = `<span class="badge danger">${esc(t("statusFailed"))}</span>`;
    else if (status === "in_progress") statusBadge = `<span class="badge warn">${esc(t("statusInProgress"))}</span>`;
    else if (status === "paused") statusBadge = `<span class="badge warn">${esc(t("statusPaused"))}</span>`;
    else if (isReady) statusBadge = `<span class="badge ok">${esc(t("statusReady"))}</span>`;
    else statusBadge = `<span class="badge dim">${esc(t("statusWaiting"))}</span>`;

    const reqBadges = (b.required_serials || []).map(s => {
      const online = connected.includes(String(s).toUpperCase());
      return `<span class="badge ${online ? "online" : "danger"}"><span class="status-dot"></span>${esc(serialDisplayName(s))} · <span class="mono">${ltr(String(s).slice(0, 8))}</span> · ${esc(online ? t("onlineDrive") : t("offlineDrive"))}</span>`;
    }).join("");

    const totalFiles = b.files_total || 0;
    const doneFiles = b.files_done || 0;
    const filePct = totalFiles > 0 ? Math.round((doneFiles / totalFiles) * 100) : 0;
    const progressHtml = totalFiles > 0
      ? `<div class="batch-progress"><div class="bar"><div class="bar-fill ${status === "failed" ? "danger" : ""}" style="width:${filePct}%"></div></div>
         <div class="finding-note">${filesProgressHtml(doneFiles, totalFiles)} · ${opsProgressHtml(b.operations_done ?? 0, b.operations_total ?? 0)}</div></div>`
      : `<div class="batch-progress finding-note">${opsProgressHtml(b.operations_done ?? 0, b.operations_total ?? 0)}</div>`;

    const opsHtml = (b.operations || []).map(op => {
      const type = op.action_type || "";
      let pathText = "";
      if (type === "QUARANTINE_DUPLICATES") {
        const fs = op.files || [];
        const filesHtml = fs.slice(0, 3).map(f => ltr(f.rel_path || "")).join(", ");
        pathText = `${esc(t("clusterFiles", { id: op.cluster_id ?? "?", n: fs.length }))}: ${filesHtml}${fs.length > 3 ? " …" : ""}`;
      } else {
        pathText = `${ltr(op.source_drive || "")} :: ${ltr(op.source_path || "")} → ${ltr(op.dest_drive || "")} :: ${ltr(op.dest_path || "")}`;
      }
      const fc = op.file_counts || {};
      const fileInfo = fc.total ? ` · ${filesProgressHtml(fc.done || 0, fc.total)}` : "";
      return `<div class="op-row">
        <div class="op-main"><span class="mono">${esc(actionTypeLabel(type))}</span>${opStatusBadge(op.status)}<span class="op-path">${pathText}${fileInfo}</span></div>
        ${op.error ? `<span class="batch-error">${esc(op.error)}</span>` : ""}
      </div>`;
    }).join("");

    let btnLabel = t("startBatch");
    let btnClass = "btn accent small";
    let disabled = !canStart;
    if (status === "in_progress") { btnLabel = t("runningBatch"); disabled = true; }
    else if (status === "paused") { btnLabel = t("resumeBatch"); }
    else if (status === "completed") { btnLabel = t("batchCompleted"); disabled = true; }
    if (canStart && isReady) btnClass += " ready-lit";

    let hint = "";
    if (status === "paused") hint = t("pausedHint");
    else if (status === "failed") hint = t("failedHint");
    else if (status === "completed") hint = t("batchCompleted");
    else if (isReady) hint = t("batchReadyHint");
    else hint = t("batchWaitingHint");

    const missingText = (b.missing_serials || []).map(s => `${serialDisplayName(s)} (${lri(s)})`).join("، ");
    if (!isReady && status !== "completed" && status !== "in_progress") {
      btnLabel = t("waitingForDrives", { drives: missingText || "—" });
      disabled = true;
      btnClass = "btn ghost small";
    }

    const manifestHtml = b.manifest_path
      ? `<div class="finding-note mono">${esc(t("manifestLabel"))}: ${ltr(b.manifest_path)}</div>` : "";

    const phaseLabel = phase === "A" ? t("batchPhaseA") : t("batchPhaseB");
    const classes = ["batch-card", status];
    if (isReady && canStart) classes.push("ready");
    return `<div class="${classes.join(" ")}" data-batch-card="${b.id}">
      <div class="batch-head">
        <div class="batch-title">
          <span>${esc(t("batchLabel", { phase: phaseLabel, id: lri(b.id) }))}</span>
          <span class="pill ${phase === "A" ? "yellow" : "teal"}">${esc(phase === "A" ? t("singleDrive") : t("twoDrive"))}</span>
          ${statusBadge}
        </div>
        <div class="batch-meta"><span class="muted">${esc(t("requiredDrives"))}:</span>${reqBadges}</div>
      </div>
      <div class="batch-ops">${opsHtml}</div>
      <div class="batch-foot">
        ${progressHtml}
        <button type="button" class="${btnClass}" data-action="start-batch" data-batch="${b.id}" ${disabled ? "disabled" : ""}>${iconSvg("play", 14)}<span>${esc(btnLabel)}</span></button>
      </div>
      <div class="finding-note">${esc(hint)}</div>
      ${b.last_error ? `<div class="batch-error">${esc(localizeError(b.last_error))}</div>` : ""}
      ${manifestHtml}
    </div>`;
  }).join("");
}

async function startBatch(batchId) {
  try {
    await api("/api/queue/start", { body: { batch_id: Number(batchId) } });
    toast(t("toastBatchStarted"), "info");
    await poll();
  } catch (e) { toastError(e); }
}

/* ---------------------------------------------------------------- modals */
function openModal(id) { document.getElementById(id).hidden = false; }
function closeModal(id) { document.getElementById(id).hidden = true; }
function closeAllModals() { document.querySelectorAll(".modal-backdrop").forEach(m => m.hidden = true); }

async function openMapModal(serial, name) {
  document.getElementById("mapModalTitle").textContent = t("mapTitle", { name: name || serial });
  const body = document.getElementById("mapModalBody");
  const info = document.getElementById("mapModalInfo");
  const actions = document.getElementById("mapModalActions");
  const truncBar = document.getElementById("mapTruncateBar");
  const truncText = document.getElementById("mapTruncateText");
  const showFullBtn = document.getElementById("mapShowFullBtn");
  body.textContent = t("mapLoading");
  info.textContent = "";
  actions.hidden = true;
  if (truncBar) truncBar.hidden = true;
  openModal("mapModal");
  let mapFilePath = "";
  let mapText = "";
  const PREVIEW_MAX_LINES = 3000;
  try {
    const res = await api(`/api/drive-map?serial=${encodeURIComponent(serial)}&calendar=${encodeURIComponent(state.calendar)}`);
    mapText = res.tree_map || "";
    mapFilePath = res.file_path || "";
    if (!mapText) {
      body.textContent = t("mapEmpty");
    } else {
      const lines = mapText.split(/\r?\n/);
      if (lines.length > PREVIEW_MAX_LINES && truncBar && truncText && showFullBtn) {
        body.textContent = lines.slice(0, PREVIEW_MAX_LINES).join("\n") + `\n... (${lines.length - PREVIEW_MAX_LINES} more lines)`;
        truncText.textContent = t("mapTruncatedNotice", {
          shown: PREVIEW_MAX_LINES.toLocaleString(),
          total: lines.length.toLocaleString(),
        });
        showFullBtn.textContent = t("showFullMap", { total: lines.length.toLocaleString() });
        truncBar.hidden = false;
        showFullBtn.onclick = () => {
          body.textContent = mapText;
          truncBar.hidden = true;
        };
      } else {
        body.textContent = mapText;
      }
    }
    if (mapFilePath) {
      info.innerHTML = `${esc(t("mapSavedTo"))} <span class="mono ltr">${esc(mapFilePath)}</span>`;
      actions.hidden = false;
    }
  } catch (e) {
    body.textContent = localizeError(e.message);
  }
  document.getElementById("mapRevealBtn").onclick = async () => {
    if (!mapFilePath) return;
    try { await api("/api/open-explorer", { body: { path: mapFilePath } }); }
    catch (err) { toastError(err); }
  };
  document.getElementById("mapCopyBtn").onclick = async () => {
    const textToCopy = mapText || body.textContent || "";
    let copied = false;
    try {
      await navigator.clipboard.writeText(textToCopy);
      copied = true;
    } catch (e) {
      const ta = document.createElement("textarea");
      ta.value = textToCopy;
      document.body.appendChild(ta);
      ta.select();
      try { copied = document.execCommand("copy"); } catch (err) { copied = false; }
      ta.remove();
    }
    if (copied) toast(t("mapCopied"), "info");
    else toast(t("briefCopyFailed"), "warn");
  };
  document.getElementById("mapSaveAsBtn").onclick = async () => {
    try {
      const res = await api("/api/save-text", { body: { text: mapText, title: t("mapSaveAs"), initialfile: (mapFilePath.split(/[\\/]/).pop() || "Map.txt") } });
      if (res.cancelled) return;
      toast(t("briefExported", { path: lri(res.path) }), "info", 6000);
    } catch (e) { toastError(e); }
  };
}

function openRegisterModal(prefillName = "", prefillSerial = "") {
  const isRename = !!prefillSerial;
  const titleEl = document.getElementById("registerModalTitle");
  const saveBtn = document.getElementById("saveRegisterBtn");
  if (titleEl) titleEl.textContent = isRename ? t("menuRename") : t("registerDrive");
  if (saveBtn) saveBtn.textContent = isRename ? t("save") : t("register");
  const nameInput = document.getElementById("registerNameInput");
  nameInput.value = prefillName || "";
  const select = document.getElementById("registerSerialSelect");
  const connected = (state.drivesData && state.drivesData.drives) || [];
  const options = [`<option value="">${esc(t("bindLater"))}</option>`];
  connected.filter(d => d.volume_serial).forEach(d => {
    const selected = prefillSerial && d.volume_serial.toUpperCase() === prefillSerial.toUpperCase() ? "selected" : "";
    const baseName = getDriveBaseName(d);
    const customName = getDriveCustomName(d);
    options.push(`<option value="${esc(d.volume_serial)}" data-name="${esc(customName)}" data-total="${d.total_bytes || 0}" data-free="${d.free_bytes || 0}" ${selected}>${esc(baseName)} · ${lri(d.serial_short || d.volume_serial)} · ${lri(d.letter || "")}</option>`);
  });
  select.innerHTML = options.join("");
  openModal("registerModal");
  setTimeout(() => nameInput.focus(), 30);
}

async function saveRegister() {
  const name = document.getElementById("registerNameInput").value.trim();
  if (!name) { toast(t("registerNameRequired"), "warn"); return; }
  const select = document.getElementById("registerSerialSelect");
  const serial = select.value || "";
  const opt = select.options[select.selectedIndex];
  const body = {
    display_name: name,
    volume_serial: serial || null,
    label: opt ? (opt.dataset.name || "") : "",
    total_bytes: opt ? Number(opt.dataset.total || 0) : 0,
    free_bytes: opt ? Number(opt.dataset.free || 0) : 0,
  };
  try {
    await api("/api/fleet/register", { body });
    closeModal("registerModal");
    toast(t("registerDone"), "info");
    await poll();
  } catch (e) { toastError(e); }
}

function openSettingsModal() {
  state.verificationMode = (state.settings && state.settings.verification_mode) || "smart_hybrid";
  state.smartShaMaxMb = (state.settings && state.settings.smart_sha_max_mb) || 500;
  document.getElementById("settingLargeFolder").value = (state.settings && state.settings.large_folder_gb) || 50;
  const maxMbInput = document.getElementById("settingSmartShaMaxMb");
  if (maxMbInput) maxMbInput.value = state.smartShaMaxMb;
  document.getElementById("settingDataFolderPath").textContent = (state.settings && state.settings.app_dir) || "";
  const catPathEl = document.getElementById("catalogsFolderPath");
  if (catPathEl) catPathEl.textContent = (state.settings && state.settings.catalogs_dir) || "";
  renderActiveSegs();
  applyTheme();
  openModal("settingsModal");
  loadDbStats();
}

async function loadDbStats() {
  const pillEl = document.getElementById("catalogTotalSizePill");
  const pathEl = document.getElementById("catalogsFolderPath");
  const fleetEl = document.getElementById("catalogFleetDbInfo");
  const listEl = document.getElementById("catalogStorageList");
  if (!listEl) return;
  try {
    const stats = await api("/api/db/stats");
    if (pillEl) pillEl.textContent = stats.total_fmt || fmtBytes(stats.total_bytes || 0);
    if (pathEl && stats.catalogs_dir) pathEl.textContent = stats.catalogs_dir;
    if (fleetEl) {
      fleetEl.textContent = t("catalogFleetDbLabel", {
        name: stats.fleet_db_filename || "driveradar_fleet.db",
        size: stats.fleet_db_size_fmt || fmtBytes(stats.fleet_db_size_bytes || 0),
      });
    }
    const items = stats.drives || [];
    if (!items.length) {
      listEl.innerHTML = `<div class="storage-empty">${esc(t("catalogStorageEmpty"))}</div>`;
      return;
    }
    listEl.innerHTML = items.map(item => `
      <div class="storage-row">
        <div class="storage-row-info">
          <div class="storage-row-title">
            <span>${esc(item.display_name || item.label || item.volume_serial || "Drive")}</span>
            <span class="pill num-ltr">${esc(item.db_size_fmt || fmtBytes(item.db_size_bytes || 0))}</span>
            <span class="muted" style="font-size:0.75rem">${numLtr(Number(item.file_count || 0).toLocaleString())} ${esc(t("filesWord"))}</span>
          </div>
          <div class="storage-row-file mono ltr" title="${esc(item.db_path || "")}">${esc(item.db_filename || "")}</div>
        </div>
        <div class="storage-row-actions">
          <button type="button" class="btn ghost small" data-storage-action="reveal" data-path="${esc(item.db_path || "")}" title="${esc(t("menuRevealCatalog"))}">${iconSvg("folder", 13)}<span>${esc(t("catalogRevealBtn"))}</span></button>
          <button type="button" class="btn danger small" data-storage-action="delete" data-serial="${esc(item.volume_serial || "")}" data-name="${esc(item.display_name || item.label || item.volume_serial || "")}" data-file="${esc(item.db_filename || "")}" title="${esc(t("menuDeleteCatalog"))}">${iconSvg("trash", 13)}<span>${esc(t("catalogDeleteBtn"))}</span></button>
        </div>
      </div>`).join("");
  } catch (e) {
    listEl.innerHTML = `<div class="storage-empty">${esc(localizeError(e.message))}</div>`;
  }
}

async function saveSettings() {
  const val = parseFloat(document.getElementById("settingLargeFolder").value);
  if (!Number.isFinite(val) || val <= 0) {
    toast(t("toastRequestFailed", { msg: localizeError("large_folder_gb must be a positive number") }), "error");
    return;
  }
  const maxMbInput = document.getElementById("settingSmartShaMaxMb");
  const maxMbVal = maxMbInput ? parseFloat(maxMbInput.value) : state.smartShaMaxMb;
  if (!Number.isFinite(maxMbVal) || maxMbVal < 1 || maxMbVal > 100000) {
    toast(t("toastRequestFailed", { msg: localizeError("smart_sha_max_mb must be a number between 1 and 100000") }), "error");
    return;
  }
  try {
    state.settings = await api("/api/settings", {
      body: {
        large_folder_gb: val,
        language: state.lang,
        calendar: state.calendar,
        font_size_px: state.fontSizePx,
        verification_mode: state.verificationMode,
        smart_sha_max_mb: maxMbVal,
      },
    });
    state.verificationMode = state.settings.verification_mode || "smart_hybrid";
    state.smartShaMaxMb = state.settings.smart_sha_max_mb || 500;
    closeModal("settingsModal");
    toast(t("saveSettingsDone"), "info");
    await poll();
  } catch (e) { toastError(e); }
}

async function loadUndoList() {
  const box = document.getElementById("undoList");
  try {
    const res = await api("/api/undo/list");
    const items = res.manifests || [];
    if (!items.length) {
      box.innerHTML = `<div class="empty-state">${esc(t("noUndo"))}</div>`;
      return;
    }
    box.innerHTML = items.map(m => `<div class="undo-item">
      <div class="undo-info">
        <div><strong class="mono">${ltr(m.filename)}</strong> ${m.undone_at ? `<span class="badge warn">${esc(t("undoneBadge"))}</span>` : ""}</div>
        <div class="muted" style="font-size:0.8rem">${numLtr(m.created_at || "")} · ${fileCountHtml(m.moved_count ?? 0)} · ${numLtr(m.total_size_fmt || "")}</div>
      </div>
      <button type="button" class="btn small accent" data-action="undo-manifest" data-path="${esc(m.path)}">${iconSvg("undo", 14)}<span>${esc(t("undoRun"))}</span></button>
    </div>`).join("");
  } catch (e) {
    box.innerHTML = `<div class="empty-state">${esc(localizeError(e.message))}</div>`;
  }
}

async function loadScanHistory() {
  const tbody = document.getElementById("scanHistoryBody");
  const empty = document.getElementById("scanHistoryEmpty");
  if (!tbody || !empty) return;
  tbody.innerHTML = "";
  empty.hidden = true;
  try {
    const res = await api("/api/scan-history");
    const rows = res.history || [];
    if (!rows.length) {
      empty.hidden = false;
      return;
    }
    tbody.innerHTML = rows.map(r => {
      const timed = !!r.timed_out;
      const spd = safeNum(r.mb_per_sec) > 0 ? `${safeNum(r.mb_per_sec).toFixed(1)} MB/s` : "—";
      const dur = fmtDuration(r.duration_sec || 0);
      return `<tr>
        <td>${esc(r.display_name || r.label || r.volume_serial || "—")}</td>
        <td class="mono">${ltr(r.volume_serial || "—")}</td>
        <td>${numLtr(dur)}</td>
        <td>${numLtr(Number(r.file_count || 0).toLocaleString())}</td>
        <td>${numLtr(spd)}</td>
        <td class="${timed ? "timeout-yes" : "timeout-no"}">${esc(timed ? t("yesWord") : t("noWord"))}</td>
        <td>${numLtr(formatDate(r.scanned_at || r.created_at || ""))}</td>
      </tr>`;
    }).join("");
  } catch (e) {
    empty.textContent = localizeError(e.message);
    empty.hidden = false;
  }
}

async function runUndo(manifestPath) {
  if (!manifestPath) return;
  try {
    await api("/api/undo/run", { body: { path: manifestPath } });
    toast(t("toastUndoStarted"), "info");
    await poll();
  } catch (e) { toastError(e); }
}

function renderResumeBanner(status) {
  const job = status && status.paused_job;
  const busy = !!(status && status.busy);
  const banner = document.getElementById("resumeBanner");
  const shadeNote = document.getElementById("shadeResumeCard");
  const hasJob = !!job;
  if (banner) banner.hidden = !hasJob;
  if (shadeNote) shadeNote.hidden = !(hasJob && busy);
  if (!hasJob) return;
  const pct = safeNum(job.percent).toFixed(1);
  const queueLen = Number.isFinite(Number(status.scan_queue_length))
    ? Number(status.scan_queue_length)
    : ((status.scan_queue || []).length);
  const rawName = String(job.display_name || job.volume_serial || "");
  const nameEsc = esc(rawName);
  const pctHtml = numLtr(`${pct}%`);
  let msg = t("resumeBanner", { name: nameEsc, pct: pctHtml });
  if (queueLen > 0) msg += t("resumeBannerQueuedSuffix", { n: numLtr(String(queueLen)) });
  const textEl = document.getElementById("resumeBannerText");
  if (textEl) textEl.innerHTML = msg;
  const sname = document.getElementById("shadeResumeName");
  if (sname) sname.textContent = rawName;
  const spct = document.getElementById("shadeResumePct");
  if (spct) spct.textContent = `${pct}%`;
  const sq = document.getElementById("shadeResumeQueue");
  const sqc = document.getElementById("shadeResumeQueueCount");
  if (sq && sqc) {
    if (queueLen > 0) { sq.hidden = false; sqc.textContent = String(queueLen); }
    else { sq.hidden = true; }
  }
}

/* ---------------------------------------------------------------- polling */
async function poll() {
  try {
    const data = await api("/api/poll");
    if (state.connectedLost) {
      state.connectedLost = false;
      toast(state.lang === "fa" ? "ارتباط با سرور محلی برقرار شد." : "Local server connection restored.", "info");
    }
    state.drivesData = data.drives;
    state.queueData = data.queue;
    state.settings = data.settings;
    if (!state.initialized) {
      state.initialized = true;
      state.lang = data.settings.language || state.lang;
      state.calendar = data.settings.calendar || state.calendar;
      state.verificationMode = data.settings.verification_mode || state.verificationMode;
      state.smartShaMaxMb = data.settings.smart_sha_max_mb || state.smartShaMaxMb;
      const savedLocalFs = parseFloat(localStorage.getItem("driveradar_font_size"));
      const targetFs = (Number.isFinite(savedLocalFs) && savedLocalFs >= 12 && savedLocalFs <= 18)
        ? savedLocalFs
        : (data.settings.font_size_px || 14);
      applyFontSize(targetFs);
      applyStaticI18n();
      applyTheme();
    }
    applyBusy(data.status || {});
    renderResumeBanner(data.status || {});
    renderFleet();
    renderQueue();
    renderActiveSegs();
  } catch (e) {
    if (!state.connectedLost) {
      state.connectedLost = true;
      toast(t("toastConnectedLost"), "error", 4000);
    }
  }
}

function renderAll() {
  renderFleet();
  renderQueue();
  renderFindings();
  renderPlanResult();
  renderBriefMeta();
  renderReportModeSeg();
  applyStaticI18n();
  applyTheme();
  renderQueuePopover(state.status || {});
  renderResumeBanner(state.status || {});
  applyMainTab();
}

/* ---------------------------------------------------------------- events */
function wireEvents() {
  // Brand home shortcut
  const brandHome = document.getElementById("brandHome");
  if (brandHome) {
    brandHome.addEventListener("click", () => {
      state.activeSection = "fleet";
      applyMainTab();
      closeDrawer();
    });
  }

  // Mobile drawer
  const drawerBtn = document.getElementById("drawerToggleBtn");
  if (drawerBtn) {
    drawerBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (document.body.classList.contains("sidebar-open")) closeDrawer();
      else openDrawer();
    });
  }
  const backdrop = document.getElementById("sidebarBackdrop");
  if (backdrop) backdrop.addEventListener("click", closeDrawer);

  // Main sidebar tabs
  document.getElementById("mainTabs").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-main-tab]");
    if (!b) return;
    state.activeSection = b.dataset.mainTab;
    applyMainTab();
    closeDrawer();
    if (state.activeSection === "findings") renderFindings();
  });

  // Sidebar tool shortcuts
  document.getElementById("sideUndo").addEventListener("click", () => {
    closeDrawer();
    openModal("undoModal");
    loadUndoList();
  });
  document.getElementById("sideMaps").addEventListener("click", async () => {
    closeDrawer();
    const dir = (state.settings && state.settings.maps_dir) || "";
    if (dir) {
      try { await api("/api/open-explorer", { body: { path: dir } }); }
      catch (err) { toastError(err); }
    }
  });
  document.getElementById("sideScanHistory").addEventListener("click", () => {
    closeDrawer();
    openModal("scanHistoryModal");
    loadScanHistory();
  });
  document.getElementById("sideSettings").addEventListener("click", () => {
    closeDrawer();
    openSettingsModal();
  });
  document.getElementById("sideAbout").addEventListener("click", () => {
    closeDrawer();
    openModal("aboutModal");
  });

  // Topbar actions
  document.getElementById("refreshBtn").addEventListener("click", async () => {
    await poll();
    await loadFindings();
  });
  document.getElementById("queueBellBtn").addEventListener("click", (e) => {
    e.stopPropagation();
    toggleScanShade();
  });
  document.getElementById("shadeCloseBtn").addEventListener("click", () => closeScanShade());
  document.getElementById("shadeQueueAllBtn").addEventListener("click", async () => {
    const alreadyQueued = new Set(
      (((state.status && state.status.scan_queue) || [])
        .filter(q => q.task_type !== "verify_sha")
        .map(q => String(q.volume_serial || "").toUpperCase()))
    );
    const drives = ((state.drivesData && state.drivesData.drives) || [])
      .filter(d => d.online && !d.pending_registration && d.volume_serial && !d.scanning && !alreadyQueued.has(String(d.volume_serial).toUpperCase()));
    if (!drives.length) {
      toast(t("queueAllNone"), "info");
      return;
    }
    let added = 0;
    for (const d of drives) {
      try {
        await api("/api/scan/start", { body: { volume_serial: d.volume_serial } });
        added += 1;
      } catch (err) { toastError(err); }
    }
    if (added > 0) {
      toast(t("queueAllQueued", { n: added }), "info");
      await poll();
    }
  });
  document.getElementById("shadeClearBtn").addEventListener("click", async () => {
    try {
      await api("/api/scan-queue/clear", { method: "POST", body: { cancel_active: false } });
      await poll();
    } catch (err) { toastError(err); }
  });
  document.getElementById("shadeQueueList").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-qaction]");
    if (!b || b.disabled) return;
    const action = b.dataset.qaction;
    const qid = Number(b.dataset.qid);
    try {
      if (action === "up" || action === "down") {
        await api("/api/scan-queue/reorder", { method: "POST", body: { id: qid, direction: action } });
      } else if (action === "remove") {
        await api("/api/scan-queue/remove", { method: "POST", body: { id: qid } });
      }
      await poll();
    } catch (err) { toastError(err); }
  });

  // Topbar quick tools dropdown
  document.getElementById("menuBtn").addEventListener("click", (e) => {
    e.stopPropagation();
    closeCardContextMenu();
    closeScanShade();
    const panel = document.getElementById("menuPanel");
    const open = panel.hidden;
    panel.hidden = !open;
    e.currentTarget.setAttribute("aria-expanded", open ? "true" : "false");
  });
  document.addEventListener("click", (e) => {
    const panel = document.getElementById("menuPanel");
    const menuBtn = document.getElementById("menuBtn");
    const wrap = e.target.closest(".menu-wrap");
    if (!wrap && panel && !panel.hidden) {
      panel.hidden = true;
      if (menuBtn) menuBtn.setAttribute("aria-expanded", "false");
    }
    const ctxMenu = document.getElementById("cardContextMenu");
    if (ctxMenu && !ctxMenu.hidden && !e.target.closest("#cardContextMenu") && !e.target.closest(".card-menu-btn")) {
      closeCardContextMenu();
    }
    const shade = document.getElementById("scanQueueShade");
    if (shade && !shade.hidden && !e.target.closest("#scanQueueShade") && !e.target.closest("#queueBellBtn")) {
      closeScanShade();
    }
  });
  document.getElementById("menuPanel").addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    document.getElementById("menuPanel").hidden = true;
    const menuBtn = document.getElementById("menuBtn");
    if (menuBtn) menuBtn.setAttribute("aria-expanded", "false");
    const id = b.id;
    if (id === "menuCsv") {
      try {
        const res = await api("/api/csv/export", { body: {} });
        if (!res.cancelled) toast(t("toastCsvExported", { path: lri(res.path) }), "info", 6000);
      } catch (err) { toastError(err); }
    } else if (id === "menuFfprobe") {
      try {
        await api("/api/ffprobe/run", { body: {} });
        toast(t("toastFfprobeStarted"), "info");
        await poll();
      } catch (err) { toastError(err); }
    } else if (id === "menuFolder") {
      try {
        const res = await api("/api/browse-folder", { body: { title: t("scanFolder") } });
        if (!res.path) { toast(t("toastFolderScanCancelled"), "info"); return; }
        await api("/api/scan/start", { body: { path: res.path } });
        toast(t("toastScanStarted"), "info");
        await poll();
      } catch (err) { toastError(err); }
    } else if (id === "menuRegister") {
      openRegisterModal("", "");
    }
  });

  // Sidebar footer + settings segmented toggles
  document.getElementById("langSeg").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-lang]");
    if (b) await setLanguage(b.dataset.lang);
  });
  document.getElementById("calSeg").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-cal]");
    if (b) await setCalendar(b.dataset.cal);
  });
  document.getElementById("settingsLangSeg").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-lang]");
    if (b) { await setLanguage(b.dataset.lang); renderActiveSegs(); }
  });
  document.getElementById("settingsCalSeg").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-cal]");
    if (b) { await setCalendar(b.dataset.cal); renderActiveSegs(); }
  });
  document.getElementById("settingsFontSizeSeg").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-font-size]");
    if (b) await setFontSize(b.dataset.fontSize, true);
  });
  const vmodeSeg = document.getElementById("settingsVerificationModeSeg");
  if (vmodeSeg) {
    vmodeSeg.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-vmode]");
      if (!b) return;
      state.verificationMode = b.dataset.vmode;
      renderActiveSegs();
    });
  }

  document.getElementById("themeToggleBtn").addEventListener("click", toggleTheme);
  document.getElementById("settingsThemeSeg").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-theme]");
    if (b) persistTheme(b.dataset.theme);
  });

  // Pause / resume / discard
  document.getElementById("pauseBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/pause", { method: "POST", body: {} });
      if (res && res.paused_job) toast(t("toastPaused"), "info", 6000);
      await poll();
    } catch (e) { toastError(e); }
  });
  document.getElementById("cancelBtn").addEventListener("click", async () => {
    try { await api("/api/cancel", { method: "POST", body: {} }); toast(t("cancelDone"), "info"); await poll(); } catch (e) { }
  });
  document.getElementById("resumeBannerBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/resume", { method: "POST", body: {} });
      if (res && res.resumed) toast(t("toastResumed"), "info");
      else toast(t("toastDiscarded"), "info");
      await poll();
    } catch (e) { toastError(e); }
  });
  document.getElementById("shadeResumeBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/resume", { method: "POST", body: {} });
      if (res && res.resumed) toast(t("toastResumed"), "info");
      else toast(t("toastDiscarded"), "info");
      await poll();
    } catch (e) { toastError(e); }
  });
  document.getElementById("resumeBannerDiscardBtn").addEventListener("click", async () => {
    try {
      await api("/api/pause/discard", { method: "POST", body: { clear_queue: false } });
      toast(t("toastDiscarded"), "info");
      await poll();
    } catch (e) { toastError(e); }
  });
  document.getElementById("shadeResumeDiscardBtn").addEventListener("click", async () => {
    try {
      await api("/api/pause/discard", { method: "POST", body: { clear_queue: false } });
      toast(t("toastDiscarded"), "info");
      await poll();
    } catch (e) { toastError(e); }
  });

  // Hero & section actions
  document.getElementById("analyzeBtn").addEventListener("click", async () => {
    try { await api("/api/analyze/start", { body: {} }); toast(t("toastAnalyzeStarted"), "info"); await poll(); }
    catch (e) { toastError(e); }
  });
  document.getElementById("refreshFindingsBtn").addEventListener("click", loadFindings);
  document.getElementById("registerBtn").addEventListener("click", () => openRegisterModal("", ""));
  document.getElementById("refreshQueueBtn").addEventListener("click", poll);

  // Drive card actions & floating menu
  document.getElementById("driveCards").addEventListener("click", async (e) => {
    const menuBtn = e.target.closest(".card-menu-btn");
    if (menuBtn) {
      e.stopPropagation();
      openCardContextMenu(menuBtn, menuBtn.dataset.menuSerial || "");
      return;
    }
    const btn = e.target.closest("button[data-action]");
    if (btn) {
      closeCardContextMenu();
      await handleDriveAction(btn.dataset.action, btn);
    }
  });

  const ctxMenu = document.getElementById("cardContextMenu");
  if (ctxMenu) {
    ctxMenu.addEventListener("click", async (e) => {
      const btn = e.target.closest("button[data-action]");
      if (!btn) return;
      closeCardContextMenu();
      await handleDriveAction(btn.dataset.action, btn);
    });
  }
  window.addEventListener("scroll", () => {
    if (state.openMenuSerial !== null) closeCardContextMenu();
  }, { passive: true, capture: true });
  window.addEventListener("resize", () => {
    if (state.openMenuSerial !== null) closeCardContextMenu();
    if (state.shadeOpen) positionScanShade();
    if (window.innerWidth >= 960) closeDrawer();
  });

  // Findings events
  document.getElementById("findingsTabs").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-tab]");
    if (!b) return;
    state.activeTab = b.dataset.tab;
    state.findingsLimit = 100;
    renderFindings();
  });
  document.getElementById("findingsPanel").addEventListener("click", async (e) => {
    const moreBtn = e.target.closest("button[data-action='more-findings']");
    if (moreBtn) {
      state.findingsLimit = (state.findingsLimit || 100) + 100;
      renderFindings();
      return;
    }
    const b = e.target.closest("button[data-action='reveal']");
    if (!b) return;
    try { await api("/api/open-explorer", { body: { path: b.dataset.path } }); }
    catch (err) { toastError(err); }
  });

  // AI bridge events
  document.getElementById("exportBriefBtn").addEventListener("click", () => exportBrief(false));
  document.getElementById("chooseFolderBriefBtn").addEventListener("click", () => exportBrief(true));
  document.getElementById("revealBriefBtn").addEventListener("click", revealBrief);
  document.getElementById("copyBriefBtn").addEventListener("click", copyBrief);
  const reportModeSeg = document.getElementById("reportModeSeg");
  if (reportModeSeg) {
    reportModeSeg.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-report-mode]");
      if (!b) return;
      state.reportMode = b.dataset.reportMode === "detailed" ? "detailed" : "summary";
      renderReportModeSeg();
    });
  }
  document.getElementById("importPlanBtn").addEventListener("click", importPlan);
  document.getElementById("clearPlanBtn").addEventListener("click", () => {
    document.getElementById("planText").value = "";
    state.validation = null;
    renderPlanResult();
  });
  document.getElementById("planFileInput").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    try {
      const text = await file.text();
      document.getElementById("planText").value = text;
      toast(file.name, "info", 2500);
    } catch (err) { toastError(err); }
    e.target.value = "";
  });
  document.getElementById("planResult").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-action='send-queue']");
    if (b) await sendToQueue();
  });

  // Queue events
  document.getElementById("batchList").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-action='start-batch']");
    if (!b || b.disabled) return;
    await startBatch(b.dataset.batch);
  });

  // Modals
  document.getElementById("openDataFolderBtn").addEventListener("click", async () => {
    const dir = (state.settings && state.settings.app_dir) || "";
    if (!dir) return;
    try { await api("/api/open-explorer", { body: { path: dir } }); }
    catch (err) { toastError(err); }
  });
  const openCatalogsBtn = document.getElementById("openCatalogsFolderBtn");
  if (openCatalogsBtn) {
    openCatalogsBtn.addEventListener("click", async () => {
      const dir = (state.settings && state.settings.catalogs_dir) || "";
      if (!dir) return;
      try { await api("/api/open-explorer", { body: { path: dir } }); }
      catch (err) { toastError(err); }
    });
  }
  const vacuumBtn = document.getElementById("vacuumDatabasesBtn");
  if (vacuumBtn) {
    vacuumBtn.addEventListener("click", async () => {
      vacuumBtn.disabled = true;
      toast(t("toastVacuumRunning"), "info", 2500);
      try {
        const res = await api("/api/db/vacuum", { method: "POST", body: {} });
        toast(t("toastVacuumDone", {
          n: res.compacted_files ?? 0,
          before: res.before_fmt || fmtBytes(res.before_bytes || 0),
          after: res.after_fmt || fmtBytes(res.after_bytes || 0),
          saved: res.saved_fmt || fmtBytes(res.saved_bytes || 0),
        }), "info", 6000);
        await loadDbStats();
        await poll();
      } catch (err) { toastError(err); }
      finally { vacuumBtn.disabled = false; }
    });
  }
  const storageListEl = document.getElementById("catalogStorageList");
  if (storageListEl) {
    storageListEl.addEventListener("click", async (e) => {
      const b = e.target.closest("button[data-storage-action]");
      if (!b) return;
      if (b.dataset.storageAction === "reveal") {
        const p = b.dataset.path || "";
        if (!p) return;
        try { await api("/api/open-explorer", { body: { path: p } }); }
        catch (err) { toastError(err); }
      } else if (b.dataset.storageAction === "delete") {
        await confirmAndDeleteCatalog(b.dataset.serial || "", b.dataset.name || "", b.dataset.file || "");
      }
    });
  }
  document.getElementById("saveSettingsBtn").addEventListener("click", saveSettings);
  document.getElementById("saveRegisterBtn").addEventListener("click", saveRegister);
  document.getElementById("registerNameInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      saveRegister();
    }
  });
  document.getElementById("settingLargeFolder").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      saveSettings();
    }
  });
  const maxMbEnter = document.getElementById("settingSmartShaMaxMb");
  if (maxMbEnter) {
    maxMbEnter.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        saveSettings();
      }
    });
  }
  document.getElementById("browseManifestBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/browse-manifest", { body: { title: t("undoHistory") } });
      if (res.path) {
        closeModal("undoModal");
        await runUndo(res.path);
      }
    } catch (e) { toastError(e); }
  });
  document.getElementById("undoList").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-action='undo-manifest']");
    if (b) await runUndo(b.dataset.path);
  });

  document.querySelectorAll("[data-close-modal]").forEach(btn => {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });
  document.querySelectorAll(".modal-backdrop").forEach(backdrop => {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) backdrop.hidden = true;
    });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeAllModals();
      const menuPanel = document.getElementById("menuPanel");
      if (menuPanel) menuPanel.hidden = true;
      const menuBtn = document.getElementById("menuBtn");
      if (menuBtn) menuBtn.setAttribute("aria-expanded", "false");
      closeCardContextMenu();
      closeScanShade();
      closeDrawer();
    }
  });
  document.getElementById("registerSerialSelect").addEventListener("change", (e) => {
    const opt = e.target.options[e.target.selectedIndex];
    const input = document.getElementById("registerNameInput");
    if (input && !input.value.trim() && opt && opt.dataset.name) input.value = opt.dataset.name;
  });
}

/* ---------------------------------------------------------------- init */
async function init() {
  const savedTheme = localStorage.getItem("driveradar_theme");
  document.documentElement.dataset.theme = savedTheme || "dark";
  const savedFs = localStorage.getItem("driveradar_font_size");
  if (savedFs) applyFontSize(savedFs);

  wireEvents();
  try {
    const settings = await api("/api/settings");
    state.settings = settings;
    state.lang = settings.language || "fa";
    state.calendar = settings.calendar || "shamsi";
    state.verificationMode = settings.verification_mode || "smart_hybrid";
    state.smartShaMaxMb = settings.smart_sha_max_mb || 500;
    if (!savedFs && settings.font_size_px != null) {
      applyFontSize(settings.font_size_px);
    }
  } catch (e) { }
  applyStaticI18n();
  applyTheme();
  renderReportModeSeg();
  applyMainTab();
  await poll();
  await loadFindings();
  if (state.findings && state.findings.ai_validation) {
    state.validation = state.findings.ai_validation;
    renderPlanResult();
  }
  state.pollTimer = setInterval(poll, 2000);
}

document.addEventListener("DOMContentLoaded", init);

window.addEventListener("beforeunload", () => {
  try {
    navigator.sendBeacon("/api/shutdown");
  } catch (e) { /* best-effort clean shutdown */ }
});
