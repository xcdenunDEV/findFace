---
name: "FindFace Lokal"
description: "Galeri Kunsthalle — glare-free offline face archive and automated photo sorting workstation"
colors:
  signal-cobalt: "#1d4ed8"
  cobalt-deep: "#1e40af"
  cobalt-wash: "#e8effe"
  cobalt-rule: "#93b4fa"
  verified-emerald: "#15803d"
  emerald-wash: "#e6f6ec"
  emerald-rule: "#86d6a2"
  alert-crimson: "#b91c1c"
  crimson-wash: "#fdecec"
  crimson-rule: "#f0a7a7"
  caution-ochre: "#b45309"
  ochre-wash: "#fef4dd"
  alabaster-canvas: "#f2f3f0"
  gallery-paper: "#fafbf9"
  plinth-white: "#ffffff"
  stone-recess: "#ebede9"
  stone-hover: "#e6e9e4"
  hairline-mist: "#d8dbd6"
  ledger-rule: "#bfc5bc"
  ink-primary: "#14171a"
  slate-body: "#414850"
  graphite-muted: "#586069"
  charcoal-rail: "#14171a"
  rail-slate: "#1b1f25"
  rail-elevated: "#232830"
  rail-hairline: "#2a3038"
  rail-alabaster: "#f3f4f2"
  rail-pewter: "#b7bfc9"
  rail-ash: "#9099a6"
typography:
  view-title:
    fontFamily: '"Schibsted Grotesk", "Segoe UI", system-ui, -apple-system, sans-serif'
    fontSize: "23px"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.025em"
  telemetry:
    fontFamily: '"Schibsted Grotesk", "Segoe UI", system-ui, -apple-system, sans-serif'
    fontSize: "20px"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.025em"
    fontFeature: '"tnum"'
  modal-title:
    fontFamily: '"Schibsted Grotesk", "Segoe UI", system-ui, -apple-system, sans-serif'
    fontSize: "17px"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.02em"
  section-title:
    fontFamily: '"Schibsted Grotesk", "Segoe UI", system-ui, -apple-system, sans-serif'
    fontSize: "14.5px"
    fontWeight: 700
    lineHeight: 1.35
    letterSpacing: "-0.015em"
  body:
    fontFamily: '"Schibsted Grotesk", "Segoe UI", system-ui, -apple-system, sans-serif'
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.48
    letterSpacing: "0em"
  control:
    fontFamily: '"Schibsted Grotesk", "Segoe UI", system-ui, -apple-system, sans-serif'
    fontSize: "13px"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "0em"
  label:
    fontFamily: '"Schibsted Grotesk", "Segoe UI", system-ui, -apple-system, sans-serif'
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "0em"
    fontFeature: '"tnum"'
  badge:
    fontFamily: '"Schibsted Grotesk", "Segoe UI", system-ui, -apple-system, sans-serif'
    fontSize: "11px"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "0em"
    fontFeature: '"tnum"'
  mono:
    fontFamily: '"JetBrains Mono", Consolas, monospace'
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.45
    letterSpacing: "0em"
    fontFeature: '"tnum"'
rounded:
  badge: "4px"
  sm: "6px"
  md: "8px"
  modal: "12px"
  pill: "999px"
  full: "50%"
spacing:
  xs: "4px"
  sm: "8px"
  grid: "10px"
  md: "14px"
  lg: "18px"
  xl: "24px"
  group: "26px"
components:
  button-primary:
    backgroundColor: "{colors.signal-cobalt}"
    textColor: "{colors.plinth-white}"
    typography: "{typography.control}"
    rounded: "{rounded.sm}"
    padding: "8px 14px"
  button-primary-hover:
    backgroundColor: "{colors.cobalt-deep}"
  button-secondary:
    backgroundColor: "{colors.plinth-white}"
    textColor: "{colors.ink-primary}"
    typography: "{typography.control}"
    rounded: "{rounded.sm}"
    padding: "8px 14px"
  button-secondary-hover:
    backgroundColor: "{colors.stone-hover}"
  button-rail:
    backgroundColor: "{colors.rail-elevated}"
    textColor: "{colors.rail-alabaster}"
    typography: "{typography.control}"
    rounded: "{rounded.sm}"
    padding: "6px 11px"
  button-danger-outline:
    backgroundColor: "{colors.plinth-white}"
    textColor: "{colors.alert-crimson}"
    typography: "{typography.control}"
    rounded: "{rounded.sm}"
    padding: "8px 14px"
  button-danger-outline-hover:
    backgroundColor: "{colors.crimson-wash}"
  nav-item:
    backgroundColor: "transparent"
    textColor: "{colors.rail-pewter}"
    rounded: "{rounded.sm}"
    padding: "9px 11px"
  nav-item-active:
    backgroundColor: "{colors.rail-elevated}"
    textColor: "{colors.plinth-white}"
  segmented-item:
    backgroundColor: "transparent"
    textColor: "{colors.slate-body}"
    typography: "{typography.label}"
    padding: "5px 10px"
  segmented-item-active:
    backgroundColor: "{colors.ink-primary}"
    textColor: "{colors.plinth-white}"
  person-chip:
    backgroundColor: "{colors.plinth-white}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.pill}"
    padding: "4px 12px 4px 5px"
  person-chip-selected:
    backgroundColor: "{colors.cobalt-wash}"
    textColor: "{colors.signal-cobalt}"
  input-search:
    backgroundColor: "{colors.stone-recess}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.sm}"
    height: "36px"
    padding: "0 12px"
  input-search-focus:
    backgroundColor: "{colors.plinth-white}"
  input-field:
    backgroundColor: "{colors.plinth-white}"
    textColor: "{colors.ink-primary}"
    typography: "{typography.control}"
    rounded: "{rounded.sm}"
    height: "33px"
    padding: "6px 9px"
  telemetry-cell:
    backgroundColor: "{colors.gallery-paper}"
    textColor: "{colors.ink-primary}"
    padding: "11px 16px"
  surface-card:
    backgroundColor: "{colors.gallery-paper}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.md}"
    padding: "18px"
  photo-card:
    backgroundColor: "{colors.stone-recess}"
    textColor: "{colors.plinth-white}"
    rounded: "{rounded.sm}"
  modal-dialog:
    backgroundColor: "{colors.gallery-paper}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.modal}"
    width: "580px"
---

# Design System: FindFace Lokal

## Overview

**Creative North Star: "Galeri Kunsthalle"**

FindFace Lokal treats local face recognition and large-scale photo sorting like a Swiss exhibition catalog paired with Kunsthalle wayfinding signage. Built for mixed day-and-night desktop curation across thousands of local event photographs, the interface pairs a solid charcoal instrument rail with a calm, glare-free alabaster workspace so photographic subjects—not interface chrome—carry the color weight of the screen.

Every surface earns its boundary through disciplined 1px architectural lines, clear tonal stepping, and crisp tabular numbers rather than decorative soft drop shadows or glossy consumer-cloud pills. The system explicitly rejects generic gray-and-blue cloud gallery clones, stacked shadow cards, bottom-of-page pagination traps, emoji icons, and CDN-hosted webfonts. All typography, icons, and inspection tools are self-hosted and engineered for immediate offline scanning, rapid face verification in the darkroom lightbox, and predictable folder sorting.

**Key Characteristics:**
- Polarized two-tone workstation pairing a solid Charcoal Rail (`#14171a`) with a glare-free Alabaster Canvas (`#f2f3f0`) and Gallery Paper (`#fafbf9`) panels.
- Single Signal Cobalt (`#1d4ed8`) accent reserved for primary actions, active selections, focus outlines, scan progress, and matched face badges.
- Flat architectural hierarchy built on 1px hairline rules (`#d8dbd6`, `#bfc5bc`) and 1.5px Ink Primary (`#14171a`) folder dividers, reserving elevation shadows strictly for modals and toasts.
- Self-hosted offline typography pairing variable `Schibsted Grotesk` with tabular figures (`tnum`) and `JetBrains Mono` strictly for file paths, formulas, and pixel dimensions.
- Top-anchored workflow ergonomics keeping archive telemetry, horizontal portrait filters, view-size controls (`50 | 100 | 200 | Tampilkan semua`), and pagination reachable without scrolling.

## Colors

A restrained architectural light-and-charcoal palette calibrated for long curation sessions in mixed ambient light, punctuated by a single cobalt action voice and high-contrast semantic status tones.

### Primary
- **Signal Cobalt** (`#1d4ed8`): Primary action buttons, active filter borders and text, gallery face-match badges, progress bar fills, text selection foreground, caret color, active nav badge fill, and `:focus-visible` outlines.
- **Cobalt Deep** (`#1e40af`): Hover fill and border state for primary buttons.
- **Cobalt Wash** (`#e8effe`): Selected person filter chips, selected checklist rows, active scan banner background, dropzone dragover tint, badge-pill fill, and text selection highlight.
- **Cobalt Rule** (`#93b4fa`): Border accent for the global scan banner and secondary spinner ring.

### Secondary
- **Verified Emerald** (`#15803d`): Verified face match badges in the lightbox, matched face-box label background, and export success heading.
- **Emerald Wash** (`#e6f6ec`): Background tint for verified face cards in the lightbox sidebar and the sort export success card.
- **Emerald Rule** (`#86d6a2`): 1px border framing verified face cards, similarity badges, and export success surfaces.
- **Alert Crimson** (`#b91c1c`): Destructive outline button text, required field asterisks, danger badge text, and inline error messages.
- **Crimson Wash** (`#fdecec`): Hover surface for destructive buttons, missing-folder danger badges, and inline error boxes.
- **Crimson Rule** (`#f0a7a7`): Default 1px border for destructive outline buttons and inline alert boxes.
- **Caution Ochre** (`#b45309`): Unrecognized face status text and active selection border on unmatched lightbox face cards.
- **Ochre Wash** (`#fef4dd`): Background pill for unrecognized (`Belum dikenal`) face status tags.

### Neutral
- **Alabaster Canvas** (`#f2f3f0`): Global workspace background (`--bg`) and modal footer trough, preventing stark pure-white glare across large monitors.
- **Gallery Paper** (`#fafbf9`): Primary panel surface (`--surface`) for the topbar, telemetry strip, people filter wrapper, sticky gallery toolbar, cards, lightbox sidebar, and modal dialogs.
- **Plinth White** (`#ffffff`): Crisp foreground ground (`--surface-pure`) strictly for interactive controls—secondary buttons, text inputs, selects, person filter chips, and active focus states.
- **Stone Recess** (`#ebede9`): Recessed neutral (`--surface-subtle`) for search box default fill, segmented control track, photo card placeholder ground, skeleton tiles, and inline code chips.
- **Stone Hover** (`#e6e9e4`): Subtle hover fill (`--surface-hover`) for secondary buttons, unselected segmented options, tree rows, and icon buttons.
- **Hairline Mist** (`#d8dbd6`): Standard 1px structural border (`--border`) dividing cards, topbar, telemetry cells, toolbar, and photo frames.
- **Ledger Rule** (`#bfc5bc`): Stronger 1px control border (`--border-strong`) for inputs, selects, segmented frames, secondary buttons, pagination buttons, dashed dropzones, and scrollbar thumbs.
- **Ink Primary** (`#14171a`): Primary typography, active segmented control background, photo-card hover border, and 1.5px activity folder group divider rule.
- **Slate Body** (`#414850`): Secondary body copy, unselected segmented labels, checkbox captions, folder statistics, and scan file subtitles.
- **Graphite Muted** (`#586069`): Supporting metadata, placeholder text, telemetry labels, uppercase lightbox section labels, and file paths.
- **Charcoal Rail** (`#14171a`): Solid dark background for the 248px left navigation rail and default floating toast surface.
- **Rail Slate** (`#1b1f25`): Dark card container for the similarity threshold panel, offline AI model status box, and inactive nav badges inside the sidebar.
- **Rail Elevated** (`#232830`): Active sidebar navigation item fill and dark rail button default background.
- **Rail Hairline** (`#2a3038`): 1px dark divider separating the brand block, sidebar sections, and rail card borders.
- **Rail Alabaster** (`#f3f4f2`): Primary readable foreground text on dark rail surfaces.
- **Rail Pewter** (`#b7bfc9`): Default navigation item labels and rail panel titles.
- **Rail Ash** (`#9099a6`): Secondary captions, range slider hints, inactive nav icons, and model status subtitles inside the sidebar.

### Named Rules
**The Single Signal Accent Rule.** Signal Cobalt (`#1d4ed8`) is reserved exclusively for primary actions, active multi-select filters, focus rings, live scan progress, and matched face pills on photographs; neutral workspace switches such as segmented view-size controls use Ink Primary (`#14171a`) so blue never dilutes into background noise.

**The Anti-Glare Alabaster Rule.** All primary workspace zones sit on Alabaster Canvas (`#f2f3f0`) with Gallery Paper (`#fafbf9`) containers, reserving Plinth White (`#ffffff`) strictly for interactive inputs, selects, and buttons so long day-and-night archive sessions remain glare-free.

**The Polarized Rail Rule.** Persistent navigation, similarity threshold calibration, and local AI model health stay anchored inside the solid Charcoal Rail (`#14171a`), creating an unmistakable structural boundary between workstation instruments and the photographic catalog.

## Typography

**Display & Body Font:** `Schibsted Grotesk` (self-hosted Latin & Latin-Ext variable WOFF2, weights `400–700`, fallback `"Segoe UI", system-ui, -apple-system, sans-serif`). Geometric clarity with tight negative tracking on bold headings gives Indonesian interface copy strong editorial authority at compact desktop sizes.

**Mono Font:** `JetBrains Mono` (self-hosted WOFF2, weights `400–500`, fallback `Consolas, monospace`). Reserved exclusively for Windows file paths, folder export formulas, keyboard hints (`/`), and crop pixel dimensions.

### Hierarchy
- **View Title** (`700`, `23px`, line-height `1.25`, tracking `-0.025em`): Primary view headings (`Orang & Wajah`, `Folder Sumber & Pemindaian`, `Sortir Foto ke Folder Otomatis`), paired with supporting copy capped at `68ch`.
- **Telemetry** (`700`, `20px`, line-height `1.25`, tracking `-0.025em`, `tnum`): Archive metrics in the four-cell top telemetry strip (`Total Foto Terindeks`, `Foto Cocok Wajah`, `Wajah Terdeteksi`, `Orang Terdaftar`).
- **Modal Title** (`700`, `17px`, line-height `1.3`, tracking `-0.02em`): Dialog headers for registering people and cropping face references.
- **Section Title** (`700`, `14.5px`, line-height `1.35`, tracking `-0.015em`): Activity folder group headers, card headings, source folder names, and brand title (`15px`).
- **Body** (`400`, `14px`, line-height `1.48`, tracking `0em`): Default document copy and empty-state guidance (`max-width: 52ch`).
- **Control** (`600`, `13px`, line-height `1.25`, tracking `0em`): Buttons, inputs, selects, toast copy, and navigation items (`13.5px` at weight `500`, `600` when active).
- **Label** (`600`, `12px`, line-height `1.3`, `tnum`): Telemetry captions, segmented button text, folder count badges, sidebar card titles, and uppercase lightbox section headers (`letter-spacing: 0.05em`).
- **Badge** (`600`, `11px`, line-height `1.3`, `tnum`): Sidebar nav counters, photo card face pills, lightbox similarity pills, and status tags.
- **Mono** (`400`, `12px`, line-height `1.45`, `tnum`): Path inputs (`12.5px`), export folder formula (`12.5px`), folder paths (`12px`), lightbox file paths (`11px`), crop pixel dimensions (`12px`), and keyboard hint (`11px`).

### Named Rules
**The Tabular Ledger Rule.** Every numeric indicator—archive counts, page ranges, similarity percentages, reference quotas, and pixel dimensions—enforces `font-variant-numeric: tabular-nums` (`tnum`) so columns and live scan counters never shift horizontally while updating.

**The Honest Monospace Rule.** `JetBrains Mono` appears solely on machine-literal values (Windows paths, folder formulas, pixel dimensions, and the `/` search shortcut) and never as decorative technical styling on headings or prose.

## Layout

FindFace Lokal operates as a sticky two-column desktop workstation: a fixed `248px` (`--sidebar-w`) full-height navigation rail on the left and a fluid main canvas constrained to `max-width: 1640px` centered inside the workspace. A sticky `58px` (`--topbar-h`) topbar anchors global search (`max-width: 520px`) alongside primary actions (`Pindai Foto` and `Daftarkan Orang`).

Inside the Gallery view, vertical rhythm follows a four-band catalog sequence: a 4-column unified telemetry strip (`stats-strip`), a horizontal portrait filter strip (`people-strip`) with a `28px` right-edge linear alpha fade mask, a sticky top gallery toolbar (`top: 58px`, `z-index: 20`) combining folder dropdowns, matched-only filter, view-size switcher (`50 | 100 | 200 | Tampilkan semua`), and top pagination controls, followed by activity folder groups (`margin-bottom: 26px`) holding responsive 4:3 photo grids (`repeat(auto-fill, minmax(200px, 1fr))`, `10px` gap). Bottom pagination is deliberately omitted.

- **Secondary view grids:** People profiles use `repeat(auto-fill, minmax(292px, 1fr))` with `12px` gaps; Sort view splits `1.15fr 0.85fr` with `16px` gap between configuration and live folder tree preview; Lightbox pairs a full-bleed darkroom stage with a `356px` inspection sidebar.
- **Spacing rhythm:** Tight inline groups use `4px–8px`, grid gutters use `10px`, vertical module separation uses `14px–18px`, outer view padding uses `18px 24px 48px`, and activity folder groups separate by `26px`.
- **Breakpoints:** At `<=1120px`, the telemetry strip collapses to 2x2, sort layout stacks to 1 column, and the lightbox sidebar docks below the image (`max-height: 38vh`). At `<=860px`, the `248px` rail slides off-canvas as a drawer behind a scrim (`rgba(15, 19, 24, 0.52)`), the gallery toolbar unsticks, and crop preview docks horizontally. At `<=680px`, the topbar wraps search onto a full-width second row, photo grids lock to 2 columns (`8px` gap), and path pickers stack vertically.

## Elevation & Depth

The workspace is architecturally flat. All in-flow containers—cards, telemetry strip, people filter bar, sticky toolbar, photo frames, and sidebar widgets—sit at zero shadow elevation and derive hierarchy strictly from surface stepping (`#f2f3f0` -> `#fafbf9` -> `#ffffff`) and crisp `1px` borders (`#d8dbd6`, `#bfc5bc`, `#14171a`). Hover states shift border contrast or fill tone rather than lifting cards with shadows.

**Shadow Vocabulary**
- **Modal Overlay Shadow** (`0 24px 56px rgba(15, 19, 24, 0.28)`): Applied exclusively to `.modal-dialog` and `.crop-modal-dialog` floating over the `rgba(14, 17, 21, 0.58)` modal backdrop.
- **Toast Notification Shadow** (`0 12px 30px rgba(15, 19, 24, 0.24)`): Applied exclusively to ephemeral bottom-right `.toast` notifications floating above the workspace (`z-index: 200`).

### Named Rules
**The One-Pixel Rule.** In-flow panels, controls, and grids never use drop shadows; spatial hierarchy is declared through 1px borders (`#d8dbd6` for containers, `#bfc5bc` for interactive controls) and a 1.5px Ink Primary (`#14171a`) rule beneath every activity folder header.

**The Single Elevation Declaration Rule.** Floating modal dialogs declare depth through `--shadow-modal` without adding an outer 1px perimeter border, preventing muddy double-edged chrome over dark backdrops.

## Shapes

Corner radii follow a tight Swiss catalog scale engineered to keep controls sharp, crisp, and subordinate to photography:

- **Micro Tags (`4px`)**: Navigation counters, threshold pill, keyboard shortcut keycap, selected count notes, folder count badges, photo face pills, and lightbox similarity pills.
- **Interactive Controls & Photo Frames (`6px`)**: All buttons, text inputs, selects, search box, segmented control frame, sidebar nav items, 4:3 gallery photo cards, and square reference thumbnails (`--radius-sm`).
- **Panel Containers (`8px`)**: Cards, telemetry strip, people filter wrapper, sticky gallery toolbar, sidebar threshold and AI status cards, dropzone, and lightbox face cards (`--radius`).
- **Dialog Shells (`12px`)**: Person registration modal and canvas face cropper modal (`--radius-modal`).
- **Pills & Circles (`999px` / `50%`)**: Horizontal person filter chips (`999px`), scan progress tracks (`999px`), circular face avatars (`50%`, `34px` in strip, `60px` on profile cards, `32px` in sort checklist), status dots (`8px`), and circular lightbox prev/next navigation buttons (`42px`).

Aspect ratios are strictly standardized: `4 / 3` (`object-fit: cover`) for every gallery photograph and `1 / 1` for face reference thumbnails and the default cropper frame. Dashed `1.5px` borders (`#bfc5bc`) appear only on empty states and file upload dropzones.

## Components

### Buttons
Crisp, rectangular `6px`-radius triggers built for fast desktop scanning with zero bounce or decorative glow.
- **Primary (`button-primary`)**: Signal Cobalt (`#1d4ed8`) fill and border, Plinth White (`#ffffff`) label, `8px 14px` padding (`6px 11px` for `.btn-sm`, `4px 9px` for `.btn-xs`, `11px 18px` for `.btn-lg`). Transitions in `150ms cubic-bezier(0.22, 1, 0.36, 1)` to Cobalt Deep (`#1e40af`) on hover; `0.48` opacity and `not-allowed` cursor when disabled.
- **Secondary (`button-secondary`)**: Plinth White (`#ffffff`) fill, `1px` Ledger Rule (`#bfc5bc`) border, Ink Primary (`#14171a`) text. Hover shifts fill to Stone Hover (`#e6e9e4`) and strengthens border.
- **Rail (`button-rail`)**: Rail Elevated (`#232830`) fill with dark border (`#39424e`) and Rail Alabaster (`#f3f4f2`) text for actions inside the Charcoal Rail (`Terapkan & Cocokkan Ulang`).
- **Ghost & Danger Outline (`button-danger-outline`)**: Ghost uses transparent ground with Signal Cobalt text shifting to Cobalt Wash (`#e8effe`) on hover; Danger Outline pairs Plinth White fill, Alert Crimson (`#b91c1c`) text, and Crimson Rule (`#f0a7a7`) border shifting to Crimson Wash (`#fdecec`) and solid Alert Crimson border on hover. All buttons use a `2px solid #1d4ed8` focus ring (`outline-offset: 2px`).

### Dark Ink Sidebar Navigation & Threshold Panel
A `248px` Charcoal Rail (`#14171a`) anchoring brand identity, four view links with tabular count badges, similarity calibration, and offline AI status.
- **Nav Item (`nav-item`)**: `9px 11px` padding, `6px` radius, `18px` stroke-`1.8` inline SVG icon, Rail Pewter (`#b7bfc9`) text, and `4px`-radius tabular counter badge. Hover lifts fill to Rail Slate (`#1b1f25`) with white text; active state holds Rail Elevated (`#232830`) fill, `#343c47` border, weight `600`, and a Signal Cobalt (`#1d4ed8`) badge. Focus ring shifts to high-contrast light cobalt (`#60a5fa`).
- **Threshold & Model Status Cards**: Rail Slate (`#1b1f25`) ground, `1px` Rail Hairline (`#2a3038`) border, `8px` radius, `13px` / `10px 12px` padding. Status dot (`8px` circle) communicates ready, pulsing loading (`1.3s`), or error state.

### Unified Telemetry Strip
A single architectural 4-column bar (`stats-strip`) summarizing archive health at a glance without repeating standalone KPI cards.
- **Anatomy**: Gallery Paper (`#fafbf9`) ground, `1px` Hairline Mist (`#d8dbd6`) outer border and internal cell dividers, `8px` radius. Each cell (`11px 16px`) aligns a `12px` Graphite Muted label on the left with a `20px` bold tabular figure on the right (`#14171a`, or Signal Cobalt `#1d4ed8` on `Foto Cocok Wajah`).

### People Filter Strip & Portrait Chips
Horizontal single-row scroller (`people-strip`) enabling multi-person OR/AND filtering directly above the photo grid.
- **Person Chip (`person-chip`)**: Full pill (`999px`), Plinth White (`#ffffff`) fill, `1px` Hairline Mist border, `4px 12px 4px 5px` padding housing a `34px` circular face crop (`1.5px` border), `12.5px` truncated name (`max-width: 120px`), and `11px` tabular photo count. Hover shifts to Stone Hover (`#e6e9e4`) with Ledger Rule border; selected state locks to Signal Cobalt (`#1d4ed8`) border and name over Cobalt Wash (`#e8effe`).

### Segmented Controls & Sticky Top Gallery Toolbar
High-density catalog controls kept permanently accessible at `top: 58px` without forcing users to scroll to page footers.
- **Segmented Group (`segmented-item`)**: Stone Recess (`#ebede9`) track, `1px` Ledger Rule border, `6px` radius, `1px` internal Hairline Mist dividers. Segments (`5px 10px` padding, `12px` tabular) invert to Ink Primary (`#14171a`) with Plinth White text when active. Used for `Salah Satu (OR) / Bersama (AND)`, `50 | 100 | 200 | Tampilkan semua`, and `1:1 Kotak / Bebas` crop aspect.
- **Top Pagination**: Separated by a `1px` left divider (`padding-left: 8px`), pairing `30px` square Plinth White icon buttons (`6px` radius, Ledger Rule border, Ink Primary hover border, `0.38` disabled opacity) around a tabular `Hal X / Y` indicator.

### Inputs, Search Box & Folder Path Picker
Quiet, crisp form controls that stay visually subordinate until focused.
- **Search Box (`input-search`)**: `36px` height, `6px` radius, Stone Recess (`#ebede9`) fill, `1px` Hairline Mist border, leading `16px` search SVG, trailing `/` monospace keycap (`4px` radius), and clear icon button. Focus elevates background to Plinth White (`#ffffff`) and border to Signal Cobalt (`#1d4ed8`).
- **Select & Text Fields (`input-field`)**: `33px` height, `6px` radius, Plinth White fill, `1px` Ledger Rule border, `6px 9px` padding, shifting border to Signal Cobalt on focus. Path inputs switch to `JetBrains Mono` (`12.5px`) and pair with native Windows folder picker triggers.

### Activity Folder Groups & 4:3 Photo Cards
The signature exhibition surface organizing thousands of local photos by source event subfolder.
- **Folder Group Header**: Full-width header with `15px` open-folder SVG, `14.5px` bold title, `4px`-radius tabular photo count pill (`#ebede9`), and a crisp `1.5px solid #14171a` bottom rule separating each activity collection.
- **Photo Card (`photo-card`)**: `4 / 3` aspect ratio, `6px` radius, Stone Recess ground, `1px` Hairline Mist border tightening to Ink Primary (`#14171a`) on hover while the image scales smoothly (`scale(1.03)` in `220ms cubic-bezier(0.22, 1, 0.36, 1)`). A bottom dark scrim (`rgba(14, 17, 21, 0.84)` fading to transparent at `64%`) guarantees legible `11px` Signal Cobalt face pills (max 3 plus `+N` overflow badge) and crisp filenames. Large-mode (`Tampilkan semua`) applies `content-visibility: auto` for fluid scrolling.

### Modals, Interactive Canvas Face Cropper & Darkroom Lightbox
Focused inspection and curation overlays for registering people, cropping faces, and verifying detections.
- **Modal Dialog (`modal-dialog`)**: Gallery Paper (`#fafbf9`) shell, `12px` radius, `580px` max width (`880px` for cropper), `--shadow-modal`, `1px` Hairline Mist header/footer dividers, and Alabaster Canvas (`#f2f3f0`) footer bar. Inside registration modals, drag-and-drop uploads use a `1.5px dashed` Ledger Rule dropzone shifting to Signal Cobalt over Cobalt Wash on dragover, with a 5-column `1:1` thumbnail grid.
- **Darkroom Lightbox**: Full-viewport `#0a0c0f` theater stage with dark `#111419` topbar, `42px` circular prev/next arrows, interactive color-coded bounding boxes (emerald for matched faces, sky blue for unknown, amber on hover/selection), and a `356px` Gallery Paper sidebar holding photo metadata and actionable face cards (register new person, assign existing person, promote to reference, or reject false match).

## Do's and Don'ts

### Do:
- **Do** keep every typography asset (`Schibsted Grotesk` and `JetBrains Mono`), icon (inline SVG with `1.8–2.2px` stroke), and UI script 100% local/self-hosted with zero external CDN dependencies.
- **Do** preserve the polarized surface discipline: Charcoal Rail (`#14171a`) for global navigation and calibration, Alabaster Canvas (`#f2f3f0`) for workspace ground, Gallery Paper (`#fafbf9`) for panels, and Plinth White (`#ffffff`) for interactive inputs and controls.
- **Do** reserve Signal Cobalt (`#1d4ed8`) for primary triggers, active selections, focus rings, scan progress, and matched face pills, while using Ink Primary (`#14171a`) for neutral active segmented switches.
- **Do** apply `font-variant-numeric: tabular-nums` to every counter, photo range, page number, similarity percentage, and pixel dimension.
- **Do** keep view-size controls (`50 | 100 | 200 | Tampilkan semua`) and page navigation pinned inside the sticky top gallery toolbar (`top: 58px`) so large archives require zero bottom scrolling.
- **Do** separate activity folder groups with a `1.5px solid #14171a` underline and frame in-flow surfaces with `1px` borders (`#d8dbd6` or `#bfc5bc`) instead of drop shadows.
- **Do** honor `@media (prefers-reduced-motion: reduce)` by collapsing transitions, animations, and photo hover zooms immediately.
- **Do** keep all UI labels, status notices, and validation errors in clear Bahasa Indonesia naming both problem and recovery.

### Don't:
- **Don't** add decorative drop shadows to cards, telemetry cells, toolbars, or photo tiles; reserve shadows strictly for `--shadow-modal` and `--shadow-toast`.
- **Don't** stack a 1px border underneath a wide floating shadow; declare elevation once with either a border (in-flow) or a shadow (floating overlay).
- **Don't** introduce bottom-of-page gallery pagination, generic blue-pill cloud-gallery styling, gradient text, backdrop-blur chrome, or one-sided accent bars on rounded containers.
- **Don't** use `JetBrains Mono` for headings, labels, or prose—restrict monospace strictly to Windows paths, folder export formulas, pixel dimensions, and keyboard hints.
- **Don't** use emoji or Unicode glyphs in place of crisp inline SVGs, and never fall back to external Google Fonts links or unstyled browser defaults for selection, caret, scrollbars, or focus rings.
- **Don't** stretch or obscure the `4 / 3` photo frame or omit the dark bottom gradient scrim behind face pills on gallery cards.
