# DriveRadar Design System — Nocturnal Amethyst & Glass Studio (`DESIGN_SYSTEM.md`)

> **Visual Reference:** Inspired by the WinkAPI dark/light glassmorphic developer dashboard aesthetic, adapted proportionally for **DriveRadar** (a high-density Windows desktop archival radar & multi-drive orchestrator).
> **Non-Negotiable Constraints:**
> 1. **DO NOT modify typography family rules for `Vazirmatn`.** Keep the existing `Vazirmatn` font setup for Persian (`html[lang="fa"]`), `Inter`/`Segoe UI` for English, and `Cascadia Mono`/`Consolas` for monospace paths/hashes intact.
> 2. **Preserve desktop proportions and ergonomics.** Do NOT inflate paddings into marketing-hero sizes. Maintain compact desktop densities so 3–4 drive cards per row, KPI grids, and dense finding tables remain immediately scannable without excessive scrolling.
> 3. **Zero JS breakage.** Keep all existing DOM IDs, `data-action`, `data-i18n`, modal triggers, RTL/LTR Bidi `.ltr` wrappers, and event listeners intact.

---

## 1. Atmosphere & Color Tokens

Replace the flat `#0D0D10` + harsh yellow/teal palette with a **deep nocturnal obsidian-indigo canvas**, **subtle ambient violet radial halos**, **translucent frosted-glass cards**, and **luminous amethyst-violet (`#8B5CF6` / `#A855F7`) accents**.

### 1.1 CSS Custom Properties (`ui/style.css`)

```css
:root {
  /* Canvas & Ambient Backdrop (Dark Mode - Default) */
  --bg: #0B0A12;
  --bg-2: #100F1C;
  --panel: rgba(21, 19, 36, 0.78);
  --panel-solid: #151324;
  --panel-2: rgba(30, 27, 51, 0.84);
  --panel-hover: rgba(41, 36, 69, 0.90);
  --terminal-bg: #090811;

  /* Hairline & Luminous Borders */
  --line: rgba(255, 255, 255, 0.08);
  --line-soft: rgba(255, 255, 255, 0.05);
  --line-hover: rgba(168, 85, 247, 0.45);
  --line-featured: rgba(168, 85, 247, 0.72);

  /* Typography Colors */
  --text: #F5F4FA;
  --muted: #9A96B2;
  --dim: #676380;

  /* Primary Brand Accent — Amethyst / Electric Violet */
  --accent: #8B5CF6;
  --accent-vivid: #A855F7;
  --accent-deep: #7C3AED;
  --accent-soft: rgba(139, 92, 246, 0.14);
  --accent-gradient: linear-gradient(135deg, #9333EA 0%, #7C3AED 100%);
  --accent-gradient-hover: linear-gradient(135deg, #A855F7 0%, #8B5CF6 100%);
  --accent-glow: 0 4px 20px rgba(139, 92, 246, 0.36), inset 0 1px 0 rgba(255, 255, 255, 0.22);
  --accent-glow-hover: 0 6px 28px rgba(168, 85, 247, 0.52), inset 0 1px 0 rgba(255, 255, 255, 0.28);

  /* Legacy Variable Aliases (mapped cleanly so existing rules never break) */
  --yellow: #A855F7;
  --teal: #34D399;

  /* Semantic Status Colors */
  --ok: #34D399;
  --ok-bg: rgba(16, 185, 129, 0.12);
  --ok-border: rgba(52, 211, 153, 0.32);

  --warn: #FBBF24;
  --warn-bg: rgba(245, 158, 11, 0.12);
  --warn-border: rgba(251, 191, 36, 0.32);

  --danger: #FB7185;
  --danger-bg: rgba(244, 63, 94, 0.12);
  --danger-border: rgba(251, 113, 133, 0.32);

  --info: #C4B5FD;
  --info-bg: rgba(139, 92, 246, 0.14);
  --info-border: rgba(168, 85, 247, 0.34);

  /* Proportional Desktop Radii */
  --radius-card: 14px;
  --radius-inner: 10px;
  --radius-control: 9px;
  --radius-pill: 9999px;
  --radius: 9px;

  /* Elevation & Glass */
  --glass-blur: blur(14px);
  --shadow-card: 0 10px 30px rgba(4, 3, 12, 0.45);
  --shadow-card-hover: 0 14px 36px rgba(139, 92, 246, 0.14), 0 8px 24px rgba(4, 3, 12, 0.55);
  --shadow-modal: 0 24px 70px rgba(3, 2, 10, 0.78);
  --ease-smooth: cubic-bezier(0.22, 1, 0.36, 1);

  --mono: "Cascadia Mono", "Consolas", "SFMono-Regular", monospace;
}

/* Optional Crisp Lavender-White Light Theme (inspired by WinkAPI Light Mode) */
html[data-theme="light"] {
  --bg: #F6F5FC;
  --bg-2: #EFEDF8;
  --panel: rgba(255, 255, 255, 0.88);
  --panel-solid: #FFFFFF;
  --panel-2: #F3F1FA;
  --panel-hover: #EAE6F7;
  --terminal-bg: #141224;

  --line: rgba(20, 18, 38, 0.09);
  --line-soft: rgba(20, 18, 38, 0.05);
  --line-hover: rgba(124, 58, 237, 0.40);
  --line-featured: rgba(124, 58, 237, 0.65);

  --text: #151326;
  --muted: #5C5875;
  --dim: #8A86A3;

  --accent: #7C3AED;
  --accent-vivid: #8B5CF6;
  --accent-deep: #6D28D9;
  --accent-soft: rgba(124, 58, 237, 0.10);
  --yellow: #7C3AED;
  --teal: #059669;

  --ok: #059669;
  --ok-bg: rgba(16, 185, 129, 0.10);
  --ok-border: rgba(5, 150, 105, 0.28);

  --warn: #D97706;
  --warn-bg: rgba(245, 158, 11, 0.10);
  --warn-border: rgba(217, 119, 6, 0.28);

  --danger: #E11D48;
  --danger-bg: rgba(225, 29, 72, 0.10);
  --danger-border: rgba(225, 29, 72, 0.28);

  --info: #6D28D9;
  --info-bg: rgba(124, 58, 237, 0.10);
  --info-border: rgba(124, 58, 237, 0.28);

  --shadow-card: 0 6px 22px rgba(25, 20, 60, 0.06);
  --shadow-card-hover: 0 12px 28px rgba(124, 58, 237, 0.12);
}
```

### 1.2 Ambient Radial Halos (Signature Background Atmosphere)

Apply a fixed, pointer-events-none ambient glow layer behind the entire app so cards float over subtle purple/indigo light pools without hurting text contrast:

```css
body {
  position: relative;
  background-color: var(--bg);
  overflow-x: hidden;
}

body::before {
  content: "";
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 0;
  background:
    radial-gradient(720px circle at 88% -4%, rgba(139, 92, 246, 0.17), transparent 64%),
    radial-gradient(640px circle at 8% 104%, rgba(124, 58, 237, 0.13), transparent 62%),
    radial-gradient(520px circle at 16% 14%, rgba(56, 189, 248, 0.05), transparent 60%);
}

html[data-theme="light"] body::before {
  background:
    radial-gradient(760px circle at 86% -4%, rgba(139, 92, 246, 0.11), transparent 65%),
    radial-gradient(620px circle at 10% 102%, rgba(168, 85, 247, 0.08), transparent 62%);
}

.topbar, main, .footer, .toast-stack {
  position: relative;
  z-index: 1;
}
```

---

## 2. Typography & Proportional Scale (Keep `Vazirmatn` Untouched)

- **Font Stack:** Leave existing `@font-face` and Google Fonts `Vazirmatn` declarations completely unchanged.
- **Scale & Density (Desktop Utility Proportions):**
  - Body text: `13.5px` (`line-height: 1.55`)
  - Section Heading (`h1`): `19px` (`font-weight: 800`)
  - Subheading / Description (`.sub`): `12.5px` (`color: var(--muted)`)
  - Card Heading (`h2`, `.drive-title`): `14.5px`–`15px` (`font-weight: 700`)
  - KPI Stat Number (`.stat-value`): `20px` (`font-weight: 800`, `font-variant-numeric: tabular-nums`)
  - Eyebrow / Micro-tag: `11px` (`font-weight: 600`, `color: var(--accent-vivid)`) with signature WinkAPI `//` prefix where appropriate.
  - Technical values (paths, serial numbers, sizes, SHA-256): Always keep `.ltr` (`direction: ltr; unicode-bidi: isolate; font-family: var(--mono);`).

---

## 3. Component Recipes

### 3.1 Topbar & Brand Mark
- **Topbar:** `height: 58px`, `padding: 0 22px`, `background: rgba(11, 10, 18, 0.82)`, `backdrop-filter: blur(16px)`, `border-bottom: 1px solid var(--line)`.
- **Brand Mark (`.brand-dot`):** Transform from plain text dot into WinkAPI's signature rounded violet squircle badge:
  ```css
  .brand-dot {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border-radius: 8px;
    background: var(--accent-gradient);
    color: #FFFFFF;
    font-size: 14px;
    box-shadow: 0 0 18px rgba(139, 92, 246, 0.48);
  }
  .brand-ver {
    background: var(--accent-soft);
    color: var(--info);
    border: 1px solid var(--info-border);
    border-radius: var(--radius-pill);
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
  }
  ```
- **Theme Toggle Button:** Add a compact moon/sun icon button (`#themeToggleBtn`) in `.top-actions` (`border-radius: var(--radius-pill)`, `width: 34px; height: 34px`) that toggles `data-theme="dark" | "light"` on `<html>` and persists in `localStorage`.

### 3.2 Navigation Tabs (Pill-Segmented Bar)
- Style the top 4-tab bar as a frosted pill track (`background: var(--panel)`, `border: 1px solid var(--line)`, `border-radius: 12px`, `padding: 4px`, `gap: 4px`):
  - Inactive tab: `color: var(--muted)`, `border-radius: 9px`, `padding: 7px 14px`, `transition: all 160ms var(--ease-smooth)`.
  - Hover tab: `color: var(--text)`, `background: rgba(255, 255, 255, 0.04)`.
  - Active tab: `background: var(--accent-soft)`, `color: #FFFFFF` (or `var(--accent-deep)` in light mode), `border: 1px solid var(--line-hover)`, `box-shadow: 0 2px 12px rgba(139, 92, 246, 0.18)`.
  - Tab counter badge: `border-radius: var(--radius-pill)`, `padding: 1px 7px`, `font-size: 11px`.

### 3.3 Buttons & Luminous Hover Effects
- **Base `.btn`:** `border-radius: var(--radius-control)`, `padding: 7px 13px`, `font-size: 13px`, `font-weight: 600`, `border: 1px solid var(--line)`, `background: var(--panel-2)`, `transition: all 180ms var(--ease-smooth)`.
  - Hover: `border-color: var(--line-hover)`, `background: var(--panel-hover)`, `transform: translateY(-1px)`.
- **Primary `.btn.accent` (WinkAPI Glowing Violet CTA):**
  ```css
  .btn.accent {
    background: var(--accent-gradient);
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 0.16);
    box-shadow: var(--accent-glow);
  }
  .btn.accent:hover:not(:disabled) {
    background: var(--accent-gradient-hover);
    border-color: rgba(255, 255, 255, 0.28);
    box-shadow: var(--accent-glow-hover);
    transform: translateY(-1px);
  }
  ```
- **Secondary `.btn.ghost`:** `background: rgba(255, 255, 255, 0.03)`, `border: 1px solid var(--line)`. Hover: `border-color: var(--line-hover)`, `background: var(--accent-soft)`.
- **Danger `.btn.danger`:** `background: var(--danger-bg)`, `color: var(--danger)`, `border: 1px solid var(--danger-border)`. Hover: `background: rgba(244, 63, 94, 0.22)`, `box-shadow: 0 0 18px rgba(244, 63, 94, 0.25)`.

### 3.4 Glass Cards, Featured Highlight & Hover Sheen
- **`.panel`, `.drive-card`, `.stat-card`, `.finding-card`, `.batch-card`:**
  ```css
  .panel, .drive-card, .stat-card, .batch-card {
    background: var(--panel);
    backdrop-filter: var(--glass-blur);
    border: 1px solid var(--line);
    border-radius: var(--radius-card);
    box-shadow: var(--shadow-card);
    transition: border-color 180ms var(--ease-smooth), box-shadow 200ms var(--ease-smooth), transform 180ms var(--ease-smooth), background-color 180ms ease;
  }
  .drive-card:hover, .stat-card:hover, .batch-card:hover {
    border-color: var(--line-hover);
    box-shadow: var(--shadow-card-hover);
    transform: translateY(-2px);
  }
  ```
- **Featured / Active Card Glow (WinkAPI Pricing-Card Halo):**
  - Online drives (`.drive-card.online`), actively scanning drives (`.drive-card.scanning`), ready execution batches (`.batch-card.ready`), and the primary Reclaimable Space KPI card get:
    ```css
    .drive-card.online, .batch-card.ready {
      border-color: rgba(139, 92, 246, 0.34);
      background:
        radial-gradient(260px circle at 50% 0%, rgba(139, 92, 246, 0.10), transparent 70%),
        var(--panel);
    }
    .drive-card.scanning {
      border-color: var(--line-featured);
      box-shadow: 0 0 32px rgba(139, 92, 246, 0.22), var(--shadow-card);
    }
    ```

### 3.5 Status Pills & Segmented Capacity Bars
- **Status Badges (`.badge`, `.pill`):**
  - Always `border-radius: var(--radius-pill)`, `padding: 3px 9px`, `font-size: 11px`, `font-weight: 700`.
  - `.badge.online` / `.pill.ok`: `background: var(--ok-bg); color: var(--ok); border-color: var(--ok-border);`
  - `.badge.warn` / `.pill.warn`: `background: var(--warn-bg); color: var(--warn); border-color: var(--warn-border);`
  - `.badge.danger` / `.pill.danger`: `background: var(--danger-bg); color: var(--danger); border-color: var(--danger-border);`
  - `.badge.pending` / `.pill.yellow` / `.badge.dim`: `background: var(--info-bg); color: var(--info); border-color: var(--info-border);`
- **Capacity Progress Bar (`.bar` & `.bar-fill`):**
  - Rounded pill track (`height: 8px; border-radius: var(--radius-pill); background: rgba(255, 255, 255, 0.06); border: 1px solid var(--line-soft);`).
  - Fill: `background: linear-gradient(90deg, #7C3AED 0%, #A855F7 100%); box-shadow: 0 0 10px rgba(168, 85, 247, 0.4); border-radius: var(--radius-pill);` (shifts to `--warn` above `85%` and `--danger` above `93%`).

### 3.6 Terminal Code Boxes (`#mapModalBody`, `#briefPreview`) & Modals
- **Terminal / Tree-Map Frame:**
  - Deep obsidian inner surface `background: var(--terminal-bg)`, `border: 1px solid rgba(139, 92, 246, 0.24)`, `border-radius: var(--radius-inner)`, `padding: 14px 16px`, `color: #E4E2F0`.
  - Header bar inside `#mapModal` and `#briefPreviewWrap` styled like WinkAPI's code-window bar (`background: rgba(255, 255, 255, 0.03); border-bottom: 1px solid var(--line);`) with decorative subtle status dots and action buttons.
- **Modals & Topbar Activity Shade (`#scanQueueShade`, `.modal`):**
  - `background: var(--panel-solid)`, `border: 1px solid rgba(168, 85, 247, 0.28)`, `border-radius: 16px`, `box-shadow: var(--shadow-modal)`.
  - Backdrop: `background: rgba(5, 4, 12, 0.76); backdrop-filter: blur(8px);`.
- **Corner `⋮` Card Menu & Top `☰` Menu Dropdown:**
  - `background: var(--panel-solid)`, `border: 1px solid rgba(168, 85, 247, 0.28)`, `border-radius: 12px`, `box-shadow: 0 18px 44px rgba(0, 0, 0, 0.65)`, `padding: 6px`.
  - Menu items have `border-radius: 8px` and hover into `background: var(--accent-soft); color: #FFFFFF;`.

---

## 4. Implementation Checklist for Agent

1. Apply all color, glass-blur, radial-halo, border-radius, glow, and hover-transition tokens in `ui/style.css` without altering `Vazirmatn` font declarations or desktop font sizes/paddings.
2. Add a Dark/Light theme toggle button (`#themeToggleBtn`) in `.top-actions` in `ui/index.html` and wire persistence (`localStorage.getItem("driveradar_theme")`) in `ui/app.js`.
3. Update `.brand-dot` in `ui/index.html` / `ui/style.css` to the rounded luminous violet radar badge.
4. Update the 4 SVG preview files in `docs/screenshots/` (`fleet.svg`, `findings.svg`, `ai-bridge.svg`, `queue.svg`) to match the new nocturnal amethyst-violet glass palette.
5. Run `pytest -v` and verify zero regressions across all backend and API tests.
