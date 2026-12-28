// Project Rules panel -- styles of the shadow root.

/* ============================================================
 * Styles
 * ============================================================ */
export const PANEL_STYLES = `
  :host {
    display: block;
    font-family: var(--paper-font-body1_-_font-family, Roboto, Noto, sans-serif);
    color: var(--primary-text-color, #212121);
    background: var(--primary-background-color, #fafafa);
    --ca-primary: var(--primary-color, #03a9f4);
    /* Semantic role aliases (do not change values, just clarify intent at call site):
       --ca-action  = interactive UI (buttons, tabs, toggles, links) -> follows HA theme primary
       --ca-active  = "this is running right now" status (active rule, active scenario) -> green
       --ca-warning = transient warning (status change) -> orange
       --ca-danger  = destructive action or error -> red
       --ca-info    = neutral info / cool indicator (scenario) -> blue */
    --ca-action: var(--ca-primary);
    --ca-active: var(--ca-success-strong, #4caf50);
    --ca-card-bg: var(--ha-card-background, var(--card-background-color, #fff));
    --ca-border: var(--divider-color, #e0e0e0);
    --ca-sep: color-mix(in srgb, var(--primary-text-color, #212121) 45%, transparent);
    --ca-secondary-text: var(--secondary-text-color, #727272);
    --ca-error: var(--error-color, #db4437);
    --ca-success: var(--success-color, #43a047);
    --ca-success-strong: #4caf50;
    --ca-warning: var(--warning-color, #e67e22);
    --ca-info: var(--info-color, #2196f3);
    --ca-danger: var(--state-icon-error-color, #c62828);
    --ca-sun: var(--ca-sun-color, #f9a825);
    --ca-radius: 12px;
    --ca-shadow: 0 2px 8px rgba(0,0,0,0.08);
    --ca-transition: 0.25s cubic-bezier(0.4, 0, 0.2, 1);
  }
  *, *::before, *::after { box-sizing: border-box; }

  /* Layout */
  .panel-container {
    max-width: 1200px;
    margin: 0 auto;
    padding: 16px;
  }

  /* Header */
  .menu-btn {
    display: none;
    background: none;
    border: none;
    color: var(--primary-text-color);
    cursor: pointer;
    padding: 8px;
    margin: -8px 4px -8px -8px;
    border-radius: 50%;
    flex-shrink: 0;
  }
  .menu-btn:hover { background: rgba(128,128,128,0.2); }
  .menu-btn svg { display: block; }
  @media (max-width: 870px) {
    .menu-btn { display: flex; align-items: center; justify-content: center; }
  }
  .panel-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 16px 0 8px;
    margin-bottom: 8px;
    gap: 12px;
  }
  .panel-header h1 {
    font-size: 24px;
    font-weight: 500;
    margin: 0;
    letter-spacing: -0.5px;
  }
  .header-left {
    display: flex;
    align-items: center;
    flex: 0 0 auto;
  }
  .info-bar-slot { display: contents; }
  .header-right {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    justify-content: flex-end;
  }
  .info-bar {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    color: var(--ca-secondary-text);
    flex-wrap: wrap;
  }
  .info-widget {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 5px 10px;
    border-radius: 12px;
    background: color-mix(in srgb, var(--primary-text-color) 6%, transparent);
    border: 1px solid color-mix(in srgb, var(--primary-text-color) 8%, transparent);
    white-space: nowrap;
    line-height: 1.3;
    transition: background var(--ca-transition), border-color var(--ca-transition), color var(--ca-transition);
  }
  .info-widget:hover {
    background: color-mix(in srgb, var(--primary-text-color) 10%, transparent);
  }
  .info-widget-value {
    color: var(--primary-text-color);
    font-weight: 500;
  }
  .info-bar-icon {
    flex-shrink: 0;
  }
  .sun-icon-svg {
    color: var(--ca-sun);
    vertical-align: -2px;
  }
  /* Project selector (project tabs) and other one-line forms */
  .project-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 16px; }
  .project-bar select, .project-bar input[type="text"] {
    flex: 1 1 200px; max-width: 360px; min-height: 36px; padding: 6px 10px; box-sizing: border-box;
    font: inherit; color: inherit; background: var(--ca-card-bg);
    border: 1px solid var(--ca-border); border-radius: 8px;
  }
  .project-bar-end { display: flex; align-items: center; gap: 12px; margin-left: auto; }
  .project-off { margin-bottom: 16px; font-size: 13px; color: var(--ca-warning); }
  /* Projects one under the other, only the open one shows its content */
  .project-list { display: flex; flex-direction: column; gap: 12px; margin-bottom: 12px; }
  .project-section { border: 2px solid var(--ca-border); border-radius: var(--ca-radius); background: var(--ca-card-bg); }
  .project-section.open { border-color: var(--ca-primary, var(--primary-color)); }
  .project-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 12px; }
  .project-head-main {
    display: flex; align-items: center; gap: 8px; flex: 1 1 auto; min-width: 0; min-height: 36px;
    border: none; background: transparent; color: inherit; font: inherit; font-weight: 600;
    text-align: left; cursor: pointer; padding: 0;
  }
  .project-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .project-section.off .project-name { color: var(--ca-secondary-text); }
  .project-chevron { display: inline-block; color: var(--ca-secondary-text); font-size: 12px; transition: transform .15s; }
  .project-section:not(.open) .project-chevron, .sel-card.collapsed .project-chevron { transform: rotate(-90deg); }
  .project-body { padding: 4px 16px 16px; border-top: 2px solid var(--ca-border); }
  .project-body > :first-child { margin-top: 12px; }
  .project-add { margin-bottom: 16px; }
  /* Status tab: one table of targets per project */
  .st-summary { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
  .st-chip { display: inline-block; padding: 2px 10px; border-radius: 12px; font-size: 12px; white-space: nowrap; }
  .st-table .st-chip { white-space: normal; }
  .st-ok { color: var(--ca-success); background: color-mix(in srgb, var(--ca-success) 14%, transparent); }
  .st-out { color: var(--ca-warning); background: color-mix(in srgb, var(--ca-warning) 14%, transparent); }
  .st-error { color: var(--ca-danger); background: color-mix(in srgb, var(--ca-danger) 12%, transparent); }
  .st-busy, .st-free { color: var(--ca-secondary-text); background: color-mix(in srgb, var(--ca-secondary-text) 12%, transparent); }
  .st-project { border: 1px solid var(--ca-border); border-radius: var(--ca-radius); background: var(--ca-card-bg); margin-bottom: 12px; overflow: hidden; }
  .st-project.off .project-name { color: var(--ca-secondary-text); }
  .st-project:not(.open) .project-chevron { transform: rotate(-90deg); }
  .st-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 12px; }
  .st-project.open .st-head { border-bottom: 1px solid var(--ca-border); }
  .st-project .project-off { margin: 8px 12px; }
  .st-project > .empty-state { margin: 8px 12px; }
  .st-muted { font-size: 12px; color: var(--ca-secondary-text); }
  .st-muted .btn { margin-left: 6px; }
  .st-table { width: 100%; border-collapse: collapse; font-size: 13px; table-layout: fixed; }
  .st-table .st-target { width: 27%; }
  .st-table .st-state { width: 18%; }
  .st-table .st-rule { width: 33%; }
  .st-table .st-status { width: 22%; }
  .st-table th { text-align: left; font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: .03em;
    color: var(--ca-secondary-text); padding: 8px 12px; }
  .st-table td { padding: 8px 12px; border-top: 1px solid var(--ca-border); vertical-align: top; overflow-wrap: break-word; }
  .st-table .st-group th { text-transform: none; letter-spacing: 0; font-size: 12px; color: var(--primary-text-color);
    border-top: 1px solid var(--ca-border); background: color-mix(in srgb, var(--ca-secondary-text) 7%, transparent); }
  .st-group .rule-section-count { margin-left: 8px; }
  .st-rule-link { color: var(--ca-primary, var(--primary-color)); text-decoration: none; }
  .st-rule-link:hover { text-decoration: underline; }
  .st-safety { color: var(--ca-danger); margin-left: 4px; vertical-align: -2px; }
  .st-sub { display: none; margin-top: 2px; font-size: 12px; }
  .rule-row.st-flash { outline: 2px solid var(--ca-primary, var(--primary-color)); outline-offset: 2px; }
  @media (max-width: 600px) {
    .st-table .st-rule, .st-table .st-state { display: none; }
    .st-table .st-target { width: 58%; }
    .st-table .st-status { width: 42%; }
    .st-sub { display: block; }
    .st-count { display: none; }
  }
  .sel-card { margin-bottom: 16px; }
  .sel-head {
    display: flex; align-items: center; gap: 8px; width: 100%; border: none; background: transparent;
    color: inherit; font: inherit; text-align: left; cursor: pointer;
  }
  .sel-summary { margin-left: auto; font-size: 13px; font-weight: normal; color: var(--ca-secondary-text); }
  .command-field select, .command-field input, .entity-picker input {
    min-height: 36px; padding: 6px 10px; box-sizing: border-box; font: inherit; color: inherit;
    background: var(--ca-card-bg); border: 1px solid var(--ca-border); border-radius: 8px;
  }
  .command-field input { width: 110px; }
  /* A template is long: the field takes the whole line */
  .command-field.wide { flex: 1 1 100%; }
  .command-field.wide input { flex: 1; width: auto; min-width: 0;
    font-family: var(--code-font-family, monospace); font-size: 12px; }
  .command-field input.input-invalid { border-color: var(--ca-error); }
  .command-body { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; margin-top: 8px; }
  .command-field { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; }
  .entity-picker { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .entity-picker input { flex: 1 1 200px; min-width: 0; }
  .entity-picker input.input-invalid { border-color: var(--ca-error); }
  .entity-chip {
    display: inline-flex; align-items: center; gap: 6px; padding: 4px 6px 4px 12px; border-radius: 16px;
    font-size: 13px; color: var(--text-primary-color, #fff); background: var(--ca-action); overflow-wrap: anywhere;
  }
  .entity-chip button { border: 0; padding: 4px 6px; background: none; color: inherit; font: inherit; cursor: pointer; }
  .target-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
  .target-chip { max-width: 100%; box-sizing: border-box; overflow-wrap: anywhere; padding: 2px 8px; border-radius: 10px; font-size: 12px; border: 1px solid var(--ca-border); }
  .target-chip.active { border-color: var(--ca-active); color: var(--ca-active); }
  .target-issue { margin-top: 6px; font-size: 13px; overflow-wrap: anywhere; }
  .command-note { font-size: 13px; color: var(--ca-warning); margin: 4px 0 8px; }
  .command-error { color: var(--ca-error); font-size: 13px; }
  .command-paused { color: var(--ca-warning); font-size: 13px; display: inline-flex; align-items: center; gap: 4px; }
  .sc-rule-always { font-size: 12px; color: var(--ca-secondary-text); white-space: nowrap; }
  .multi-select[hidden] { display: none; }

  .scenario-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--ca-primary);
    color: #fff;
    padding: 4px 14px;
    border-radius: 16px;
    font-size: 13px;
    font-weight: 500;
  }
  .scenario-badge-icon {
    --mdc-icon-size: 16px;
    margin-right: 4px;
  }
  .version-info {
    font-size: 12px;
    color: var(--ca-secondary-text);
    opacity: 0.7;
    margin-left: 8px;
    text-decoration: none;
  }
  a.version-info:hover {
    opacity: 1;
    text-decoration: underline;
  }
  .uptodate-badge {
    display: inline-flex;
    align-items: center;
    margin-left: 8px;
    padding: 2px 9px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 600;
    white-space: nowrap;
    color: var(--ca-success);
    background: color-mix(in srgb, var(--ca-success) 14%, transparent);
    border: 1px solid color-mix(in srgb, var(--ca-success) 40%, transparent);
  }
  .update-badge {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    background: #4CAF50;
    color: #fff;
    padding: 3px 10px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
    margin-left: 8px;
  }
  .update-badge:hover { opacity: 0.85; }

  /* Tabs */
  .tab-bar {
    display: flex;
    gap: 2px;
    border-bottom: 2px solid var(--ca-border);
    margin-bottom: 20px;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    scroll-snap-type: x proximity;
  }
  .tab-bar button {
    scroll-snap-align: start;
    flex: 0 0 auto;
    background: none;
    border: none;
    padding: 10px 20px;
    font-size: 14px;
    font-weight: 500;
    color: var(--ca-secondary-text);
    cursor: pointer;
    position: relative;
    transition: color var(--ca-transition);
    white-space: nowrap;
    font-family: inherit;
  }
  .tab-bar button:hover { color: var(--primary-text-color); }
  .tab-bar button.active {
    color: var(--ca-primary);
  }
  .tab-bar button.active::after {
    content: '';
    position: absolute;
    bottom: -2px;
    left: 0;
    right: 0;
    height: 2px;
    background: var(--ca-primary);
    border-radius: 2px 2px 0 0;
  }

  /* Cards */
  .card {
    background: var(--ca-card-bg);
    border-radius: var(--ca-radius);
    box-shadow: var(--ca-shadow);
    border: 2px solid var(--ca-border);
    overflow: hidden;
    /* clip (where supported) keeps the rounded corners without becoming a
       scroll container, so the rule editor's sticky save bar can stick. */
    overflow: clip;
    transition: box-shadow var(--ca-transition);
  }
  .card:hover { box-shadow: 0 4px 16px rgba(0,0,0,0.12); }
  .card-header {
    padding: 16px 20px;
    font-weight: 500;
    font-size: 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .card-body { padding: 0 20px 20px; }

  /* Card grid */
  .card-grid {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 16px;
  }

  /* Table */
  .table-scroll {
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
  }
  .data-table {
    width: 100%;
    border-collapse: collapse;
  }
  .data-table th, .data-table td {
    text-align: left;
    padding: 12px 16px;
    border-bottom: 1px solid var(--ca-border);
  }
  .data-table th {
    font-size: 12px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--ca-secondary-text);
    background: var(--ca-card-bg);
    position: sticky;
    top: 0;
    z-index: 1;
    white-space: nowrap;
  }
  /* Keyboard focus for row/header activation (tabindex targets) */
  .data-table tr[data-action]:focus-visible {
    outline: 2px solid var(--ca-primary);
    outline-offset: -2px;
  }
  .data-table tr {
    cursor: pointer;
    transition: background var(--ca-transition);
  }
  .data-table tbody tr:hover {
    background: color-mix(in srgb, var(--ca-primary) 10%, transparent);
  }
  .data-table tbody tr.selected {
    background: color-mix(in srgb, var(--ca-primary) 16%, transparent);
  }

  /* Status badge */
  .status-badge {
    display: inline-block;
    padding: 2px 10px;
    border-radius: 10px;
    font-size: 12px;
    font-weight: 500;
    text-transform: capitalize;
  }
  .status-paused {
    background: color-mix(in srgb, var(--ca-warning) 16%, transparent);
    color: var(--ca-warning);
  }
  .status-error {
    background: color-mix(in srgb, var(--ca-error) 14%, transparent);
    color: var(--ca-error);
  }
  .status-manual {
    background: color-mix(in srgb, var(--ca-info) 14%, transparent);
    color: var(--ca-info);
  }
  .rule-rearm-inline { display: inline-flex; align-items: center; gap: 2px; margin-right: 10px; }
  .rule-rearm-inline[hidden] { display: none; }
  .rule-rearm-inline label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
  .lbl-short { display: none; }
  @media (max-width: 600px) {
    .lbl-long { display: none; }
    .lbl-short { display: inline; }
  }

  /* Form elements */
  .form-group {
    margin-bottom: 16px;
  }
  .form-group label {
    display: block;
    font-size: 13px;
    font-weight: 500;
    color: var(--ca-secondary-text);
    margin-bottom: 4px;
  }
  .form-group input[type="text"],
  .form-group input[type="number"],
  .form-group select,
  .form-group textarea {
    width: 100%;
    padding: 10px 12px;
    border: 1px solid var(--ca-border);
    border-radius: 8px;
    background: var(--primary-background-color, #fafafa);
    color: var(--primary-text-color);
    font-size: 14px;
    font-family: inherit;
    outline: none;
    transition: border-color var(--ca-transition);
  }
  .form-group input:focus,
  .form-group select:focus,
  .form-group textarea:focus {
    border-color: var(--ca-primary);
  }
  .form-group input.input-invalid,
  input.input-invalid {
    border-color: var(--ca-danger);
    box-shadow: 0 0 0 1px var(--ca-danger);
  }
  .field-error { margin-top: 4px; font-size: 12px; color: var(--ca-danger); }
  .form-row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
    align-items: start;
  }

  /* Settings shell: sidebar + content */
  .settings-shell {
    display: flex;
    gap: 24px;
    align-items: flex-start;
  }
  .settings-nav {
    flex: 0 0 220px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    position: sticky;
    top: 16px;
    padding: 8px;
    background: var(--ca-card-bg);
    border: 1px solid var(--ca-border);
    border-radius: var(--ca-radius);
  }
  .settings-nav-btn {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px 14px;
    border: none;
    border-radius: 8px;
    background: transparent;
    color: var(--ca-secondary-text);
    font-size: 14px;
    font-family: inherit;
    font-weight: 500;
    cursor: pointer;
    text-align: left;
    transition: background var(--ca-transition), color var(--ca-transition);
  }
  .settings-nav-btn:hover {
    background: color-mix(in srgb, var(--primary-text-color) 6%, transparent);
    color: var(--primary-text-color);
  }
  .settings-nav-btn.active {
    background: color-mix(in srgb, var(--ca-primary) 14%, transparent);
    color: var(--ca-primary);
  }
  .settings-nav-btn .settings-nav-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    flex-shrink: 0;
  }
  .settings-nav-btn .settings-nav-icon svg {
    width: 18px;
    height: 18px;
  }
  .settings-nav-btn .settings-nav-label {
    flex: 1;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .settings-content {
    flex: 1;
    min-width: 0;
  }

  /* Settings card stack */
  .settings-stack {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  .settings-stack .card-header {
    font-size: 13px;
    font-weight: 600;
    color: var(--ca-secondary-text);
    text-transform: uppercase;
    letter-spacing: 0.5px;
    padding: 12px 20px 8px;
    border-bottom: 1px solid var(--ca-border);
    margin-bottom: 4px;
    display: flex;
    align-items: center;
    justify-content: flex-start;
    gap: 8px;
  }
  .settings-stack .card-header svg {
    flex-shrink: 0;
    opacity: 0.7;
  }
  /* Hint text below a field (legacy, still used in a few places) */
  .settings-hint {
    font-size: 12px;
    color: var(--ca-secondary-text);
    margin-top: 4px;
    line-height: 1.4;
  }
  /* Intro hint at top of a card section */
  .settings-hint-intro {
    font-size: 12px;
    color: var(--ca-secondary-text);
    margin-bottom: 12px;
    line-height: 1.4;
  }
  /* Field-level collapsible hint */
  .field-hint {
    margin-top: 4px;
  }
  .field-hint summary {
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 3px 6px;
    border-radius: 6px;
    color: var(--ca-secondary-text);
    list-style: none;
    user-select: none;
    transition: background var(--ca-transition), color var(--ca-transition);
  }
  .field-hint summary::-webkit-details-marker { display: none; }
  .field-hint summary::marker { content: ""; }
  .field-hint summary:hover {
    background: color-mix(in srgb, var(--primary-text-color) 8%, transparent);
    color: var(--ca-primary);
  }
  .field-hint[open] summary {
    color: var(--ca-primary);
  }
  .field-hint .hint-body {
    padding: 8px 10px;
    margin-top: 4px;
    background: color-mix(in srgb, var(--primary-text-color) 4%, transparent);
    border-left: 2px solid color-mix(in srgb, var(--ca-primary) 50%, transparent);
    border-radius: 4px;
    font-size: 12px;
    color: var(--ca-secondary-text);
    line-height: 1.5;
  }

  /* Settings page: roomier layout (settings tab only) */
  .settings-stack { gap: 20px; }
  .settings-stack .card-header {
    font-size: 15px;
    font-weight: 600;
    color: var(--primary-text-color);
    text-transform: none;
    letter-spacing: 0;
    padding: 16px 24px 14px;
    margin-bottom: 0;
  }
  .settings-stack .card-header svg { color: var(--ca-primary); opacity: 1; }
  .settings-stack .card-body { padding: 20px 24px 24px; }
  .settings-stack .form-group { margin-bottom: 24px; }
  .settings-stack .card-body > .form-group:last-child,
  .settings-stack .card-body > .form-row:last-child { margin-bottom: 0; }
  .settings-stack .form-row > .form-group { margin-bottom: 0; }
  .settings-stack .form-group > label:not(.checkbox-row) { margin-bottom: 6px; }
  .settings-stack .form-row {
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 24px 28px;
    margin-bottom: 24px;
  }
  .settings-stack .form-group input[type="number"] { max-width: 220px; }
  .settings-stack .form-group select,
  .settings-stack .form-group input[type="text"] { max-width: 480px; }
  .settings-stack .settings-hint { margin-top: 6px; line-height: 1.5; }
  .settings-stack .field-hint { margin-top: 6px; }
  .settings-stack .settings-hint-intro {
    font-size: 13px;
    line-height: 1.55;
    margin-bottom: 24px;
    padding: 10px 14px;
    border-radius: 8px;
    border-left: 3px solid color-mix(in srgb, var(--ca-primary) 55%, transparent);
    background: color-mix(in srgb, var(--ca-primary) 6%, transparent);
  }
  .settings-stack .checkbox-row {
    font-size: 14px;
    text-transform: none;
    letter-spacing: 0;
    color: var(--primary-text-color);
    margin-bottom: 0;
  }
  .settings-stack .checkbox-row input { width: 18px; height: 18px; margin: 0; }
  .settings-save-bar { padding-top: 4px; }
  .settings-unsaved-warning { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; padding: 8px 12px; border-radius: 8px; background: rgba(255, 152, 0, 0.12); color: var(--warning-color, #ff9800); }
  .settings-unsaved-warning .btn { margin-left: auto; }
  /* Save action bar below all config cards */
  .settings-save-bar {
    display: flex;
    justify-content: flex-end;
  }
  /* Backup button row */
  .settings-backup-actions {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
  }
  /* Inline checkbox label (icon + text on one row) */
  .checkbox-row {
    display: flex;
    align-items: center;
    gap: 8px;
    cursor: pointer;
  }
  .rule-meta .rule-target {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .toggle {
    position: relative;
    width: 44px;
    height: 24px;
    flex-shrink: 0;
  }
  .toggle input {
    opacity: 0;
    width: 0;
    height: 0;
    position: absolute;
  }
  .toggle-slider {
    position: absolute;
    cursor: pointer;
    top: 0; left: 0; right: 0; bottom: 0;
    background: var(--ca-border);
    border-radius: 12px;
    transition: background var(--ca-transition);
  }
  .toggle-slider::before {
    content: '';
    position: absolute;
    width: 18px;
    height: 18px;
    left: 3px;
    bottom: 3px;
    background: #fff;
    border-radius: 50%;
    transition: transform var(--ca-transition);
  }
  .toggle input:checked + .toggle-slider {
    background: var(--ca-primary);
  }
  .toggle input:checked + .toggle-slider::before {
    transform: translateX(20px);
  }

  /* Master switch in header */
  .master-switch {
    display: flex;
    align-items: center;
    gap: 8px;
    cursor: default;
  }
  .master-label {
    font-size: 13px;
    font-weight: 500;
    color: var(--ca-secondary-text);
    user-select: none;
  }
  .master-toggle {
    position: relative;
    width: 44px;
    height: 24px;
    flex-shrink: 0;
    cursor: pointer;
  }
  .master-toggle input {
    opacity: 0;
    width: 0;
    height: 0;
    position: absolute;
  }
  .master-toggle .toggle-slider {
    position: absolute;
    cursor: pointer;
    top: 0; left: 0; right: 0; bottom: 0;
    background: var(--ca-border);
    border-radius: 12px;
    transition: background var(--ca-transition);
  }
  .master-toggle .toggle-slider::before {
    content: '';
    position: absolute;
    width: 18px;
    height: 18px;
    left: 3px;
    bottom: 3px;
    background: #fff;
    border-radius: 50%;
    transition: transform var(--ca-transition);
  }
  .master-toggle input:checked + .toggle-slider {
    background: var(--ca-primary);
  }
  .master-toggle input:checked + .toggle-slider::before {
    transform: translateX(20px);
  }

  /* Section */
  .section {
    margin-bottom: 8px;
    border-top: 1px solid var(--ca-sep);
  }
  .section:first-child {
    border-top: none;
  }

  /* Buttons */
  .btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 8px 16px;
    border: none;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 500;
    cursor: pointer;
    transition: all var(--ca-transition);
    font-family: inherit;
  }
  .btn-primary {
    background: var(--ca-primary);
    color: #fff;
  }
  .btn-primary:hover { filter: brightness(1.1); }
  .btn-secondary {
    background: transparent;
    color: var(--ca-primary);
    border: 1px solid var(--ca-primary);
  }
  .btn-secondary:hover { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.08); }
  .btn-danger {
    background: transparent;
    color: var(--ca-error);
    border: 1px solid var(--ca-error);
  }
  .btn-danger:hover { background: rgba(219, 68, 55, 0.08); }
  .btn-icon {
    background: none;
    border: none;
    padding: 6px;
    cursor: pointer;
    color: var(--ca-secondary-text);
    font-size: 18px;
    border-radius: 50%;
    transition: all var(--ca-transition);
    line-height: 1;
    font-family: inherit;
  }
  .btn-icon:hover {
    background: rgba(0,0,0,0.06);
    color: var(--primary-text-color);
  }
  .btn-sm { padding: 4px 10px; font-size: 12px; }
  .btn-sm.active { background: var(--ca-primary); color: #fff; }

  /* Chips */
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 3px 10px;
    border-radius: 12px;
    font-size: 12px;
    background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.1);
    color: var(--ca-primary);
    font-weight: 500;
  }
  .sc-planning { margin: 10px 0 6px; }
  .pl-row { display: grid; grid-template-columns: minmax(90px, 32%) minmax(0, 1fr); align-items: center; gap: 8px; min-height: 20px; font-size: 12px; color: var(--ca-secondary-text); }
  .pl-name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .pl-ticks { position: relative; height: 14px; font-size: 11px; }
  .pl-ticks span { position: absolute; white-space: nowrap; transform: translateX(-50%); }
  .pl-ticks span:first-child { transform: none; }
  .pl-ticks span:last-child { transform: translateX(-100%); }
  /* "12 AM", "6 PM"... are longer: only midnight and noon on a phone */
  @media (max-width: 600px) {
    .pl-ampm span:nth-child(even) { display: none; }
    .tl-grid.tl-ampm { grid-template-columns: 116px minmax(0, 1fr); }
  }
  .pl-bar { position: relative; height: 12px; border-radius: 3px; background: color-mix(in srgb, var(--ca-secondary-text) 12%, transparent); }
  .pl-seg { position: absolute; top: 0; bottom: 0; border-radius: 3px; }
  .pl-c0 { background: color-mix(in srgb, #1D9E75 70%, transparent); }
  .pl-c1 { background: color-mix(in srgb, #D85A30 70%, transparent); }
  .pl-c2 { background: color-mix(in srgb, #7F77DD 70%, transparent); }
  .pl-c3 { background: color-mix(in srgb, #378ADD 70%, transparent); }
  .pl-c4 { background: color-mix(in srgb, #BA7517 70%, transparent); }
  .pl-seg.pl-maybe { opacity: 0.45; }
  .pl-seg.pl-off { background: repeating-linear-gradient(45deg, color-mix(in srgb, var(--ca-secondary-text) 45%, transparent) 0 3px, transparent 3px 6px); }
  .pl-now { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; background: var(--ca-error); }
  .rule-timeline:empty { display: none; }
  .rule-timeline { margin: 4px 0 10px; }
  .tl-grid { display: grid; grid-template-columns: minmax(90px, 28%) minmax(0, 1fr); grid-auto-rows: auto; align-items: center; column-gap: 8px; row-gap: 5px; font-size: 12px; color: var(--ca-secondary-text); }
  /* Longer names: "Après le coucher du soleil +30 min (17:31)" */
  .tl-grid.tl-sun { grid-template-columns: minmax(90px, 40%) minmax(0, 1fr); }
  .tl-sun .tl-name { white-space: normal; }
  .tl-name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .tl-result-name { color: var(--primary-text-color); font-weight: 500; }
  .tl-bar { position: relative; height: 12px; border-radius: 3px; background: color-mix(in srgb, var(--ca-secondary-text) 12%, transparent); }
  .tl-result { height: 16px; margin-top: 4px; }
  .tl-seg { position: absolute; top: 0; bottom: 0; border-radius: 3px; }
  .tl-in { background: color-mix(in srgb, #378ADD 60%, transparent); }
  .tl-out { background: repeating-linear-gradient(45deg, color-mix(in srgb, #378ADD 70%, transparent) 0 3px, transparent 3px 7px); box-shadow: inset 0 0 0 1px color-mix(in srgb, #378ADD 70%, transparent); }
  .tl-on { background: color-mix(in srgb, #1D9E75 80%, transparent); }
  .tl-on.tl-maybe { opacity: 0.4; }
  .tl-band { position: absolute; top: -3px; bottom: -3px; pointer-events: none; background: color-mix(in srgb, #EF9F27 25%, transparent); border-left: 1.5px solid #BA7517; border-right: 1.5px solid #BA7517; }
  .tl-summary { font-size: 13px; margin-top: 6px; }
  .tl-warn { font-size: 13px; color: var(--ca-warning); background: color-mix(in srgb, #EF9F27 18%, transparent); border-radius: 6px; padding: 5px 10px; margin-top: 6px; }
  .tl-legend { font-size: 11px; color: var(--ca-secondary-text); margin-top: 6px; }
  .condition-card.cond-overlapping { box-shadow: inset 0 0 0 1.5px #BA7517; }
  .cond-overlap-badge:empty { display: none; }
  .cond-overlap-badge { font-size: 11px; color: var(--ca-warning); background: color-mix(in srgb, #EF9F27 22%, transparent); border-radius: 6px; padding: 1px 6px; white-space: nowrap; }
  .pl-foot { font-size: 12px; color: var(--ca-secondary-text); margin-top: 4px; }
  .sel-card { margin-top: 16px; }
  .sel-mode { display: flex; gap: 6px; margin-bottom: 8px; }
  .sel-list { display: flex; flex-direction: column; gap: 6px; margin: 12px 0; }
  .sel-row { display: flex; align-items: center; gap: 8px; padding: 6px 0; border-bottom: 1px solid var(--ca-border); }
  .sel-main { flex: 1; min-width: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .sel-main .chip-group { margin-top: 0; }
  .sel-if, .sel-arrow { color: var(--ca-secondary-text); font-size: 13px; }
  .sel-actions { display: inline-flex; align-items: center; gap: 2px; }
  .sel-editor { border: 1px solid var(--ca-border); border-radius: 8px; padding: 12px; }
  .sel-default { margin: 12px 0; }
  .notify-block { display: flex; flex-direction: column; gap: 8px; margin-bottom: 12px; }
  .notify-block textarea { width: 100%; box-sizing: border-box; font: inherit; }
  .notify-list { margin-bottom: 12px; }
  .notify-card .cond-header { gap: 8px; }
  .notify-card .notify-block { margin-bottom: 0; }
  .notify-card .form-group { margin-bottom: 0; }
  .notify-card .cond-type { white-space: nowrap; }
  .notify-toggle { display: flex; align-items: center; flex: 1; min-width: 0; padding: 4px 0; border: none; background: transparent; color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .notify-toggle .cond-chevron { padding: 0; margin-right: 8px; }
  .notify-summary { margin-left: 10px; font-size: 13px; color: var(--ca-secondary-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .notify-label { font-size: 13px; font-weight: 500; color: var(--ca-secondary-text); }
  .notify-missing { font-size: 12px; color: var(--ca-warning); margin-top: 4px; }
  .notify-moments { display: flex; flex-direction: column; gap: 6px; margin-top: 4px; }
  .notify-moment { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .notify-delay { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px; color: var(--ca-secondary-text); }
  .notify-delay input { width: 64px; padding: 2px 6px; text-align: center; }
  .notify-moment-hint { font-size: 12px; color: var(--ca-secondary-text); margin: -2px 0 2px 24px; }
  .rule-notify-badge { display: inline-flex; align-items: center; margin-left: 6px; color: var(--ca-secondary-text); }
  .channel-row { display: flex; align-items: center; gap: 8px; padding: 6px 0; border-bottom: 1px solid var(--ca-border); }
  .channel-row .channel-main { flex: 1; min-width: 0; }
  .channel-row .channel-target { font-size: 12px; overflow-wrap: anywhere; color: var(--ca-secondary-text); }
  .channel-off .channel-main strong, .channel-off .channel-target { opacity: 0.6; }
  .channel-todo { margin-left: 6px; font-size: 12px; font-weight: 600; color: var(--ca-warning, #b35c00); }
  .channel-row .toggle { flex-shrink: 0; }
  .channel-form { margin-top: 12px; }
  .channel-players { margin-bottom: 6px; }
  .chip-group { display: flex; flex-wrap: wrap; gap: 6px; }

  /* Drag & drop */
  .drag-handle {
    cursor: grab;
    color: var(--ca-secondary-text);
    font-size: 16px;
    padding: 4px;
    user-select: none;
    line-height: 1;
  }
  .drag-handle:active { cursor: grabbing; }
  /* A rule (row and editor) is framed like a scenario card */
  .rule-block {
    border: 2px solid var(--ca-border);
    border-radius: var(--ca-radius);
    margin-bottom: 10px;
    background: var(--ca-card-bg);
    transition: all var(--ca-transition);
  }
  .rule-block:hover { box-shadow: var(--ca-shadow); }
  .rule-block.rule-active { border-color: var(--ca-active); }
  .rule-block.expanded { border-color: var(--ca-primary); }
  .rule-row {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 16px;
    border-radius: calc(var(--ca-radius) - 2px);
    background: var(--ca-card-bg);
  }
  .rule-row.rule-active {
    background: color-mix(in srgb, var(--ca-active) 6%, var(--ca-card-bg));
  }
  .rule-block.expanded .rule-row { border-radius: calc(var(--ca-radius) - 2px) calc(var(--ca-radius) - 2px) 0 0; }
  @keyframes ca-rule-pulse {
    0%   { box-shadow: 0 0 0 0 color-mix(in srgb, var(--ca-action) 60%, transparent); }
    40%  { box-shadow: 0 0 0 6px color-mix(in srgb, var(--ca-action) 30%, transparent); }
    100% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--ca-action) 0%, transparent); }
  }
  .rule-block:has(.rule-row.drag-over) { border-color: var(--ca-primary); }
  .rule-row.drag-over {
    box-shadow: 0 0 0 2px rgba(var(--rgb-primary-color, 3, 169, 244), 0.3);
  }
  .rule-row.dragging { opacity: 0.4; }
  .rule-info { flex: 1; min-width: 0; }
  .rule-name { font-weight: 500; font-size: 15px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .rule-scen { font-size: 11px; font-weight: 400; padding: 1px 7px; border-radius: 999px; color: var(--ca-secondary-text);
    border: 1px solid var(--ca-border); white-space: nowrap; }
  .rule-scen-off { text-decoration: line-through; opacity: 0.7; }
  .rule-scen-none { color: var(--ca-warning); border-color: currentColor; }
  .rule-active-dot {
    width: 10px; height: 10px; border-radius: 50%; flex-shrink: 0;
    background: var(--ca-divider, #e0e0e0);
    transition: background 0.2s, box-shadow 0.2s;
  }
  .rule-active-dot.active { background: var(--ca-active); box-shadow: 0 0 6px color-mix(in srgb, var(--ca-active) 50%, transparent); }
  .rule-meta {
    font-size: 12px;
    color: var(--ca-secondary-text);
    margin-top: 2px;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }
  .rule-safety-badge {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    padding: 1px 7px 1px 5px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.2px;
    color: var(--ca-danger);
    background: color-mix(in srgb, var(--ca-danger) 12%, transparent);
    border: 1px solid color-mix(in srgb, var(--ca-danger) 30%, transparent);
    white-space: nowrap;
  }
  .rule-safety-badge svg { flex-shrink: 0; }
  .rule-top-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; margin-bottom: 22px; }
  .rule-top-row > .rule-inline-label { margin-right: -6px; }
  .form-group.rule-top-row > .rule-name-input { flex: 1 1 220px; min-width: 0; width: auto; }
  .rule-top-row > .hint-panel { flex: 0 0 100%; margin: 0; }
  .rule-inline-row { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; margin-bottom: 12px; }
  .rule-inline-label { flex: 0 0 110px; font-size: 13px; font-weight: 500; color: var(--ca-secondary-text);
    display: inline-flex; align-items: center; }
  .rule-inline-row > .multi-select { flex: 1 1 280px; margin-top: 0; }
  .rule-inline-label-auto { flex-basis: auto; }
  .rule-inline-select { flex: 0 1 280px; min-width: 180px; }
  .rule-inline-select select { width: 100%; padding: 8px 12px; border: 1px solid var(--ca-border); border-radius: 8px;
    background: var(--primary-background-color, #fafafa); color: var(--primary-text-color); font-size: 14px;
    font-family: inherit; outline: none; }
  .rule-inline-select select:focus { border-color: var(--ca-primary); }
  .cond-group-add-row { gap: 4px; margin-top: 8px; }
  .cond-group-add-row .cond-group-add { margin: 0; }
  .rule-safety-inline { display: flex; align-items: center; gap: 8px; margin-left: auto; font-size: 13px; }
  .rule-safety-inline[hidden] { display: none; }
  .rule-safety-off { font-size: 12px; font-style: italic; color: var(--ca-secondary-text); }
  .rule-noaction-inline { display: inline-flex; align-items: center; gap: 6px; margin-left: auto; font-size: 13px; cursor: pointer; }
  .rule-noaction-inline input { margin: 0; }
  .rule-action-row .rule-noaction-inline { margin-left: 0; }
  .rule-noaction-new { margin: 4px 0 8px; }
  .rule-action-row input:disabled { opacity: 0.55; cursor: not-allowed; }
  .rule-top-row > .rule-noaction-help { flex: 0 0 100%; margin: 0; }
  .rule-no-action { display: inline-flex; align-items: center; gap: 4px; }
  .rule-safety-inline > span { display: inline-flex; align-items: center; }
  .rule-inline-row > .hint-panel { flex: 0 0 100%; margin: 0; }
  .hint-btn { background: none; border: none; padding: 2px 4px; margin-left: 2px; border-radius: 6px; cursor: pointer;
    color: var(--ca-secondary-text); display: inline-flex; vertical-align: middle; }
  .hint-btn:hover, .hint-btn.open { color: var(--ca-primary); }
  .hint-panel { padding: 8px 10px; background: color-mix(in srgb, var(--primary-text-color) 4%, transparent);
    border-left: 2px solid color-mix(in srgb, var(--ca-primary) 50%, transparent); border-radius: 4px;
    font-size: 12px; color: var(--ca-secondary-text); line-height: 1.5; }
  .hint-panel[hidden] { display: none; }
  @media (max-width: 700px) {
    .form-group.rule-top-row > .rule-name-input { flex-basis: 100%; }
    .rule-inline-label { flex-basis: 100%; }
    .rule-safety-inline { margin-left: 0; }
    .rule-noaction-inline { margin-left: 0; }
  }

  /* Inline editor for rules */
  .rule-editor {
    overflow: hidden;
    max-height: 0;
    transition: max-height 0.4s ease, padding 0.3s ease;
    padding: 0 16px;
  }
  .rule-editor.expanded {
    /* No height cap: a long rule must never clip its save button. */
    max-height: none;
    overflow: visible;
    padding: 16px;
    border-top: 1px solid var(--ca-border);
  }

  /* Condition card */
  .condition-card {
    /* Shaded so the blocks stand out from the editor; fields stay light */
    background: color-mix(in srgb, var(--primary-text-color, #212121) 7%, var(--ca-card-bg));
    border: 1px solid color-mix(in srgb, var(--primary-text-color, #212121) 15%, transparent);
    border-radius: 8px;
    padding: 12px;
    margin-bottom: 8px;
    position: relative;
  }
  .condition-card .cond-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 8px;
  }
  .condition-card .cond-type {
    font-weight: 500;
    font-size: 13px;
    color: var(--ca-primary);
  }
  .condition-card .cond-params {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }
  .condition-card .cond-params .form-group { margin-bottom: 0; }
  .cond-head-left { display: flex; align-items: center; gap: 8px; min-width: 0; flex-wrap: wrap; }
  .cond-preview {
    display: inline-flex; align-items: center; gap: 5px;
    font-size: 12px; color: var(--ca-secondary-text); white-space: nowrap;
  }
  .cond-preview-dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: var(--ca-border); flex-shrink: 0;
  }
  .cond-preview-on { color: var(--ca-text); }
  .cond-preview-on .cond-preview-dot { background: var(--ca-active, var(--ca-success-strong)); }
  .cond-preview-context { font-style: italic; opacity: 0.65; }
  .day-select { display: flex; gap: 4px; flex-wrap: wrap; }
  /* Native Home Assistant condition card */
  .ha-seg { display: inline-flex; border: 1px solid var(--ca-border); border-radius: 8px; overflow: hidden; margin: 8px 0 4px; }
  .ha-seg button { border: 0; background: var(--ca-card-bg); color: var(--ca-secondary-text); padding: 6px 14px; font: inherit; font-size: 13px; cursor: pointer; }
  .ha-seg button + button { border-left: 1px solid var(--ca-border); }
  .ha-seg button.on { background: var(--ca-primary); color: #fff; }
  .condition-card .cond-params.ha-params { grid-template-columns: 1fr; }
  .ha-params .form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  textarea.ha-yaml { width: 100%; box-sizing: border-box; font: 13px/1.5 ui-monospace, Menlo, Consolas, monospace; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--ca-border); background: var(--code-editor-background-color, #1e1e1e); color: var(--code-editor-color, #d4d4d4); resize: vertical; tab-size: 2; }
  .ha-help { font-size: 12px; color: var(--ca-secondary-text); margin-top: 4px; }
  .ha-current { font-size: 12px; color: var(--ca-secondary-text); margin-top: 4px; }
  .ha-add-state { display: flex; gap: 8px; margin-top: 8px; max-width: 420px; }
  .ha-add-state input { flex: 1; }
  .ha-status { display: grid; gap: 6px; margin-top: 10px; }
  .ha-status:empty { display: none; }
  .ha-msg { font-size: 13px; padding: 6px 10px; border-radius: 6px; overflow-wrap: anywhere; }
  .ha-msg-ok { color: var(--ca-success); background: color-mix(in srgb, var(--ca-success) 12%, transparent); }
  .ha-msg-err { color: var(--ca-error); background: color-mix(in srgb, var(--ca-error) 12%, transparent); }
  .ha-msg-warn { color: var(--ca-warning); background: color-mix(in srgb, var(--ca-warning) 12%, transparent); }
  .ha-msg-info { color: var(--ca-secondary-text); background: color-mix(in srgb, var(--ca-secondary-text) 10%, transparent); }
  .ha-convert { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin: 8px 0 10px; }
  .chip.chip-error { color: var(--ca-error); background: color-mix(in srgb, var(--ca-error) 12%, transparent); }
  @media (max-width: 600px) { .ha-params .form-row { grid-template-columns: 1fr; } }
  .day-btn {
    padding: 4px 8px; border: 1px solid var(--ca-border); border-radius: 4px;
    background: var(--ca-card-bg); color: var(--ca-text); cursor: pointer;
    font-size: 13px; min-width: 36px; text-align: center;
    transition: background 0.15s, border-color 0.15s;
  }
  .day-btn:hover { border-color: var(--ca-primary); }
  .day-btn.selected { background: var(--ca-primary); color: #fff; border-color: var(--ca-primary); }

  /* Scenario card */
  .scenario-card {
    background: var(--ca-card-bg);
    border: 2px solid var(--ca-border);
    border-radius: var(--ca-radius);
    padding: 20px;
    transition: all var(--ca-transition);
  }
  .scenario-card.active-scenario {
    border-color: var(--ca-active);
    background: color-mix(in srgb, var(--ca-active) 6%, var(--ca-card-bg));
    box-shadow:
      0 0 0 2px color-mix(in srgb, var(--ca-active) 35%, transparent),
      0 4px 16px color-mix(in srgb, var(--ca-active) 18%, transparent);
  }
  .scenario-card.active-scenario .sc-name {
    color: var(--ca-active);
  }
  .scenario-card .sc-header {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 12px;
  }
  .scenario-card .sc-name {
    font-weight: 500;
    font-size: 18px;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .scenario-card .sc-rules { margin-top: 12px; }
  .scenario-card .sc-rule-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 6px 0;
    border-bottom: 1px solid var(--ca-border);
    font-size: 14px;
  }
  .scenario-card .sc-rule-row:last-child { border-bottom: none; }
  .scenario-card .sc-rule-label { display: inline-flex; align-items: center; gap: 8px; min-width: 0; }
  .scenario-card .sc-rule-off .sc-rule-label > span:not(.sc-rule-off-badge),
  .scenario-card .sc-rule-off .toggle { opacity: 0.55; }
  .sc-rule-off-badge { font-size: 11px; padding: 1px 8px; border-radius: 10px; color: var(--ca-secondary-text); border: 1px dashed var(--ca-border); white-space: nowrap; }

  /* Toast */
  .toast {
    position: fixed;
    bottom: 24px;
    left: 50%;
    transform: translateX(-50%) translateY(80px);
    background: var(--ca-success);
    color: #fff;
    padding: 10px 24px;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 500;
    z-index: 400; /* above the export / import window */
    opacity: 0;
    transition: all 0.3s ease;
    pointer-events: none;
    box-shadow: 0 4px 12px rgba(0,0,0,0.15);
    overflow: hidden;
  }
  .toast.show {
    opacity: 1;
    transform: translateX(-50%) translateY(0);
  }
  .toast-progress {
    position: absolute;
    left: 0;
    bottom: 0;
    height: 3px;
    width: 100%;
    background: rgba(255,255,255,0.55);
    transform: scaleX(0);
    transform-origin: left;
  }
  /* duration must match the timeout in _showToast() */
  .toast.show .toast-progress {
    animation: ca-toast-countdown 2s linear forwards;
  }
  .toast.toast-error {
    background: var(--error-color, #db4437);
  }
  .toast.toast-error.show .toast-progress {
    animation-duration: 5s;
  }
  @keyframes ca-toast-countdown {
    from { transform: scaleX(1); }
    to { transform: scaleX(0); }
  }

  /* Loading / Error */
  .state-msg {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 80px 20px;
    text-align: center;
    color: var(--ca-secondary-text);
  }
  .spinner {
    width: 36px;
    height: 36px;
    border: 3px solid var(--ca-border);
    border-top-color: var(--ca-primary);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
    margin-bottom: 16px;
  }
  @keyframes spin { to { transform: rotate(360deg); } }

  /* Add card */
  .add-card {
    border: 2px dashed var(--ca-border);
    border-radius: var(--ca-radius);
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 120px;
    cursor: pointer;
    transition: all var(--ca-transition);
    color: var(--ca-secondary-text);
    font-size: 15px;
    font-weight: 500;
    gap: 8px;
    background: transparent;
    width: 100%;
    font-family: inherit;
  }
  .add-card:hover {
    border-color: var(--ca-primary);
    color: var(--ca-primary);
    background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.04);
  }

  /* Inline form */
  .inline-form {
    background: var(--ca-card-bg);
    border: 2px solid var(--ca-primary);
    border-radius: var(--ca-radius);
    padding: 20px;
  }
  .inline-form .form-actions {
    display: flex;
    gap: 8px;
    margin-top: 16px;
    justify-content: flex-end;
  }

  /* Confirm dialog */
  .confirm-overlay {
    position: fixed;
    top: 0; left: 0; right: 0; bottom: 0;
    background: rgba(0,0,0,0.6);
    z-index: 300;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .confirm-dialog {
    background: var(--ca-card-bg);
    border-radius: var(--ca-radius);
    padding: 24px;
    min-width: 300px;
    max-width: 90vw;
    box-shadow: 0 8px 32px rgba(0,0,0,0.3);
  }
  .confirm-dialog p {
    margin: 0 0 20px;
    font-size: 16px;
  }
  .confirm-dialog .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    justify-content: flex-end;
  }

  .transfer-dialog {
    box-sizing: border-box;
    width: 440px;
    max-height: 90vh;
    overflow-y: auto;
  }
  .transfer-dialog h3 { margin: 0 0 12px; font-size: 18px; }
  .transfer-dialog .actions { margin-top: 16px; }
  .transfer-list { margin-bottom: 12px; }
  .transfer-line { display: flex; align-items: center; gap: 10px; padding: 8px 0; cursor: pointer; }
  .transfer-all { font-weight: 600; border-bottom: 1px solid var(--ca-border); }
  .transfer-name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .transfer-note { font-size: 12px; color: var(--ca-secondary-text); }

  /* Multi-select */
  .multi-select {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 4px;
  }
  .multi-select .ms-item {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 4px 12px;
    border: 1px solid var(--ca-border);
    border-radius: 16px;
    font-size: 13px;
    cursor: pointer;
    transition: all var(--ca-transition);
    background: transparent;
    color: var(--primary-text-color);
    font-family: inherit;
  }
  .multi-select .ms-item.selected {
    background: var(--ca-primary);
    color: #fff;
    border-color: var(--ca-primary);
  }
  .multi-select .ms-item:hover { border-color: var(--ca-primary); }

  /* Empty state */
  .empty-state {
    text-align: center;
    padding: 40px 20px;
    color: var(--ca-secondary-text);
    font-size: 14px;
  }

  /* Utilities */
  .nowrap { white-space: nowrap; }
  .mt-6 { margin-top: 6px; }
  .mt-16 { margin-top: 16px; }

  /* State/error message icon */
  .state-msg-icon {
    font-size: 32px;
    margin-bottom: 12px;
  }

  /* Rules */
  .rule-reorder-hint {
    margin-bottom: 12px;
    font-size: 12px;
    color: var(--ca-secondary-text);
  }
  .rule-section-head { margin: 22px 0 0; }
  .rule-section-title { display: flex; align-items: center; gap: 8px; margin-bottom: 2px; font-size: 16px; font-weight: 600; }
  .rule-section-hint { margin: 0 0 10px; font-size: 12px; font-weight: 400; color: var(--ca-secondary-text); }
  .rule-group-title { display: flex; align-items: center; gap: 8px; width: 100%; padding: 10px 12px;
    border: 0; background: none; color: var(--primary-text-color); font: inherit; text-align: left; cursor: pointer; }
  .rule-group:not(.open) > .rule-group-title .project-chevron { transform: rotate(-90deg); }
  .rule-group { margin-bottom: 10px; border: 1px solid var(--ca-border); border-radius: var(--ca-radius); }
  .rule-group.active { border-color: var(--ca-active); }
  .rule-group-name { font-size: 14px; font-weight: 500; min-width: 0; overflow-wrap: anywhere; }
  .rule-group-title .rule-section-count { margin-left: auto; }
  .rule-group-body { padding: 2px 12px 12px; }
  .rule-section-count { font-size: 12px; font-weight: 400; padding: 1px 8px; border-radius: 999px;
    border: 1px solid var(--ca-border); color: var(--ca-secondary-text); }
  .rule-section-empty { padding: 10px 0; font-size: 13px; color: var(--ca-secondary-text); }
  .rule-scope { display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 13px; }
  .rule-scope label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
  .rule-scope input { margin: 0; }
  .scenario-card.sc-independent { margin: 16px 0; }
  .scenario-card.sc-independent .rule-section-hint { margin: 2px 0 0; }
  .form-group input:disabled { opacity: .5; cursor: not-allowed; }
  .cond-group { border: 1px solid var(--ca-border); border-left: 3px solid var(--ca-primary, #03a9f4); border-radius: 8px; padding: 10px 10px 2px; margin-bottom: 4px; }
  .cond-group-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
  .cond-group-title { font-weight: 600; font-size: 13px; }
  .cond-group-op { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--ca-secondary-text); }
  .cond-group-op select { width: auto; padding: 4px 8px; font-size: 12px; }
  .cond-group-head > .btn-icon { margin-left: auto; }
  .cond-group-head > .move-btns { margin-left: auto; }
  .cond-group-head > .move-btns + .btn-icon { margin-left: 0; }
  .move-btns { display: inline-flex; align-items: center; flex: none; }
  .move-btns.move-btns-v { flex-direction: column; gap: 2px; margin: -4px 0; }
  .move-btns.move-btns-v .btn-move { padding: 3px 6px; }
  /* Touch screens cannot drag rows: the arrows replace the handle */
  @media (max-width: 600px) {
    .rule-row > .drag-handle { display: none; }
    .rule-row { gap: 8px; padding-left: 8px; }
    /* No frame around the rules of a scenario: full width for their names */
    .rule-group { border-width: 1px 0; border-radius: 0; }
    .rule-group-title { padding: 10px 0; }
    .rule-group-body { padding: 2px 0 12px; }
  }
  .btn-icon.btn-move { font-size: 11px; padding: 5px 6px; border-radius: 6px; }
  .btn-icon.btn-move:disabled { opacity: .3; cursor: default; background: none; color: var(--ca-secondary-text); }
  .cond-group-sep { text-align: center; font-weight: 700; font-size: 12px; letter-spacing: .05em; color: var(--ca-primary, #03a9f4); margin: 6px 0; }
  .cond-group-add { margin: 6px 0 4px; }
  .cond-head-right { display: inline-flex; align-items: center; gap: 6px; }
  .cond-chevron { border: none; background: transparent; color: var(--ca-secondary-text); cursor: pointer; font-size: 12px; padding: 0 6px 0 0; transition: transform .15s; }
  .condition-card.collapsed .cond-chevron { transform: rotate(-90deg); }
  .condition-card .cond-type[data-action] { cursor: pointer; }
  .condition-card.collapsed > :not(.cond-header) { display: none; }
  .condition-card.collapsed .cond-header { margin-bottom: 0; }
  .cond-summary { display: none; font-size: 12px; color: var(--primary-text-color); margin-left: 8px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 45ch; }
  .condition-card.collapsed .cond-summary:not(:empty) { display: inline; }
  .rule-conditions-label { display: flex; align-items: center; justify-content: space-between; }
  .cond-collapse-all { border: none; background: transparent; color: var(--ca-primary); cursor: pointer; font-size: 12px; text-transform: none; font-weight: 500; letter-spacing: normal; padding: 0; }
  .cond-group-move { width: auto; padding: 2px 6px; font-size: 12px; }
  .cond-not { border: 1px solid var(--ca-border); background: transparent; color: var(--ca-secondary-text); border-radius: 10px; padding: 1px 8px; font-size: 11px; font-weight: 600; cursor: pointer; margin-right: 6px; }
  .cond-not.active { background: var(--error-color, #db4437); border-color: var(--error-color, #db4437); color: #fff; }
  .condition-card.negated { border-left: 3px solid var(--error-color, #db4437); }
  .chip-block { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 4px; padding: 2px 6px; border: 1px dashed var(--ca-border); border-radius: 12px; }
  .chip-op { font-size: 11px; color: var(--ca-secondary-text); }
  .chip-op-between { font-weight: 700; color: var(--ca-primary, #03a9f4); margin: 0 4px; }
  .chip-not { color: var(--error-color, #db4437); font-size: 11px; }
  .rule-conditions-label {
    font-size: 13px;
    font-weight: 600;
    color: var(--ca-secondary-text);
    text-transform: uppercase;
    letter-spacing: 0.5px;
    margin: 16px 0 8px;
  }
  /* Rule editor: a bar before the conditions, the actions and the notifications */
  .rule-editor .rule-conditions-label {
    color: var(--ca-primary);
    margin-top: 22px;
    padding-top: 16px;
    border-top: 2px solid color-mix(in srgb, var(--ca-primary) 70%, transparent);
  }
  .rule-no-conditions {
    font-size: 13px;
    color: var(--ca-secondary-text);
    margin-bottom: 8px;
  }
  .rule-condition-add {
    margin-top: 8px;
  }
  .rule-condition-type-select {
    padding: 8px;
    border: 1px solid var(--ca-border);
    border-radius: 8px;
    background: var(--primary-background-color, #fafafa);
    color: var(--primary-text-color);
    font-size: 13px;
    font-family: inherit;
  }
  .rule-editor-actions {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 16px;
    /* Stays in view while scrolling a long rule */
    position: sticky;
    bottom: 0;
    z-index: 2;
    padding: 10px 0;
    background: var(--ca-card-bg);
    border-top: 1px solid var(--ca-border);
  }

  /* Sends the saved actions: kept apart from Cancel / Save */
  .rule-editor-actions .rule-execute { margin-right: auto; }
  .rule-editor-actions .btn:disabled { opacity: 0.45; cursor: not-allowed; filter: none; }
  /* Phone: "Run now" on its own line, the three do not fit */
  @media (max-width: 600px) {
    .rule-editor-actions:has(.rule-execute) { flex-wrap: wrap; }
    .rule-editor-actions:has(.rule-execute) .btn { flex: 1; justify-content: center; }
    .rule-editor-actions:has(.rule-execute) .rule-execute { flex-basis: 100%; margin: 0; }
  }
  /* Entity suggestions show while typing: no drop-down arrow */
  .command-field input::-webkit-calendar-picker-indicator { display: none !important; }
  /* Entity field: name and current state of the entity on a line below */
  .entity-field { display: inline-flex; flex-direction: column; gap: 3px; min-width: 0; }
  .entity-hint { font-size: 12px; color: var(--secondary-text-color); line-height: 1.3; }
  .entity-hint:empty { display: none; }
  .entity-hint b { font-weight: 500; color: var(--primary-text-color); }
  .entity-hint-missing { color: var(--ca-warning); }
  .command-field.wide .entity-field { flex: 1; }
  .command-field.wide .entity-field input { width: 100%; box-sizing: border-box; }
  .form-group .entity-field { display: flex; }
  .command-field:has(.entity-hint:not(:empty)) { align-items: baseline; }

  /* Scenario card extras */
  .scenario-card-icon {
    --mdc-icon-size: 20px;
    margin-right: 6px;
  }
  .sc-actions {
    display: flex;
    gap: 6px;
  }
  .scenario-no-rules {
    font-size: 13px;
    color: var(--ca-secondary-text);
  }
  .sc-rule-disabled {
    text-decoration: line-through;
    opacity: 0.5;
  }

  /* Scenario icon picker */
  .icon-picker-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(44px, 1fr));
    gap: 6px;
    padding: 8px;
    border: 1px solid var(--ca-border);
    border-radius: 8px;
    background: var(--primary-background-color, #fafafa);
    max-height: 220px;
    overflow-y: auto;
  }
  .icon-picker-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 100%;
    aspect-ratio: 1 / 1;
    padding: 0;
    border: 1px solid transparent;
    border-radius: 6px;
    background: transparent;
    color: var(--primary-text-color);
    cursor: pointer;
    transition: background 0.12s ease, border-color 0.12s ease;
    --mdc-icon-size: 22px;
  }
  .icon-picker-btn:hover {
    background: color-mix(in srgb, var(--ca-primary) 10%, transparent);
    border-color: color-mix(in srgb, var(--ca-primary) 30%, transparent);
  }
  .icon-picker-btn.selected {
    background: color-mix(in srgb, var(--ca-primary) 18%, transparent);
    border-color: var(--ca-primary);
    color: var(--ca-primary);
  }
  .icon-picker-custom {
    margin-top: 8px;
  }
  .icon-picker-custom > summary {
    cursor: pointer;
    font-size: 12px;
    color: var(--ca-secondary-text);
    padding: 4px 0;
    list-style: none;
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
  .icon-picker-custom > summary::-webkit-details-marker { display: none; }
  .icon-picker-custom[open] > summary { color: var(--ca-primary); }
  .icon-picker-custom-body {
    margin-top: 6px;
  }
  .icon-picker-custom-body input {
    width: 100%;
    padding: 8px;
    border: 1px solid var(--ca-border);
    border-radius: 6px;
    background: var(--primary-background-color, #fafafa);
    color: var(--primary-text-color);
    font-size: 13px;
    font-family: inherit;
  }
  .icon-picker-custom-hint {
    font-size: 11px;
    color: var(--ca-secondary-text);
    margin-top: 4px;
    line-height: 1.4;
  }

  /* Log filter bar */
  .log-filter-bar {
    margin-bottom: 12px;
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
  }
  .log-filter {
    margin-bottom: 12px;
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .log-filter label { font-size: 13px; color: var(--ca-secondary-text); }
  .log-filter select {
    min-width: 220px; max-width: 100%;
    padding: 8px 12px;
    border: 1px solid var(--ca-border);
    border-radius: 8px;
    background: var(--primary-background-color, #fafafa);
    color: var(--primary-text-color);
    font-size: 14px;
    font-family: inherit;
  }
  .rule-filter-bar select { min-width: 150px; flex: 1 1 150px; max-width: 260px; }
  .rule-filter-count { font-size: 13px; color: var(--ca-secondary-text); white-space: nowrap; }
  .drag-handle.drag-handle-off { opacity: 0.25; cursor: default; }
  .log-filter select:focus { border-color: var(--ca-primary); outline: none; }
  .log-filter-note { font-size: 12px; color: var(--ca-secondary-text); }

  /* Responsive */
  @media (max-width: 768px) {
    .panel-container { padding: 8px; }
    .card-grid { grid-template-columns: 1fr; }
    .form-row { grid-template-columns: 1fr; }
    .tab-bar button { padding: 10px 14px; font-size: 13px; }
    .data-table th, .data-table td { padding: 10px 12px; font-size: 13px; }
    /* Settings: sidebar collapses to horizontal scrollable pill strip */
    .settings-shell {
      flex-direction: column;
      align-items: stretch;
      gap: 12px;
    }
    .settings-nav {
      flex: 0 0 auto;
      flex-direction: row;
      position: static;
      padding: 6px;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
      gap: 4px;
      /* Edge fade so users see there is more content to the side */
      -webkit-mask-image: linear-gradient(
        to right,
        transparent 0,
        black 18px,
        black calc(100% - 28px),
        transparent 100%
      );
      mask-image: linear-gradient(
        to right,
        transparent 0,
        black 18px,
        black calc(100% - 28px),
        transparent 100%
      );
      scrollbar-width: none;
      scroll-snap-type: x proximity;
    }
    .settings-nav::-webkit-scrollbar { display: none; }
    .settings-stack { gap: 16px; }
    .settings-stack .card-header { padding: 14px 16px 12px; }
    .settings-stack .card-body { padding: 16px 16px 20px; }
    .settings-stack .form-group { margin-bottom: 20px; }
    .settings-stack .form-row { grid-template-columns: 1fr; gap: 20px; margin-bottom: 20px; }
    .settings-stack .form-group input[type="number"],
    .settings-stack .form-group select,
    .settings-stack .form-group input[type="text"] { max-width: none; }
    .settings-nav-btn {
      flex: 0 0 auto;
      padding: 8px 12px;
      font-size: 13px;
      scroll-snap-align: start;
    }
    .settings-nav-btn .settings-nav-label {
      overflow: visible;
      text-overflow: unset;
    }
    /* Sticky first column when scrolling horizontally */
    .data-table th:first-child,
    .data-table td:first-child {
      position: sticky;
      left: 0;
      z-index: 1;
      background: var(--ca-card-bg);
      box-shadow: 2px 0 4px rgba(0, 0, 0, 0.15);
    }
    .data-table thead th:first-child {
      z-index: 2;
    }
    .data-table tbody tr:hover td:first-child,
    .data-table tbody tr.selected td:first-child {
      background: color-mix(in srgb, var(--ca-primary) 12%, var(--ca-card-bg));
    }
    .condition-card .cond-params { grid-template-columns: 1fr; }
    .panel-header {
      flex-direction: column;
      align-items: stretch;
      gap: 6px;
      padding: 12px 0 6px;
    }
    .header-left {
      justify-content: flex-start;
    }
    .header-right {
      justify-content: space-between;
      row-gap: 8px;
      padding-top: 6px;
      border-top: 1px solid var(--ca-border);
    }
    .info-bar {
      flex-basis: 100%;
      order: -1;
      font-size: 11px;
    }
  }
`;
