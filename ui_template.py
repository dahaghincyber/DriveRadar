# -*- coding: utf-8 -*-
HTML_UI = r'''<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>DriveRadar v2.0 — سامانه ایمن تطبیق آرشیو</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Vazirmatn:wght@300;400;500;600;700;800&display=swap" rel="stylesheet" />
<style>
  @font-face {
    font-family: 'Vazirmatn';
    src: local('Vazirmatn'), local('Vazirmatn Regular'), url('/fonts/Vazirmatn.woff2') format('woff2'), url('/fonts/Vazirmatn.ttf') format('truetype');
    font-weight: 100 900;
    font-display: swap;
  }

  :root {
    --bg: #0D0D10;
    --surface: #15151A;
    --surface-2: #1D1D24;
    --surface-hover: #25252F;
    --border: #2B2B36;
    --border-strong: #3B3B4A;
    --text: #F4F4F7;
    --muted: #9898AA;
    --yellow: #FFE200;
    --yellow-dim: rgba(255, 226, 0, 0.12);
    --teal: #00E5C0;
    --teal-dim: rgba(0, 229, 192, 0.12);
    --red: #FF5A5F;
    --red-dim: rgba(255, 90, 95, 0.14);
    --orange: #FF9F1C;
    --orange-dim: rgba(255, 159, 28, 0.14);
    --radius: 6px;
  }

  * {
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }

  html, body {
    height: 100%;
    background: var(--bg);
    color: var(--text);
    font-family: 'Vazirmatn', 'Vazir', 'Segoe UI', Tahoma, sans-serif;
    font-size: 14px;
    line-height: 1.65;
    -webkit-font-smoothing: antialiased;
    overflow-x: hidden;
  }

  button, input, select {
    font-family: inherit;
    font-size: inherit;
  }

  .ltr {
    direction: ltr;
    unicode-bidi: isolate;
    font-family: 'Cascadia Code', 'Consolas', 'Segoe UI', monospace;
  }

  /* Scrollbar */
  ::-webkit-scrollbar { width: 8px; height: 8px; }
  ::-webkit-scrollbar-track { background: var(--bg); }
  ::-webkit-scrollbar-thumb { background: var(--border-strong); border-radius: 4px; }
  ::-webkit-scrollbar-thumb:hover { background: #525266; }

  /* Header */
  .topbar {
    position: sticky;
    top: 0;
    z-index: 40;
    height: 62px;
    background: rgba(13, 13, 16, 0.94);
    backdrop-filter: blur(10px);
    border-bottom: 1px solid var(--border);
    padding: 0 24px;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .brand-mark {
    width: 10px;
    height: 28px;
    background: var(--yellow);
    border-radius: 2px;
  }

  .brand-title {
    font-size: 17px;
    font-weight: 800;
    letter-spacing: -0.2px;
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .version-pill {
    font-size: 11px;
    font-weight: 700;
    color: #000;
    background: var(--yellow);
    padding: 1px 7px;
    border-radius: 3px;
  }

  .safety-pill {
    font-size: 12px;
    color: var(--teal);
    background: var(--teal-dim);
    border: 1px solid rgba(0, 229, 192, 0.25);
    padding: 4px 10px;
    border-radius: 4px;
    margin-right: 8px;
  }

  /* Menu Button & Dropdown */
  .menu-wrap {
    position: relative;
  }

  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    padding: 9px 16px;
    border-radius: var(--radius);
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text);
    font-weight: 600;
    font-size: 13.5px;
    cursor: pointer;
    transition: background 0.15s, border-color 0.15s, transform 0.08s;
    white-space: nowrap;
  }

  .btn:hover:not(:disabled) {
    background: var(--surface-hover);
    border-color: var(--border-strong);
  }

  .btn:active:not(:disabled) {
    transform: translateY(1px);
  }

  .btn:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  .btn-primary {
    background: var(--yellow);
    color: #0A0A0C;
    border-color: var(--yellow);
    font-weight: 800;
  }

  .btn-primary:hover:not(:disabled) {
    background: #F0D500;
    border-color: #F0D500;
  }

  .btn-teal {
    background: var(--teal-dim);
    color: var(--teal);
    border-color: rgba(0, 229, 192, 0.35);
  }

  .btn-teal:hover:not(:disabled) {
    background: rgba(0, 229, 192, 0.2);
  }

  .btn-yellow-soft {
    background: var(--yellow-dim);
    color: var(--yellow);
    border-color: rgba(255, 226, 0, 0.35);
  }

  .btn-yellow-soft:hover:not(:disabled) {
    background: rgba(255, 226, 0, 0.2);
  }

  .btn-danger {
    background: var(--red);
    color: #fff;
    border-color: var(--red);
    font-weight: 700;
  }

  .btn-danger:hover:not(:disabled) {
    background: #e9494e;
  }

  .btn-ghost {
    background: transparent;
    border-color: transparent;
    color: var(--muted);
    padding: 6px 10px;
  }

  .btn-ghost:hover:not(:disabled) {
    background: var(--surface-2);
    color: var(--text);
  }

  .btn-lg {
    padding: 13px 32px;
    font-size: 15px;
  }

  .dropdown-menu {
    display: none;
    position: absolute;
    left: 0;
    top: calc(100% + 8px);
    width: 265px;
    background: var(--surface);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius);
    box-shadow: 0 18px 42px rgba(0, 0, 0, 0.65);
    padding: 6px;
    z-index: 60;
  }

  .dropdown-menu.open { display: block; }

  .menu-item {
    width: 100%;
    text-align: right;
    background: transparent;
    border: none;
    color: var(--text);
    padding: 10px 12px;
    border-radius: 4px;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 13.5px;
    font-weight: 500;
  }

  .menu-item:hover { background: var(--surface-hover); }
  .menu-item .sub { font-size: 11px; color: var(--muted); }
  .menu-item.danger { color: var(--red); }
  .menu-divider { height: 1px; background: var(--border); margin: 5px 4px; }

  /* Main Container */
  .container {
    max-width: 1220px;
    margin: 0 auto;
    padding: 28px 24px 96px;
  }

  .view { display: none; }
  .view.active { display: block; }

  /* Setup View */
  .hero-intro {
    text-align: center;
    max-width: 680px;
    margin: 12px auto 30px;
  }

  .hero-intro h1 {
    font-size: 24px;
    font-weight: 800;
    margin-bottom: 8px;
  }

  .hero-intro p {
    color: var(--muted);
    font-size: 14px;
  }

  .setup-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
    max-width: 980px;
    margin: 0 auto 20px;
  }

  .role-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 22px;
    display: flex;
    flex-direction: column;
    min-height: 270px;
  }

  .role-card.master { border-top: 3px solid var(--teal); }
  .role-card.cleanup { border-top: 3px solid var(--yellow); }

  .role-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 6px;
  }

  .role-title {
    font-size: 16px;
    font-weight: 800;
  }

  .role-card.master .role-title { color: var(--teal); }
  .role-card.cleanup .role-title { color: var(--yellow); }

  .role-badge {
    font-size: 11.5px;
    color: var(--muted);
    background: var(--surface-2);
    padding: 2px 8px;
    border-radius: 4px;
  }

  .role-desc {
    color: var(--muted);
    font-size: 13px;
    margin-bottom: 16px;
  }

  .path-list {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin-bottom: 16px;
  }

  .path-empty {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    border: 1px dashed var(--border-strong);
    border-radius: var(--radius);
    color: var(--muted);
    font-size: 13px;
    padding: 20px;
    text-align: center;
  }

  .path-chip {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    padding: 9px 12px;
    border-radius: 5px;
  }

  .path-chip-text {
    font-size: 12.5px;
    color: var(--text);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .chip-del {
    background: transparent;
    border: none;
    color: var(--muted);
    cursor: pointer;
    font-size: 16px;
    line-height: 1;
    padding: 2px 6px;
    border-radius: 4px;
  }

  .chip-del:hover { color: var(--red); background: var(--red-dim); }

  .single-drive-tip {
    text-align: center;
    color: var(--muted);
    font-size: 12.5px;
    max-width: 720px;
    margin: 0 auto 26px;
  }

  .cta-center {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
  }

  .active-settings-hint {
    font-size: 12px;
    color: var(--muted);
  }

  /* Scanning View */
  .scan-card {
    max-width: 620px;
    margin: 70px auto;
    background: var(--surface);
    border: 1px solid var(--border);
    border-top: 3px solid var(--yellow);
    border-radius: var(--radius);
    padding: 36px 32px;
    text-align: center;
  }

  .scan-pct {
    font-size: 42px;
    font-weight: 800;
    color: var(--yellow);
    line-height: 1.1;
    margin-bottom: 8px;
  }

  .scan-stage {
    font-size: 16px;
    font-weight: 700;
    margin-bottom: 18px;
  }

  .progress-track {
    width: 100%;
    height: 10px;
    background: var(--surface-2);
    border-radius: 5px;
    overflow: hidden;
    margin-bottom: 16px;
  }

  .progress-fill {
    height: 100%;
    width: 0%;
    background: var(--yellow);
    transition: width 0.25s ease;
  }

  .scan-file {
    font-size: 12.5px;
    color: var(--muted);
    min-height: 22px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    margin-bottom: 24px;
  }

  /* Results View */
  .results-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    margin-bottom: 18px;
    flex-wrap: wrap;
  }

  .search-input {
    width: 300px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    color: var(--text);
    padding: 8px 12px;
    font-size: 13px;
    outline: none;
  }

  .search-input:focus { border-color: var(--yellow); }

  .summary-cards {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 14px;
    margin-bottom: 18px;
  }

  .sum-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 16px 18px;
    cursor: pointer;
    text-align: right;
    transition: border-color 0.15s, background 0.15s;
  }

  .sum-card:hover { background: var(--surface-2); }
  .sum-card.active.dups { border-color: var(--yellow); background: rgba(255, 226, 0, 0.06); }
  .sum-card.active.unique { border-color: var(--teal); background: rgba(0, 229, 192, 0.06); }
  .sum-card.active.trims { border-color: var(--orange); background: rgba(255, 159, 28, 0.06); }

  .sum-label { font-size: 13px; color: var(--muted); margin-bottom: 4px; }
  .sum-val { font-size: 21px; font-weight: 800; display: flex; align-items: baseline; gap: 10px; }
  .sum-card.dups .sum-val { color: var(--yellow); }
  .sum-card.unique .sum-val { color: var(--teal); }
  .sum-card.trims .sum-val { color: var(--orange); }
  .sum-sub { font-size: 12px; font-weight: 500; color: var(--muted); }

  .notice-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 16px;
    border-radius: var(--radius);
    margin-bottom: 14px;
    font-size: 13px;
  }

  .notice-teal { background: var(--teal-dim); border: 1px solid rgba(0, 229, 192, 0.25); color: #C9FFF5; }
  .notice-orange { background: var(--orange-dim); border: 1px solid rgba(255, 159, 28, 0.3); color: #FFE5BF; }

  /* Clean Table */
  .table-box {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    overflow: visible;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }

  thead th {
    background: var(--surface-2);
    color: var(--muted);
    font-size: 12.5px;
    font-weight: 700;
    text-align: right;
    padding: 12px 14px;
    border-bottom: 1px solid var(--border);
  }

  tbody td {
    padding: 11px 14px;
    border-bottom: 1px solid rgba(43, 43, 54, 0.65);
    vertical-align: middle;
    font-size: 13px;
  }

  tbody tr:last-child td { border-bottom: none; }
  tbody tr:hover { background: rgba(255, 255, 255, 0.025); }

  .file-cell-name {
    font-weight: 700;
    color: var(--text);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .file-cell-meta {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-top: 3px;
    font-size: 11.5px;
    color: var(--muted);
  }

  .size-tag {
    color: var(--yellow);
    font-weight: 700;
  }

  .path-cell {
    font-size: 12px;
    color: #D2D2DC;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .reason-mini {
    font-size: 11px;
    color: var(--muted);
    margin-top: 2px;
  }

  input[type="checkbox"] {
    width: 17px;
    height: 17px;
    accent-color: var(--yellow);
    cursor: pointer;
  }

  /* Per-row 3-dot Action Menu */
  .row-menu-wrap { position: relative; display: inline-block; }
  .row-menu-btn {
    background: transparent;
    border: 1px solid transparent;
    color: var(--muted);
    width: 30px;
    height: 30px;
    border-radius: 4px;
    cursor: pointer;
    font-size: 17px;
    line-height: 1;
  }
  .row-menu-btn:hover { background: var(--surface-hover); color: var(--text); border-color: var(--border); }

  .row-dropdown {
    display: none;
    position: absolute;
    left: 0;
    top: 100%;
    width: 210px;
    background: var(--surface-2);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius);
    box-shadow: 0 12px 30px rgba(0,0,0,0.65);
    padding: 5px;
    z-index: 50;
  }
  .row-dropdown.open { display: block; }
  .row-dropdown button {
    width: 100%;
    text-align: right;
    background: transparent;
    border: none;
    color: var(--text);
    padding: 8px 10px;
    border-radius: 4px;
    cursor: pointer;
    font-size: 12.5px;
  }
  .row-dropdown button:hover { background: var(--surface-hover); }

  .empty-state {
    padding: 54px 20px;
    text-align: center;
    color: var(--muted);
    font-size: 14px;
  }

  .load-more-wrap {
    text-align: center;
    padding: 14px;
    border-top: 1px solid var(--border);
  }

  /* Sticky Bottom Quarantine Bar */
  .bottom-bar {
    position: fixed;
    bottom: 0;
    left: 0;
    right: 0;
    z-index: 35;
    background: rgba(21, 21, 26, 0.96);
    backdrop-filter: blur(10px);
    border-top: 1px solid var(--border-strong);
    padding: 12px 24px;
    display: none;
    align-items: center;
    justify-content: space-between;
  }

  .bottom-bar.visible { display: flex; }
  .bottom-info { font-size: 14px; font-weight: 600; }
  .bottom-info strong { color: var(--yellow); }

  /* Modals */
  .modal-backdrop {
    display: none;
    position: fixed;
    inset: 0;
    z-index: 80;
    background: rgba(0, 0, 0, 0.72);
    backdrop-filter: blur(4px);
    align-items: center;
    justify-content: center;
    padding: 20px;
  }

  .modal-backdrop.open { display: flex; }

  .modal {
    width: 100%;
    max-width: 680px;
    max-height: 86vh;
    background: var(--surface);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius);
    display: flex;
    flex-direction: column;
    overflow: hidden;
    box-shadow: 0 24px 60px rgba(0,0,0,0.75);
  }

  .modal-lg { max-width: 880px; }

  .modal-header {
    padding: 16px 20px;
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .modal-title { font-size: 16px; font-weight: 800; color: var(--yellow); }

  .modal-body {
    padding: 20px;
    overflow-y: auto;
  }

  .modal-footer {
    padding: 14px 20px;
    border-top: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 10px;
  }

  .form-group { margin-bottom: 18px; }
  .form-label { display: block; font-weight: 600; margin-bottom: 6px; font-size: 13.5px; }
  .form-hint { font-size: 12px; color: var(--muted); margin-top: 4px; }

  .input-box {
    width: 100%;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    color: var(--text);
    padding: 9px 12px;
    outline: none;
  }
  .input-box:focus { border-color: var(--yellow); }

  .check-row {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    cursor: pointer;
  }

  .list-card {
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 12px 14px;
    margin-bottom: 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }

  .toast {
    position: fixed;
    bottom: 78px;
    left: 24px;
    z-index: 100;
    background: var(--surface-2);
    border: 1px solid var(--border-strong);
    border-right: 4px solid var(--teal);
    color: var(--text);
    padding: 12px 18px;
    border-radius: var(--radius);
    box-shadow: 0 10px 30px rgba(0,0,0,0.6);
    font-size: 13.5px;
    display: none;
    max-width: 440px;
  }
  .toast.show { display: block; }
  .toast.error { border-right-color: var(--red); }
  .toast.warn { border-right-color: var(--yellow); }

  @media (max-width: 820px) {
    .setup-grid, .summary-cards { grid-template-columns: 1fr; }
    .safety-pill { display: none; }
  }
</style>
</head>
<body>

<header class="topbar">
  <div class="brand">
    <div class="brand-mark"></div>
    <div class="brand-title">
      <span>DriveRadar</span>
      <span class="version-pill">v2.0</span>
    </div>
    <span class="safety-pill">ایمن: حذف دائم ندارد • فقط قرنطینه قابل بازگشت</span>
  </div>

  <div class="menu-wrap">
    <button class="btn" id="btnMainMenu" onclick="toggleMainMenu(event)">
      <span>☰</span>
      <span>منو و ابزارها</span>
    </button>
    <div class="dropdown-menu" id="mainMenu">
      <button class="menu-item" onclick="openSettingsModal()">
        <span>⚙️ تنظیمات بررسی</span>
        <span class="sub">حجم و فرمت‌ها</span>
      </button>
      <button class="menu-item" onclick="openCatalogModal()">
        <span>🗄️ بانک آفلاین هاردها</span>
        <span class="sub">مناسب ۱۴ هارد</span>
      </button>
      <button class="menu-item" onclick="openUndoModal()">
        <span>↩️ بازگردانی قرنطینه (Undo)</span>
        <span class="sub">تاریخچه</span>
      </button>
      <div class="menu-divider"></div>
      <button class="menu-item" onclick="exportCsv()">
        <span>📊 خروجی اکسل (CSV)</span>
        <span class="sub">گزارش کامل</span>
      </button>
      <button class="menu-item" onclick="runFfprobe()">
        <span>⏱️ استخراج زمان ویدیوها</span>
        <span class="sub">FFprobe</span>
      </button>
      <button class="menu-item" onclick="openHelpModal()">
        <span>❓ راهنمای کوتاه</span>
      </button>
      <div class="menu-divider"></div>
      <button class="menu-item danger" onclick="shutdownApp()">
        <span>✖️ خروج از برنامه</span>
      </button>
    </div>
  </div>
</header>

<main class="container">

  <!-- VIEW 1: SETUP -->
  <section id="viewSetup" class="view active">
    <div class="hero-intro">
      <h1>مرتب‌سازی ایمن آرشیو بدون ریسک حذف اشتباهی</h1>
      <p>مسیرها را انتخاب کنید؛ برنامه فایل‌های تکراری را با تطبیق دقیق بایت‌به‌بایت پیدا می‌کند و فایل‌های یکتا (مثل موسیقی‌های داخل Collect) و راش‌های بلندتر را دست‌نخورده حفظ می‌کند.</p>
    </div>

    <div class="setup-grid">
      <!-- Master Card (Right in RTL) -->
      <div class="role-card master">
        <div class="role-head">
          <span class="role-title">۱. مسیرهای اصلی (حفظ می‌شوند)</span>
          <span class="role-badge">Master</span>
        </div>
        <p class="role-desc">پوشه راش‌های اصلی یا هارد مرجع که می‌خواهید همیشه دست‌نخورده باقی بماند.</p>
        <div class="path-list" id="masterList"></div>
        <button class="btn btn-teal" onclick="addRoot('MASTER')">+ انتخاب پوشه یا هارد اصلی</button>
      </div>

      <!-- Cleanup Card (Left in RTL) -->
      <div class="role-card cleanup">
        <div class="role-head">
          <span class="role-title">۲. مسیرهای هدف پاک‌سازی</span>
          <span class="role-badge">Cleanup / Collect</span>
        </div>
        <p class="role-desc">پوشه Collect، کپی تدوین اول یا هارد پرتابلی که می‌خواهید تکراری‌هایش جدا شود.</p>
        <div class="path-list" id="cleanupList"></div>
        <button class="btn btn-yellow-soft" onclick="addRoot('CLEANUP')">+ انتخاب پوشه یا هارد هدف</button>
      </div>
    </div>

    <p class="single-drive-tip">
      نکته: برای پیدا کردن تکراری‌های داخل <strong>یک هارد یا پوشه تنها</strong> (مثلاً کل درایو <span class="ltr">F:\</span>)، کافی است فقط همان یک مسیر را اضافه کنید.
    </p>

    <div class="cta-center">
      <button class="btn btn-primary btn-lg" id="btnStartScan" onclick="startScan()">▶ شروع بررسی هوشمند</button>
      <div class="active-settings-hint" id="settingsHint"></div>
    </div>
  </section>

  <!-- VIEW 2: SCANNING PROGRESS -->
  <section id="viewScanning" class="view">
    <div class="scan-card">
      <div class="scan-pct" id="scanPct">0%</div>
      <div class="scan-stage" id="scanStage">در حال آماده‌سازی...</div>
      <div class="progress-track">
        <div class="progress-fill" id="scanFill"></div>
      </div>
      <div class="scan-file ltr" id="scanFile">...</div>
      <button class="btn" onclick="cancelOperation()">توقف عملیات</button>
    </div>
  </section>

  <!-- VIEW 3: RESULTS -->
  <section id="viewResults" class="view">
    <div class="results-top">
      <div style="display:flex; align-items:center; gap:10px;">
        <button class="btn" onclick="goToSetup()">→ بازگشت و تغییر مسیرها</button>
        <span id="scanMetaInfo" style="font-size:12.5px; color:var(--muted);"></span>
      </div>
      <input type="text" class="search-input" id="searchBox" placeholder="جستجو در نام یا مسیر فایل..." oninput="renderActiveTab()" />
    </div>

    <div class="summary-cards">
      <button class="sum-card dups active" id="cardDups" onclick="switchResultTab('dups')">
        <div class="sum-label">تکراری‌های قطعی (تایید بایت‌به‌بایت)</div>
        <div class="sum-val"><span id="cntDups">0</span> <span class="sum-sub" id="szDups">0 GB</span></div>
      </button>
      <button class="sum-card unique" id="cardUnique" onclick="switchResultTab('unique')">
        <div class="sum-label">فایل‌های یکتای پوشه هدف (محفوظ)</div>
        <div class="sum-val"><span id="cntUnique">0</span> <span class="sum-sub">فایل نجات‌یافته</span></div>
      </button>
      <button class="sum-card trims" id="cardTrims" onclick="switchResultTab('trims')">
        <div class="sum-label">همنام‌های مشکوک (تریم / دوربین)</div>
        <div class="sum-val"><span id="cntTrims">0</span> <span class="sum-sub">نیاز به نگاه دستی</span></div>
      </button>
    </div>

    <!-- Tab A: Exact Duplicates -->
    <div id="panelDups">
      <div class="table-box">
        <table>
          <thead>
            <tr>
              <th style="width:46px; text-align:center;"><input type="checkbox" id="chkSelectAll" onchange="toggleSelectAll(this.checked)" title="انتخاب یا لغو همه" /></th>
              <th style="width:24%;">نام فایل و حجم</th>
              <th style="width:32%;">نسخه اصلی (حفظ می‌شود)</th>
              <th style="width:32%;">نسخه تکراری (انتقال به قرنطینه)</th>
              <th style="width:52px; text-align:center;">بیشتر</th>
            </tr>
          </thead>
          <tbody id="tbodyDups"></tbody>
        </table>
        <div class="load-more-wrap" id="moreDups" style="display:none;">
          <button class="btn" onclick="loadMoreRows()">نمایش ۲۰۰ مورد بعدی</button>
        </div>
      </div>
    </div>

    <!-- Tab B: Unique in Cleanup -->
    <div id="panelUnique" style="display:none;">
      <div class="notice-bar notice-teal">
        <span id="uniqueNoticeText">این فایل‌ها در پوشه هدف (Collect) بوده‌اند ولی در پوشه اصلی وجود ندارند (مثل موسیقی‌ها و افکت‌ها)؛ بنابراین هرگز قرنطینه نمی‌شوند.</span>
        <button class="btn btn-teal" id="btnRescueUnique" onclick="rescueUniqueFiles()">کپی همه به پوشه نجات</button>
      </div>
      <div class="table-box">
        <table>
          <thead>
            <tr>
              <th style="width:30%;">نام فایل یکتا</th>
              <th style="width:10%;">فرمت</th>
              <th style="width:12%;">حجم</th>
              <th style="width:42%;">مسیر کامل</th>
              <th style="width:56px; text-align:center;">پوشه</th>
            </tr>
          </thead>
          <tbody id="tbodyUnique"></tbody>
        </table>
        <div class="load-more-wrap" id="moreUnique" style="display:none;">
          <button class="btn" onclick="loadMoreRows()">نمایش ۲۰۰ مورد بعدی</button>
        </div>
      </div>
    </div>

    <!-- Tab C: Suspected Trims / Camera Name Collisions -->
    <div id="panelTrims" style="display:none;">
      <div class="notice-bar notice-orange">
        <span>فایل‌های همنام با حجم یا محتوای متفاوت (تریم پریمیر یا تکرار نام دوربین مثل C0001). این بخش حذف خودکار ندارد تا راش بلندتر همیشه حفظ شود.</span>
        <button class="btn btn-yellow-soft" onclick="runFfprobe()">⏱️ نمایش مدت‌زمان (FFprobe)</button>
      </div>
      <div class="table-box">
        <table>
          <thead>
            <tr>
              <th style="width:18%;">نام فایل</th>
              <th style="width:24%;">تشخیص سیستم</th>
              <th style="width:29%;">نسخه بزرگ‌تر / بلندتر (نگه دار)</th>
              <th style="width:29%;">نسخه کوچک‌تر / کوتاه‌تر</th>
            </tr>
          </thead>
          <tbody id="tbodyTrims"></tbody>
        </table>
      </div>
    </div>
  </section>

</main>

<!-- Sticky Bottom Bar (Only for Exact Duplicates) -->
<div class="bottom-bar" id="bottomBar">
  <div class="bottom-info" id="bottomInfo">انتخاب‌شده برای قرنطینه: <strong>0 فایل (0 GB)</strong></div>
  <button class="btn btn-danger" id="btnQuarantine" onclick="confirmQuarantine()">انتقال انتخاب‌شده‌ها به قرنطینه ایمن</button>
</div>

<!-- MODAL: SETTINGS -->
<div class="modal-backdrop" id="modalSettings">
  <div class="modal">
    <div class="modal-header">
      <span class="modal-title">⚙️ تنظیمات بررسی</span>
      <button class="btn-ghost" onclick="closeModal('modalSettings')">✕</button>
    </div>
    <div class="modal-body">
      <div class="form-group">
        <label class="check-row">
          <input type="checkbox" id="optProtect" checked />
          <div>
            <div style="font-weight:700;">محافظت خودکار از فایل‌های پروژه و سند</div>
            <div class="form-hint">فایل‌های <span class="ltr">.prproj, .aep, .drp, .psd, .ai, .srt, .docx, .xlsx, .pdf, .cube</span> حتی اگر تکراری باشند خودکار قرنطینه نمی‌شوند.</div>
          </div>
        </label>
      </div>
      <div class="form-group">
        <label class="form-label" for="optMinMb">حداقل حجم فایل برای بررسی (مگابایت)</label>
        <input type="number" id="optMinMb" class="input-box ltr" value="1" min="0" step="0.5" style="width:140px;" />
        <div class="form-hint">پیشنهاد برای هاردهای ویدیویی: <strong>1 مگابایت</strong> (برای سرعت بالا). اگر می‌خواهید فایل‌های ریز را هم چک کنید عدد <strong>0</strong> بگذارید.</div>
      </div>
    </div>
    <div class="modal-footer">
      <button class="btn btn-primary" onclick="saveSettings()">ذخیره تنظیمات</button>
    </div>
  </div>
</div>

<!-- MODAL: OFFLINE 14-DRIVE CATALOG -->
<div class="modal-backdrop" id="modalCatalog">
  <div class="modal modal-lg">
    <div class="modal-header">
      <span class="modal-title">🗄️ بانک آفلاین هاردها (مناسب مدیریت ۱۴ هارد)</span>
      <button class="btn-ghost" onclick="closeModal('modalCatalog')">✕</button>
    </div>
    <div class="modal-body">
      <p style="color:var(--muted); font-size:13px; margin-bottom:14px;">
        هاردهای اصلی (مثل H6 و H7) را یک‌بار در بانک ثبت کنید؛ سپس حتی وقتی در کمد هستند، هارد پرتابل (مثل Tr3) را وصل کرده و با کل بانک مقایسه کنید.
      </p>
      <div style="display:flex; gap:10px; flex-wrap:wrap; align-items:center; margin-bottom:16px;">
        <button class="btn btn-teal" onclick="indexDriveOffline()">+ ثبت یک هارد جدید در بانک</button>
        <button class="btn btn-primary" onclick="compareOfflineCatalog()">🔍 مقایسه یک پوشه/هارد با بانک</button>
        <label class="check-row" style="margin-right:auto; font-size:12.5px; align-items:center;">
          <input type="checkbox" id="optCatFullSha" checked />
          <span>ثبت با SHA-256 کامل (قطعی ۱۰۰٪)</span>
        </label>
      </div>

      <div id="catalogDrivesList" style="margin-bottom:16px;"></div>

      <div id="catalogMatchesWrap" style="display:none;">
        <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:10px;">
          <strong style="color:var(--yellow);" id="catMatchSummary"></strong>
          <button class="btn btn-danger" onclick="quarantineOfflineMatches()">قرنطینه تکراری‌های قطعی روی این هارد</button>
        </div>
        <div class="table-box" style="max-height:260px; overflow-y:auto;">
          <table>
            <thead>
              <tr>
                <th style="width:28%;">فایل روی هارد فعلی</th>
                <th style="width:14%;">حجم</th>
                <th style="width:20%;">موجود در هارد آفلاین</th>
                <th style="width:38%;">مسیر در هارد آفلاین</th>
              </tr>
            </thead>
            <tbody id="tbodyCatMatches"></tbody>
          </table>
        </div>
      </div>
    </div>
    <div class="modal-footer">
      <button class="btn" onclick="closeModal('modalCatalog')">بستن</button>
    </div>
  </div>
</div>

<!-- MODAL: UNDO HISTORY -->
<div class="modal-backdrop" id="modalUndo">
  <div class="modal">
    <div class="modal-header">
      <span class="modal-title">↩️ بازگردانی قرنطینه (Undo)</span>
      <button class="btn-ghost" onclick="closeModal('modalUndo')">✕</button>
    </div>
    <div class="modal-body">
      <p style="color:var(--muted); font-size:13px; margin-bottom:14px;">
        با کلیک روی بازگردانی هر تاریخچه، تمام فایل‌های منتقل‌شده به قرنطینه دقیقاً به مسیر اولیه خود برمی‌گردند.
      </p>
      <div id="undoList"></div>
    </div>
    <div class="modal-footer">
      <button class="btn" onclick="browseManualManifest()">انتخاب دستی فایل مانیفست...</button>
      <button class="btn" onclick="closeModal('modalUndo')">بستن</button>
    </div>
  </div>
</div>

<!-- MODAL: CONFIRM QUARANTINE -->
<div class="modal-backdrop" id="modalConfirmQ">
  <div class="modal">
    <div class="modal-header">
      <span class="modal-title">تایید انتقال به قرنطینه ایمن</span>
      <button class="btn-ghost" onclick="closeModal('modalConfirmQ')">✕</button>
    </div>
    <div class="modal-body" id="confirmQBody" style="font-size:14px; line-height:1.85;"></div>
    <div class="modal-footer">
      <button class="btn" onclick="closeModal('modalConfirmQ')">انصراف</button>
      <button class="btn btn-danger" onclick="executeQuarantine()">بله، به قرنطینه منتقل کن</button>
    </div>
  </div>
</div>

<!-- MODAL: HELP -->
<div class="modal-backdrop" id="modalHelp">
  <div class="modal">
    <div class="modal-header">
      <span class="modal-title">❓ راهنمای کوتاه استفاده</span>
      <button class="btn-ghost" onclick="closeModal('modalHelp')">✕</button>
    </div>
    <div class="modal-body" style="font-size:13.5px; line-height:1.9;">
      <p><strong>۱. قانون ایمنی:</strong> این برنامه هیچ فایلی را مستقیماً حذف (Delete) نمی‌کند. تکراری‌ها به پوشه <span class="ltr">_DRIVERADAR_QUARANTINE_</span> روی همان درایو منتقل می‌شوند (آنی و بدون کپی فیزیکی).</p>
      <p style="margin-top:10px;"><strong>۲. نجات موسیقی‌های Collect:</strong> پوشه راش اصلی را در «مسیرهای اصلی» و پوشه Collect را در «مسیرهای هدف پاک‌سازی» بگذارید. موسیقی‌ها و فایل‌های یکتا در تب «فایل‌های یکتای پوشه هدف» محافظت می‌شوند.</p>
      <p style="margin-top:10px;"><strong>۳. تریم پریمیر و نام دوربین:</strong> دو فایل هم‌نام با حجم یا محتوای متفاوت (مثل <span class="ltr">C0001.MP4</span> از دو روز مختلف یا کلیپ تریم‌شده پریمیر) هرگز تکراری حساب نمی‌شوند و فقط در بخش «همنام‌های مشکوک» برای نگاه دستی نمایش داده می‌شوند.</p>
      <p style="margin-top:10px;"><strong>۴. بازگردانی ۱-کلیک:</strong> از منوی بالا گزینه «بازگردانی قرنطینه (Undo)» را بزنید تا فایل‌ها دقیقاً سر جای قبلی برگردند.</p>
    </div>
    <div class="modal-footer">
      <button class="btn btn-primary" onclick="closeModal('modalHelp')">متوجه شدم</button>
    </div>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
const state = {
  roots: [],
  settings: { protect_enabled: true, min_mb: 1 },
  report: null,
  activeTab: 'dups',
  visibleLimit: 200,
  pollTimer: null,
};

function esc(str) {
  return String(str ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function showToast(msg, type = 'ok') {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = 'toast show' + (type === 'error' ? ' error' : type === 'warn' ? ' warn' : '');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove('show'), 4500);
}

async function api(url, body = null) {
  const opts = body !== null
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
    : { method: 'GET' };
  const res = await fetch(url, opts);
  const data = await res.json();
  if (!res.ok && data.error) throw new Error(data.error);
  return data;
}

// Keep-alive heartbeat so backend knows desktop window is open
setInterval(() => { fetch('/api/ping').catch(() => {}); }, 3000);

// Menus & Modals
function toggleMainMenu(e) {
  e.stopPropagation();
  closeAllRowMenus();
  document.getElementById('mainMenu').classList.toggle('open');
}

function closeAllRowMenus() {
  document.querySelectorAll('.row-dropdown.open').forEach(el => el.classList.remove('open'));
}

document.addEventListener('click', () => {
  document.getElementById('mainMenu').classList.remove('open');
  closeAllRowMenus();
});

function openModal(id) {
  document.getElementById('mainMenu').classList.remove('open');
  document.getElementById(id).classList.add('open');
}

function closeModal(id) {
  document.getElementById(id).classList.remove('open');
}

function setView(viewId) {
  document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
  document.getElementById(viewId).classList.add('active');
  updateBottomBar();
}

function goToSetup() {
  setView('viewSetup');
}

// Setup Roots
async function addRoot(role) {
  try {
    const res = await api('/api/browse-folder', { title: role === 'MASTER' ? 'انتخاب پوشه یا هارد اصلی (Master)' : 'انتخاب پوشه یا هارد هدف پاک‌سازی (Cleanup)' });
    if (!res.path) return;
    if (state.roots.some(r => r.path.toLowerCase() === res.path.toLowerCase())) {
      showToast('این مسیر قبلاً اضافه شده است.', 'warn');
      return;
    }
    state.roots.push({ path: res.path, role });
    renderRoots();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

function removeRoot(idx) {
  state.roots.splice(idx, 1);
  renderRoots();
}

function renderRoots() {
  const mList = document.getElementById('masterList');
  const cList = document.getElementById('cleanupList');
  const masters = state.roots.map((r, i) => ({ ...r, idx: i })).filter(r => r.role === 'MASTER');
  const cleanups = state.roots.map((r, i) => ({ ...r, idx: i })).filter(r => r.role === 'CLEANUP');

  mList.innerHTML = masters.length
    ? masters.map(r => `<div class="path-chip"><span class="path-chip-text ltr" title="${esc(r.path)}">${esc(r.path)}</span><button class="chip-del" onclick="removeRoot(${r.idx})" title="حذف">×</button></div>`).join('')
    : '<div class="path-empty">هنوز مسیر اصلی انتخاب نشده است</div>';

  cList.innerHTML = cleanups.length
    ? cleanups.map(r => `<div class="path-chip"><span class="path-chip-text ltr" title="${esc(r.path)}">${esc(r.path)}</span><button class="chip-del" onclick="removeRoot(${r.idx})" title="حذف">×</button></div>`).join('')
    : '<div class="path-empty">هنوز مسیر هدف انتخاب نشده است</div>';

  document.getElementById('settingsHint').textContent =
    `تنظیمات فعلی: حداقل حجم ${state.settings.min_mb} مگابایت • ${state.settings.protect_enabled ? 'محافظت از فایل‌های پروژه فعال است' : 'محافظت از فایل‌های پروژه غیرفعال است'} (قابل تغییر از منو)`;
}

// Settings
function openSettingsModal() {
  document.getElementById('optProtect').checked = state.settings.protect_enabled;
  document.getElementById('optMinMb').value = state.settings.min_mb;
  openModal('modalSettings');
}

function saveSettings() {
  const mb = parseFloat(document.getElementById('optMinMb').value);
  state.settings.min_mb = isNaN(mb) || mb < 0 ? 0 : mb;
  state.settings.protect_enabled = document.getElementById('optProtect').checked;
  renderRoots();
  closeModal('modalSettings');
  showToast('تنظیمات ذخیره شد.');
}

function openHelpModal() { openModal('modalHelp'); }

// Scan Flow
async function startScan() {
  if (!state.roots.length) {
    showToast('لطفاً حداقل یک پوشه یا درایو اضافه کنید.', 'warn');
    return;
  }
  try {
    await api('/api/scan/start', {
      roots: state.roots,
      protect_enabled: state.settings.protect_enabled,
      min_mb: state.settings.min_mb,
    });
    setView('viewScanning');
    startPolling('scan');
  } catch (err) {
    showToast(err.message, 'error');
  }
}

function startPolling(mode) {
  clearInterval(state.pollTimer);
  state.pollTimer = setInterval(async () => {
    try {
      const st = await api('/api/status');
      document.getElementById('scanPct').textContent = `${Math.round(st.percent)}%`;
      document.getElementById('scanStage').textContent = st.stage || 'در حال پردازش...';
      document.getElementById('scanFill').style.width = `${st.percent}%`;
      document.getElementById('scanFile').textContent = st.detail || '';

      if (!st.busy) {
        clearInterval(state.pollTimer);
        if (st.last_error) {
          showToast(st.last_error, 'error');
          setView(state.report ? 'viewResults' : 'viewSetup');
          return;
        }
        if (mode === 'scan') {
          await loadReport();
        } else if (mode === 'quarantine') {
          await loadReport();
          const r = st.last_result;
          if (r) {
            showToast(`✅ ${r.moved_count} فایل (${r.total_size_fmt}) به پوشه قرنطینه منتقل شد.`);
          }
        } else if (mode === 'rescue') {
          setView('viewResults');
          const r = st.last_result;
          if (r) showToast(`✅ ${r.copied} فایل یکتا در پوشه نجات کپی شد.`);
        } else if (mode === 'ffprobe') {
          await loadReport();
          switchResultTab('trims');
          showToast('مدت‌زمان ویدیوها استخراج شد.');
        } else if (mode === 'catalog_index') {
          setView(state.report ? 'viewResults' : 'viewSetup');
          await openCatalogModal();
          const r = st.last_result;
          if (r && !r.cancelled) showToast(`هارد با ${r.file_count} فایل (${r.total_size_fmt}) در بانک ثبت شد.`);
        } else if (mode === 'catalog_compare') {
          setView(state.report ? 'viewResults' : 'viewSetup');
          await openCatalogModal();
          renderOfflineMatches(st.last_result);
        } else if (mode === 'undo') {
          setView(state.report ? 'viewResults' : 'viewSetup');
          const r = st.last_result;
          if (r) showToast(`↩️ ${r.restored_count} از ${r.total_entries} فایل به مسیر اصلی بازگردانده شد.`);
        }
      }
    } catch (e) {
      clearInterval(state.pollTimer);
    }
  }, 350);
}

async function cancelOperation() {
  await api('/api/cancel', {});
  showToast('درخواست توقف ارسال شد...', 'warn');
}

async function loadReport() {
  const data = await api('/api/report');
  state.report = data;
  state.visibleLimit = 200;

  document.getElementById('cntDups').textContent = data.exact_duplicates.length.toLocaleString('fa-IR');
  document.getElementById('szDups').textContent = data.reclaimable_fmt;
  document.getElementById('cntUnique').textContent = data.unique_in_cleanup.length.toLocaleString('fa-IR');
  document.getElementById('cntTrims').textContent = data.suspected_trims.length.toLocaleString('fa-IR');
  document.getElementById('scanMetaInfo').textContent =
    `اسکن ${data.total_files_scanned.toLocaleString('fa-IR')} فایل (${data.total_bytes_fmt}) در ${data.elapsed_sec} ثانیه` +
    (data.protected_count ? ` • ${data.protected_count} فایل پروژه محافظت شد` : '');

  if (!data.has_both_roles) {
    document.getElementById('uniqueNoticeText').textContent =
      'حالت تک‌مسیر فعال بوده است. برای جدا کردن فایل‌های یکتای پوشه Collect (مثل موسیقی‌ها)، در صفحه اول یک مسیر اصلی و یک مسیر هدف انتخاب کنید.';
    document.getElementById('btnRescueUnique').style.display = 'none';
  } else {
    document.getElementById('uniqueNoticeText').textContent =
      'این فایل‌ها در پوشه هدف (Collect) بوده‌اند ولی در پوشه اصلی وجود ندارند (مثل موسیقی‌ها و افکت‌ها)؛ بنابراین هرگز قرنطینه نمی‌شوند.';
    document.getElementById('btnRescueUnique').style.display = 'inline-flex';
  }

  setView('viewResults');
  renderActiveTab();
}

function switchResultTab(tab) {
  state.activeTab = tab;
  state.visibleLimit = 200;
  document.getElementById('cardDups').classList.toggle('active', tab === 'dups');
  document.getElementById('cardUnique').classList.toggle('active', tab === 'unique');
  document.getElementById('cardTrims').classList.toggle('active', tab === 'trims');

  document.getElementById('panelDups').style.display = tab === 'dups' ? 'block' : 'none';
  document.getElementById('panelUnique').style.display = tab === 'unique' ? 'block' : 'none';
  document.getElementById('panelTrims').style.display = tab === 'trims' ? 'block' : 'none';

  renderActiveTab();
  updateBottomBar();
}

function loadMoreRows() {
  state.visibleLimit += 200;
  renderActiveTab();
}

function renderActiveTab() {
  if (!state.report) return;
  const q = document.getElementById('searchBox').value.trim().toLowerCase();

  if (state.activeTab === 'dups') {
    const items = state.report.exact_duplicates.filter(p =>
      !q || p.name.toLowerCase().includes(q) || p.master_path.toLowerCase().includes(q) || p.dup_path.toLowerCase().includes(q)
    );
    const tbody = document.getElementById('tbodyDups');
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="empty-state">هیچ فایل تکراری قطعی یافت نشد.</td></tr>`;
      document.getElementById('moreDups').style.display = 'none';
    } else {
      const slice = items.slice(0, state.visibleLimit);
      tbody.innerHTML = slice.map(p => `
        <tr>
          <td style="text-align:center;">
            <input type="checkbox" ${p.selected ? 'checked' : ''} onchange="togglePair(${p.idx}, this.checked)" />
          </td>
          <td>
            <div class="file-cell-name ltr" title="${esc(p.name)}">${esc(p.name)}</div>
            <div class="file-cell-meta">
              <span class="size-tag ltr">${esc(p.size_fmt)}</span>
              <span class="ltr" title="SHA-256">${esc(p.sha_short)}</span>
            </div>
          </td>
          <td>
            <div class="path-cell ltr" title="${esc(p.master_path)}">${esc(p.master_path)}</div>
          </td>
          <td>
            <div class="path-cell ltr" title="${esc(p.dup_path)}">${esc(p.dup_path)}</div>
            <div class="reason-mini">${esc(p.reason)}</div>
          </td>
          <td style="text-align:center;">
            <div class="row-menu-wrap">
              <button class="row-menu-btn" onclick="toggleRowMenu(event, ${p.idx})">⋮</button>
              <div class="row-dropdown" id="rm_${p.idx}">
                <button onclick="openPathInExplorer('${esc(p.master_path.replace(/\\/g, '\\\\'))}')">📂 باز کردن مسیر اصلی</button>
                <button onclick="openPathInExplorer('${esc(p.dup_path.replace(/\\/g, '\\\\'))}')">📂 باز کردن مسیر تکراری</button>
                <button onclick="swapPair(${p.idx})">⇄ جابه‌جایی اصلی و تکراری</button>
              </div>
            </div>
          </td>
        </tr>
      `).join('');
      document.getElementById('moreDups').style.display = items.length > state.visibleLimit ? 'block' : 'none';
    }
    const allSel = state.report.exact_duplicates.length > 0 && state.report.exact_duplicates.every(p => p.selected);
    document.getElementById('chkSelectAll').checked = allSel;
    updateBottomBar();
  }

  else if (state.activeTab === 'unique') {
    const items = state.report.unique_in_cleanup.filter(r =>
      !q || r.name.toLowerCase().includes(q) || r.path.toLowerCase().includes(q)
    );
    const tbody = document.getElementById('tbodyUnique');
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="empty-state">موردی برای نمایش وجود ندارد.</td></tr>`;
      document.getElementById('moreUnique').style.display = 'none';
    } else {
      const slice = items.slice(0, state.visibleLimit);
      tbody.innerHTML = slice.map(r => `
        <tr>
          <td class="file-cell-name ltr" title="${esc(r.name)}">${esc(r.name)}</td>
          <td class="ltr" style="color:var(--teal);">${esc(r.ext || '—')}</td>
          <td class="ltr">${esc(r.size_fmt)}</td>
          <td class="path-cell ltr" title="${esc(r.path)}">${esc(r.path)}</td>
          <td style="text-align:center;">
            <button class="row-menu-btn" title="باز کردن پوشه" onclick="openPathInExplorer('${esc(r.path.replace(/\\/g, '\\\\'))}')">📂</button>
          </td>
        </tr>
      `).join('');
      document.getElementById('moreUnique').style.display = items.length > state.visibleLimit ? 'block' : 'none';
    }
  }

  else if (state.activeTab === 'trims') {
    const items = state.report.suspected_trims.filter(t =>
      !q || t.filename.toLowerCase().includes(q) || t.larger_path.toLowerCase().includes(q) || t.smaller_path.toLowerCase().includes(q)
    );
    const tbody = document.getElementById('tbodyTrims');
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="4" class="empty-state">هیچ فایل همنام غیرهمسانی یافت نشد.</td></tr>`;
    } else {
      tbody.innerHTML = items.slice(0, 200).map(t => `
        <tr>
          <td>
            <div class="file-cell-name ltr">${esc(t.filename)}</div>
            <div class="reason-mini">نسبت حجم: ${t.size_ratio_pct}%</div>
          </td>
          <td style="color:var(--orange); font-size:12.5px;">${esc(t.diagnosis)}</td>
          <td>
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
              <span class="size-tag ltr" style="color:var(--teal);">${esc(t.larger_size_fmt)} ${t.larger_dur !== '—' ? '(' + t.larger_dur + ')' : ''}</span>
              <button class="row-menu-btn" title="باز کردن" onclick="openPathInExplorer('${esc(t.larger_path.replace(/\\/g, '\\\\'))}')">📂</button>
            </div>
            <div class="path-cell ltr" title="${esc(t.larger_path)}">${esc(t.larger_path)}</div>
          </td>
          <td>
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
              <span class="ltr" style="color:var(--muted);">${esc(t.smaller_size_fmt)} ${t.smaller_dur !== '—' ? '(' + t.smaller_dur + ')' : ''}</span>
              <button class="row-menu-btn" title="باز کردن" onclick="openPathInExplorer('${esc(t.smaller_path.replace(/\\/g, '\\\\'))}')">📂</button>
            </div>
            <div class="path-cell ltr" title="${esc(t.smaller_path)}">${esc(t.smaller_path)}</div>
          </td>
        </tr>
      `).join('');
    }
  }
}

function toggleRowMenu(e, idx) {
  e.stopPropagation();
  const target = document.getElementById('rm_' + idx);
  const wasOpen = target.classList.contains('open');
  closeAllRowMenus();
  if (!wasOpen) target.classList.add('open');
}

async function togglePair(idx, checked) {
  const item = state.report.exact_duplicates.find(p => p.idx === idx);
  if (item) item.selected = checked;
  await api('/api/pair/select', { idx, selected: checked });
  updateBottomBar();
}

async function toggleSelectAll(checked) {
  if (!state.report) return;
  state.report.exact_duplicates.forEach(p => p.selected = checked);
  await api('/api/pair/select-all', { selected: checked });
  renderActiveTab();
}

async function swapPair(idx) {
  closeAllRowMenus();
  await api('/api/pair/swap', { idx });
  await loadReport();
  showToast('جای نسخه اصلی و تکراری عوض شد.');
}

async function openPathInExplorer(path) {
  closeAllRowMenus();
  try {
    await api('/api/open-explorer', { path });
  } catch (e) {
    showToast(e.message, 'error');
  }
}

function formatBytesClient(b) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let v = b;
  for (const u of units) {
    if (v < 1024) return (u === 'GB' || u === 'TB' ? v.toFixed(2) : v.toFixed(1)) + ' ' + u;
    v /= 1024;
  }
  return v.toFixed(2) + ' PB';
}

function updateBottomBar() {
  const bar = document.getElementById('bottomBar');
  const inResults = document.getElementById('viewResults').classList.contains('active');
  if (!inResults || state.activeTab !== 'dups' || !state.report || !state.report.exact_duplicates.length) {
    bar.classList.remove('visible');
    return;
  }
  const sel = state.report.exact_duplicates.filter(p => p.selected);
  const bytes = sel.reduce((a, b) => a + b.size, 0);
  document.getElementById('bottomInfo').innerHTML =
    `انتخاب‌شده برای قرنطینه: <strong>${sel.length.toLocaleString('fa-IR')} فایل (<span class="ltr">${formatBytesClient(bytes)}</span>)</strong>`;
  document.getElementById('btnQuarantine').disabled = sel.length === 0;
  bar.classList.add('visible');
}

function confirmQuarantine() {
  const sel = state.report.exact_duplicates.filter(p => p.selected);
  const bytes = sel.reduce((a, b) => a + b.size, 0);
  document.getElementById('confirmQBody').innerHTML = `
    <p>تعداد <strong>${sel.length.toLocaleString('fa-IR')} فایل تکراری قطعی</strong> (مجموع حجم: <strong class="ltr" style="color:var(--yellow);">${formatBytesClient(bytes)}</strong>) به پوشه قرنطینه روی همان درایو منتقل می‌شوند.</p>
    <ul style="margin:12px 20px 0; color:var(--muted); font-size:13px;">
      <li>هیچ فایلی حذف دائم (Delete) نمی‌شود.</li>
      <li>قبل از انتقال هر فایل، سلامت نسخه اصلی مجدداً بررسی می‌شود.</li>
      <li>فایل بازگردانی ۱-کلیک (Undo) به‌طور خودکار ذخیره می‌شود.</li>
    </ul>
  `;
  openModal('modalConfirmQ');
}

async function executeQuarantine() {
  closeModal('modalConfirmQ');
  try {
    await api('/api/quarantine/run', {});
    setView('viewScanning');
    startPolling('quarantine');
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function rescueUniqueFiles() {
  if (!state.report || !state.report.unique_in_cleanup.length) {
    showToast('فایل یکتایی برای کپی وجود ندارد.', 'warn');
    return;
  }
  const dest = await api('/api/browse-folder', { title: 'انتخاب پوشه مقصد برای کپی فایل‌های یکتای نجات‌یافته' });
  if (!dest.path) return;
  await api('/api/rescue-unique', { dest_dir: dest.path });
  setView('viewScanning');
  startPolling('rescue');
}

async function exportCsv() {
  document.getElementById('mainMenu').classList.remove('open');
  if (!state.report) {
    showToast('ابتدا یک بررسی انجام دهید تا گزارش ساخته شود.', 'warn');
    return;
  }
  try {
    const res = await api('/api/export-csv', {});
    if (res.path) showToast(`گزارش اکسل ذخیره شد: ${res.path}`);
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function runFfprobe() {
  document.getElementById('mainMenu').classList.remove('open');
  if (!state.report || !state.report.suspected_trims.length) {
    showToast('در حال حاضر فایل همنام مشکوکی برای بررسی زمان وجود ندارد.', 'warn');
    return;
  }
  try {
    await api('/api/ffprobe-trims', {});
    setView('viewScanning');
    startPolling('ffprobe');
  } catch (err) {
    showToast(err.message, 'error');
  }
}

// Offline 14-Drive Catalog
async function openCatalogModal() {
  openModal('modalCatalog');
  const drives = await api('/api/catalog/drives');
  const box = document.getElementById('catalogDrivesList');
  if (!drives.length) {
    box.innerHTML = `<div class="path-empty">هنوز هیچ هاردی در بانک آفلاین ثبت نشده است.</div>`;
  } else {
    box.innerHTML = drives.map(d => `
      <div class="list-card">
        <div>
          <div style="font-weight:700; color:var(--teal);">${esc(d.drive_label)} <span style="font-size:11.5px; color:var(--muted); font-weight:400;">(${esc(d.hash_mode)})</span></div>
          <div style="font-size:12px; color:var(--muted);">${d.file_count.toLocaleString('fa-IR')} فایل • <span class="ltr">${esc(d.total_size_fmt)}</span> • ثبت: <span class="ltr">${esc(d.indexed_at)}</span></div>
        </div>
        <button class="btn btn-ghost" style="color:var(--red);" onclick="deleteCatalogDrive('${esc(d.drive_label)}')">حذف از بانک</button>
      </div>
    `).join('');
  }
}

async function indexDriveOffline() {
  const browse = await api('/api/browse-folder', { title: 'انتخاب هارد یا پوشه برای ثبت در بانک آفلاین' });
  if (!browse.path) return;
  const label = prompt('نام دقیق این هارد را بنویسید (مثلاً H6 یا H7 Backup):', browse.path.split(/[\\/]/).filter(Boolean).pop() || 'External Drive');
  if (!label || !label.trim()) return;
  closeModal('modalCatalog');
  await api('/api/catalog/index', {
    label: label.trim(),
    path: browse.path,
    full_sha: document.getElementById('optCatFullSha').checked,
  });
  setView('viewScanning');
  startPolling('catalog_index');
}

async function deleteCatalogDrive(label) {
  if (!confirm(`اطلاعات هارد «${label}» از بانک حذف شود؟ (فایل‌های واقعی دست نمی‌خورند)`)) return;
  await api('/api/catalog/delete', { label });
  openCatalogModal();
  showToast('از بانک حذف شد.');
}

async function compareOfflineCatalog() {
  const browse = await api('/api/browse-folder', { title: 'انتخاب هارد یا پوشه‌ای که می‌خواهید با بانک مقایسه شود (مثلاً Tr3)' });
  if (!browse.path) return;
  closeModal('modalCatalog');
  await api('/api/catalog/compare', { path: browse.path });
  setView('viewScanning');
  startPolling('catalog_compare');
}

function renderOfflineMatches(res) {
  const wrap = document.getElementById('catalogMatchesWrap');
  if (!res || !res.matches) { wrap.style.display = 'none'; return; }
  wrap.style.display = 'block';
  document.getElementById('catMatchSummary').textContent =
    `تطبیق یافته در بانک: ${res.matches.length.toLocaleString('fa-IR')} فایل (${res.matched_size_fmt}) • یکتا (نیاز به بکاپ): ${res.unmatched_count.toLocaleString('fa-IR')} فایل (${res.unmatched_size_fmt})`;
  const tbody = document.getElementById('tbodyCatMatches');
  tbody.innerHTML = res.matches.length
    ? res.matches.slice(0, 200).map(m => `
      <tr>
        <td class="file-cell-name ltr" title="${esc(m.local_path)}">${esc(m.name)}</td>
        <td class="ltr">${esc(m.size_fmt)}</td>
        <td style="color:var(--teal);">${esc(m.matched_drive)}</td>
        <td class="path-cell ltr" title="${esc(m.matched_path)}">${esc(m.matched_path)}</td>
      </tr>
    `).join('')
    : `<tr><td colspan="4" class="empty-state">هیچ فایل تکراری در بانک آفلاین پیدا نشد.</td></tr>`;
}

async function quarantineOfflineMatches() {
  if (!confirm('فایل‌های دارای تطبیق ۱۰۰٪ SHA-256 روی این هارد به پوشه قرنطینه منتقل شوند؟')) return;
  closeModal('modalCatalog');
  try {
    await api('/api/catalog/quarantine', {});
    setView('viewScanning');
    startPolling('quarantine');
  } catch (err) {
    showToast(err.message, 'error');
  }
}

// Undo History
async function openUndoModal() {
  openModal('modalUndo');
  const list = await api('/api/undo/list');
  const box = document.getElementById('undoList');
  if (!list.length) {
    box.innerHTML = `<div class="path-empty">هنوز هیچ عملیات قرنطینه‌ای ثبت نشده است.</div>`;
  } else {
    box.innerHTML = list.map(m => `
      <div class="list-card">
        <div>
          <div style="font-weight:700;">${m.moved_count.toLocaleString('fa-IR')} فایل • <span class="ltr" style="color:var(--yellow);">${esc(m.total_size_fmt)}</span></div>
          <div style="font-size:12px; color:var(--muted);">زمان: <span class="ltr">${esc(m.created_at)}</span></div>
        </div>
        <button class="btn btn-teal" onclick="runUndo('${esc(m.path.replace(/\\/g, '\\\\'))}')">↩ بازگردانی کامل</button>
      </div>
    `).join('');
  }
}

async function runUndo(path) {
  if (!confirm('همه فایل‌های این قرنطینه دقیقاً به مسیر اولیه خود برگردانده شوند؟')) return;
  closeModal('modalUndo');
  await api('/api/undo/run', { path });
  setView('viewScanning');
  startPolling('undo');
}

async function browseManualManifest() {
  const res = await api('/api/browse-manifest', {});
  if (res.path) runUndo(res.path);
}

async function shutdownApp() {
  if (!confirm('از برنامه خارج می‌شوید؟')) return;
  await fetch('/api/shutdown', { method: 'POST' }).catch(() => {});
  window.close();
  document.body.innerHTML = '<div style="display:flex;height:100vh;align-items:center;justify-content:center;color:#9898AA;font-size:16px;">برنامه با ایمنی بسته شد. می‌توانید این پنجره را ببندید.</div>';
}

// Init
renderRoots();
</script>
</body>
</html>
'''
