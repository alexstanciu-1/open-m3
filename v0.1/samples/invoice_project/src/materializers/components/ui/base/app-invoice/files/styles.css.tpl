:root {
  color-scheme: light;
  font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background: #f7faf9;
  color: #182527;
}

* {
  box-sizing: border-box;
}

body {
  margin: 0;
  min-height: 100vh;
  background: #f7faf9;
}

.dp-app {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 32px 20px;
}

.dp-view {
  width: min(680px, 100%);
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 28px;
  border: 1px solid #cbdad5;
  border-radius: 8px;
  background: #ffffff;
  box-shadow: 0 14px 42px rgba(30, 57, 52, 0.12);
}

.dp-text {
  margin: 0;
  line-height: 1.55;
  font-size: 16px;
}

.dp-text-title {
  font-size: 34px;
  line-height: 1.15;
  font-weight: 760;
  color: #123f47;
}

.dp-button {
  width: max-content;
  min-height: 40px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  padding: 0 16px;
  background: #20535c;
  color: white;
  font: inherit;
  font-weight: 650;
  cursor: pointer;
}

.dp-button:hover {
  background: #173f46;
}

.dp-button:focus-visible {
  outline: 3px solid #92d7c8;
  outline-offset: 2px;
}

.dp-bound-text {
  min-height: 28px;
  padding-top: 4px;
  color: #346169;
  font-weight: 620;
}

.dp-diagnostics {
  margin-top: 8px;
  border-top: 1px solid #e4ece9;
  padding-top: 12px;
  font-size: 13px;
  color: #526865;
}

.dp-diagnostics summary {
  cursor: pointer;
  font-weight: 650;
}

.dp-diagnostics pre {
  overflow: auto;
  max-height: 220px;
  margin: 10px 0 0;
  padding: 12px;
  border-radius: 6px;
  background: #f1f6f4;
}

.dp-app[data-dp-smoke="ok"] .dp-bound-text {
  border-left: 4px solid #2f7d32;
  padding-left: 10px;
}


.dp-list {
  display: grid;
  gap: 8px;
}

.dp-list-item {
  display: grid;
  grid-template-columns: minmax(180px, 1.6fr) repeat(3, minmax(72px, 0.55fr));
  gap: 10px;
  align-items: baseline;
  padding: 10px 0;
  border-top: 1px solid #e4ece9;
}

.dp-list-item .dp-text {
  font-size: 14px;
}

.dp-list-empty {
  color: #6a7f7b;
  font-weight: 500;
}

@media (max-width: 640px) {
  .dp-list-item {
    grid-template-columns: 1fr;
    gap: 4px;
  }
}

.invoice-state-loaded {
  box-shadow: inset 0 0 0 1px rgba(47, 125, 50, 0.22);
}

.invoice-state-draft {
  box-shadow: inset 0 0 0 1px rgba(167, 116, 21, 0.28);
}

.invoice-state-error {
  box-shadow: inset 0 0 0 1px rgba(172, 46, 46, 0.28);
}

.invoice-ready [data-dp-id="invoice_loaded_note"] {
  color: #20535c;
  font-weight: 650;
}

.invoice-line.invoice-row-even {
  background: #f8fbfa;
}

.invoice-line.invoice-row-odd {
  background: #eef6f3;
}

.dp-branch-case {
  display: contents;
}

.dp-input {
  min-height: 38px;
  width: min(100%, 360px);
  border: 1px solid #b9cbc7;
  border-radius: 6px;
  padding: 8px 10px;
  font: inherit;
  color: #173f46;
  background: #ffffff;
}

.dp-input:focus-visible {
  outline: 3px solid #92d7c8;
  outline-offset: 2px;
}

[data-dp-id="invoice_editor_panel"] {
  gap: 6px;
  padding: 10px 0;
}

.invoice-editor-active {
  border-left: 4px solid #92d7c8;
  padding-left: 10px;
}

[data-dp-id="invoice_advanced_panel"] {
  border-top: 1px dashed #b9cbc7;
  border-bottom: 1px dashed #b9cbc7;
  padding: 8px 0;
}

[data-dp-id="invoice_total"] {
  border: 1px solid #e4ece9;
  border-radius: 6px;
  padding: 8px 10px;
}

.invoice-total-highlight {
  font-weight: 750;
}

.dp-qcall-badge {
  display: inline-flex;
  gap: 8px;
  align-items: center;
  width: fit-content;
  border: 1px solid #b9cbc7;
  border-radius: 6px;
  padding: 6px 10px;
  background: #f8fbfa;
  color: #20535c;
}


[data-dp-id="invoice_root"] {
  width: min(1040px, 100%);
  gap: 18px;
}

[data-dp-id="invoice_title"] {
  letter-spacing: 0;
}

.dp-layout-nav {
  position: sticky;
  top: 12px;
  z-index: 5;
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 6px;
  align-items: center;
  padding: 6px;
  border: 1px solid #d3ded9;
  border-radius: 8px;
  background: rgba(250, 252, 251, 0.94);
  box-shadow: 0 10px 24px rgba(32, 83, 92, 0.10);
  backdrop-filter: blur(12px);
}

.dp-link {
  position: relative;
  min-width: 0;
  min-height: 48px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border: 1px solid transparent;
  border-radius: 7px;
  padding: 0 12px;
  color: #36575e;
  background: transparent;
  font-size: 0.92rem;
  font-weight: 680;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease, box-shadow 150ms ease;
}

.dp-link::before {
  width: 24px;
  height: 24px;
  display: inline-grid;
  place-items: center;
  flex: 0 0 auto;
  border-radius: 6px;
  background: #edf4f1;
  color: #20535c;
  font-size: 0.9rem;
  line-height: 1;
}

[data-dp-id="nav_dashboard"]::before { content: "D"; }
[data-dp-id="nav_workspace_invoices"]::before { content: "#"; }
[data-dp-id="nav_workspace_customers"]::before { content: "@"; }
[data-dp-id="nav_workspace_invoice_items"]::before { content: "+"; }
[data-dp-id="nav_reports"]::before { content: "%"; }

[data-openm3-menu-group] {
  min-width: 0;
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

[data-openm3-menu-group] > .dp-text {
  color: #667d82;
  font-size: 0.78rem;
  font-weight: 760;
  letter-spacing: 0;
  text-transform: uppercase;
}

[data-openm3-menu-level="nested"] {
  min-width: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.dp-link::after {
  position: absolute;
  right: 12px;
  bottom: 5px;
  left: 12px;
  height: 2px;
  border-radius: 999px;
  background: transparent;
  content: "";
}

.dp-link:hover,
.dp-link:focus-visible {
  color: #123f47;
  border-color: #c9d8d3;
  background: #f4f8f6;
  outline: none;
}

.dp-link:focus-visible {
  box-shadow: 0 0 0 3px rgba(146, 215, 200, 0.48);
}

.dp-link.is-active {
  color: #102f35;
  border-color: #b7cbc5;
  background: #ffffff;
  box-shadow: 0 6px 16px rgba(32, 83, 92, 0.13);
}

.dp-link.is-active::before {
  background: #20535c;
  color: #ffffff;
}

.dp-link.is-active::after {
  background: #2f8f7b;
}

@media (max-width: 760px) {
  [data-dp-id="invoice_root"] {
    padding: 20px;
  }

  .dp-layout-nav {
    position: static;
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    overflow: visible;
  }

  .dp-link {
    min-height: 44px;
    justify-content: flex-start;
    padding: 0 10px;
  }

  [data-dp-id="nav_reports"] {
    grid-column: 1 / -1;
  }
}

.customer-form {
  gap: 10px;
  padding: 14px;
  border: 1px solid #d7e4df;
  border-radius: 8px;
  background: #fbfdfc;
}

[data-dp-id="customers_page_list"] .dp-list-item {
  grid-template-columns: minmax(160px, 1.2fr) minmax(180px, 1.4fr) minmax(100px, 0.8fr);
}

[data-dp-id="customers_count"] {
  color: #20535c;
  font-weight: 700;
}

@media (max-width: 640px) {
  [data-dp-id="customers_page_list"] .dp-list-item {
    grid-template-columns: 1fr;
  }
}

[data-dp-id="invoices_page_list"] .dp-list-item,
[data-dp-id="customers_page_list"] .dp-list-item,
[data-dp-id="services_page_list"] .dp-list-item {
  grid-template-columns: minmax(130px, 1.1fr) minmax(150px, 1.2fr) minmax(110px, 0.9fr) minmax(90px, 0.7fr) auto auto;
  align-items: center;
}

[data-crud-action="edit"],
[data-crud-action="delete"],
[data-crud-action="load-more"],
[data-crud-action="add"],
[data-crud-action="save"],
[data-crud-action="cancel"] {
  min-height: 34px;
  padding: 0 12px;
}

[data-crud-action="delete"] {
  background: #8f2f2f;
}

[data-crud-action="delete"]:hover {
  background: #6f2424;
}

.crud-modal {
  position: fixed;
  inset: auto 24px 24px auto;
  z-index: 20;
  width: min(420px, calc(100vw - 32px));
  max-height: calc(100vh - 48px);
  overflow: auto;
  padding: 20px;
  box-shadow: 0 20px 54px rgba(18, 63, 71, 0.24);
}

.crud-modal::before {
  position: fixed;
  inset: 0;
  z-index: -1;
  background: rgba(24, 37, 39, 0.18);
  content: "";
}

.dp-page-outlet > .dp-view {
  width: 100%;
  box-shadow: none;
}

@media (max-width: 760px) {
  [data-dp-id="invoices_page_list"] .dp-list-item,
  [data-dp-id="customers_page_list"] .dp-list-item,
  [data-dp-id="services_page_list"] .dp-list-item {
    grid-template-columns: 1fr 1fr;
  }

  .crud-modal {
    inset: auto 12px 12px 12px;
    width: auto;
  }
}

/* Open M3 invoice sample: iOS-style app skin */
:root {
  --ios-bg: #f2f2f7;
  --ios-surface: #ffffff;
  --ios-group: #f7f7fb;
  --ios-line: rgba(60, 60, 67, 0.18);
  --ios-text: #1c1c1e;
  --ios-secondary: #6e6e73;
  --ios-blue: #007aff;
  --ios-red: #ff3b30;
  --ios-green: #34c759;
  background: var(--ios-bg);
  color: var(--ios-text);
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif;
}

body {
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.88), rgba(242, 242, 247, 0.96) 240px),
    var(--ios-bg);
}

.dp-app {
  display: block;
  padding: max(18px, env(safe-area-inset-top)) 16px max(28px, env(safe-area-inset-bottom));
}

.dp-view {
  border: 0;
  border-radius: 8px;
  background: var(--ios-surface);
  box-shadow: none;
}

[data-dp-id="invoice_root"] {
  width: min(980px, 100%);
  margin: 0 auto;
  padding: 0;
  gap: 14px;
  background: transparent;
}

[data-dp-id="invoice_title"] {
  padding: 4px 2px 0;
  color: var(--ios-text);
  font-size: 30px;
  font-weight: 780;
}

[data-dp-id="invoice_status"],
.dp-bound-text {
  width: 100%;
  min-height: 0;
  border: 0;
  border-radius: 8px;
  padding: 10px 12px;
  background: rgba(52, 199, 89, 0.12);
  color: #196b34;
  font-size: 14px;
  font-weight: 650;
}

.dp-page-outlet > .dp-view,
[data-dp-id$="_page"] {
  gap: 14px;
  border-radius: 8px;
  padding: 18px;
  background: var(--ios-surface);
}

.dp-text {
  color: var(--ios-text);
  font-size: 15px;
  line-height: 1.38;
}

.dp-text-title {
  color: var(--ios-text);
  font-size: 26px;
  line-height: 1.12;
  font-weight: 780;
}

.dp-layout-nav {
  position: sticky;
  top: 10px;
  z-index: 10;
  gap: 3px;
  border: 1px solid rgba(60, 60, 67, 0.12);
  border-radius: 8px;
  padding: 4px;
  background: rgba(246, 246, 250, 0.86);
  box-shadow: none;
  backdrop-filter: blur(18px) saturate(1.8);
}

.dp-link {
  min-height: 38px;
  border: 0;
  border-radius: 7px;
  padding: 0 10px;
  color: var(--ios-blue);
  font-size: 14px;
  font-weight: 650;
  box-shadow: none;
}

.dp-link::before,
.dp-link::after {
  display: none;
}

.dp-link:hover,
.dp-link:focus-visible {
  background: rgba(0, 122, 255, 0.08);
  color: var(--ios-blue);
  box-shadow: none;
}

.dp-link.is-active {
  background: var(--ios-surface);
  color: var(--ios-text);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.13);
}

.dp-button {
  min-height: 36px;
  border-radius: 8px;
  padding: 0 14px;
  background: var(--ios-blue);
  color: #ffffff;
  font-size: 14px;
  font-weight: 650;
  box-shadow: none;
}

.dp-button:hover {
  background: #006ee6;
}

.dp-button:active {
  transform: translateY(1px);
}

.dp-button:focus-visible,
.dp-input:focus-visible,
.dp-link:focus-visible {
  outline: 3px solid rgba(0, 122, 255, 0.22);
  outline-offset: 2px;
}

[data-crud-action="delete"] {
  background: var(--ios-red);
}

[data-crud-action="delete"]:hover {
  background: #e5332b;
}

[data-crud-action="load-more"] {
  align-self: center;
  background: rgba(0, 122, 255, 0.10);
  color: var(--ios-blue);
}

[data-crud-action="add"] {
  align-self: flex-start;
}

.dp-input {
  width: 100%;
  min-height: 42px;
  border: 1px solid var(--ios-line);
  border-radius: 8px;
  padding: 9px 12px;
  background: var(--ios-group);
  color: var(--ios-text);
  font-size: 15px;
}

.dp-input::placeholder {
  color: rgba(60, 60, 67, 0.48);
}

.dp-list {
  overflow: hidden;
  gap: 0;
  border: 1px solid var(--ios-line);
  border-radius: 8px;
  background: var(--ios-surface);
}

.dp-list-item,
[data-dp-id="invoices_page_list"] .dp-list-item,
[data-dp-id="customers_page_list"] .dp-list-item,
[data-dp-id="services_page_list"] .dp-list-item {
  min-height: 58px;
  grid-template-columns: minmax(130px, 1.15fr) minmax(150px, 1.25fr) minmax(100px, 0.9fr) minmax(80px, 0.7fr) auto auto;
  gap: 10px;
  border-top: 1px solid var(--ios-line);
  padding: 12px;
  background: var(--ios-surface);
}

.dp-list-item:first-child {
  border-top: 0;
}

.dp-list-item:hover {
  background: rgba(0, 122, 255, 0.035);
}

.dp-list-item .dp-text:first-child {
  font-weight: 700;
}

.dp-list-item .dp-text:not(:first-child) {
  color: var(--ios-secondary);
}

[data-dp-id="invoices_count"],
[data-dp-id="customers_count"],
[data-dp-id="services_count"] {
  width: fit-content;
  border-radius: 999px;
  padding: 5px 10px;
  background: rgba(0, 122, 255, 0.10);
  color: var(--ios-blue);
  font-size: 13px;
  font-weight: 700;
}

.invoice-line.invoice-row-even,
.invoice-line.invoice-row-odd {
  border-radius: 8px;
  background: var(--ios-group);
}

[data-dp-id="invoice_total"] {
  border: 0;
  border-radius: 8px;
  background: var(--ios-group);
}

.crud-modal {
  inset: auto 0 0 0;
  width: min(540px, 100%);
  max-height: min(76vh, 680px);
  margin: 0 auto;
  border-radius: 8px 8px 0 0;
  border: 0;
  padding: 18px 16px max(18px, env(safe-area-inset-bottom));
  background: var(--ios-surface);
  box-shadow: 0 -16px 42px rgba(0, 0, 0, 0.18);
}

.crud-modal::before {
  background: rgba(0, 0, 0, 0.28);
  backdrop-filter: blur(2px);
}

.crud-modal .dp-text-title {
  font-size: 22px;
}

.crud-modal .dp-button {
  width: 100%;
}

.crud-modal [data-crud-action="cancel"] {
  background: rgba(0, 122, 255, 0.10);
  color: var(--ios-blue);
}

.dp-diagnostics {
  border: 0;
  border-radius: 8px;
  padding: 12px;
  background: rgba(118, 118, 128, 0.10);
  color: var(--ios-secondary);
}

.dp-diagnostics pre {
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.72);
}

@media (max-width: 760px) {
  .dp-app {
    padding-right: 10px;
    padding-left: 10px;
  }

  [data-dp-id="invoice_title"] {
    font-size: 28px;
  }

  .dp-layout-nav {
    grid-template-columns: repeat(5, minmax(0, 1fr));
    overflow-x: auto;
  }

  .dp-link {
    min-width: 82px;
    min-height: 36px;
    justify-content: center;
    padding: 0 8px;
    font-size: 13px;
  }

  [data-dp-id="nav_reports"] {
    grid-column: auto;
  }

  .dp-page-outlet > .dp-view,
  [data-dp-id$="_page"] {
    padding: 15px 12px;
  }

  [data-dp-id="invoices_page_list"] .dp-list-item,
  [data-dp-id="customers_page_list"] .dp-list-item,
  [data-dp-id="services_page_list"] .dp-list-item {
    grid-template-columns: 1fr auto auto;
    gap: 7px 8px;
  }

  .dp-list-item .dp-text {
    grid-column: 1 / -1;
  }

  .dp-list-item [data-crud-action="edit"],
  .dp-list-item [data-crud-action="delete"] {
    grid-column: auto;
  }
}

/* Open M3 mobile app alignment pass */
.dp-app {
  padding-top: 22px;
}

[data-dp-id="invoice_root"] {
  max-width: 560px;
  gap: 18px;
}

[data-dp-id="app_header"] {
  width: 100%;
  gap: 12px;
  padding: 0;
  background: transparent;
}

[data-dp-id="app_top_bar"] {
  width: 100%;
  display: grid;
  grid-template-columns: 48px 1fr 48px;
  align-items: center;
  gap: 8px;
  padding: 4px 0 0;
  background: transparent;
}

[data-dp-id="app_menu_icon"],
[data-dp-id="app_more_icon"] {
  width: 48px;
  height: 42px;
  display: grid;
  place-items: center;
  color: #111111;
  font-size: 28px;
  line-height: 1;
}

[data-dp-id="app_menu_icon"]::before {
  width: 30px;
  height: 18px;
  border-top: 3px solid currentColor;
  border-bottom: 3px solid currentColor;
  content: "";
}

[data-dp-id="app_more_icon"] {
  font-size: 28px;
  font-weight: 800;
  letter-spacing: 1px;
}

[data-dp-id="app_identity"] {
  align-items: center;
  gap: 0;
  padding: 0;
  background: transparent;
}

[data-dp-id="app_title"] {
  color: #111111;
  font-size: 25px;
  line-height: 1.05;
  font-weight: 800;
  text-align: center;
}

[data-dp-id="app_subtitle"] {
  color: #7a7a80;
  font-size: 15px;
  line-height: 1.2;
  text-align: center;
}

[data-dp-id="app_subtitle"]::first-letter {
  color: #16c784;
}

[data-dp-id="app_search"] {
  min-height: 54px;
  display: flex;
  align-items: center;
  border-radius: 8px;
  padding: 0 16px 0 50px;
  background: #e9e9ee;
  color: #7a7a80;
  font-size: 24px;
  line-height: 1;
  position: relative;
}

[data-dp-id="app_search"]::before {
  position: absolute;
  left: 16px;
  width: 20px;
  height: 20px;
  border: 3px solid #8c8c92;
  border-radius: 999px;
  content: "";
}

[data-dp-id="app_search"]::after {
  position: absolute;
  left: 34px;
  top: 31px;
  width: 11px;
  height: 3px;
  border-radius: 999px;
  background: #8c8c92;
  transform: rotate(45deg);
  content: "";
}

.dp-layout-nav {
  position: static;
  display: flex;
  gap: 8px;
  overflow-x: auto;
  margin: 0 -16px;
  border-width: 1px 0;
  border-radius: 0;
  padding: 10px 16px;
  background: #ffffff;
  box-shadow: none;
}

.dp-link {
  min-width: max-content;
  min-height: 34px;
  border-radius: 999px;
  padding: 0 14px;
  background: transparent;
  color: #111111;
  font-size: 15px;
}

.dp-link.is-active {
  background: #111111;
  color: #ffffff;
  box-shadow: none;
}

.dp-page-outlet > .dp-view,
[data-dp-id$="_page"] {
  gap: 18px;
  padding: 0;
  background: transparent;
}

[data-dp-id$="_page_title"],
[data-dp-id="dashboard_section_title"] {
  margin-top: 2px;
  color: #111111;
  font-size: 27px;
  font-weight: 800;
}

[data-dp-id$="_page_intro"] {
  display: none;
}

[data-dp-id="dashboard_workspace_card"],
[data-dp-id="dashboard_summary_list"],
.dp-list {
  border: 0;
  border-radius: 0;
  background: transparent;
}

[data-dp-id="dashboard_workspace_card"] {
  gap: 12px;
  padding: 10px 0 18px;
  border-bottom: 1px solid rgba(60, 60, 67, 0.16);
}

[data-dp-id="dashboard_workspace_name"] {
  color: #111111;
  font-size: 26px;
  font-weight: 760;
}

[data-dp-id="dashboard_workspace_name"]::before {
  display: inline-block;
  width: 28px;
  height: 20px;
  margin-right: 12px;
  border: 3px solid #111111;
  border-radius: 6px;
  vertical-align: -2px;
  content: "";
}

[data-dp-id="dashboard_workspace_path"],
[data-dp-id="dashboard_workspace_status"] {
  color: #333333;
  font-size: 20px;
}

[data-dp-id="dashboard_summary_list"] {
  gap: 0;
}

[data-dp-id="dashboard_summary_list"] > .dp-text,
.dp-list-item,
[data-dp-id="invoices_page_list"] .dp-list-item,
[data-dp-id="customers_page_list"] .dp-list-item,
[data-dp-id="services_page_list"] .dp-list-item {
  min-height: 66px;
  border-top: 0;
  border-bottom: 1px solid rgba(60, 60, 67, 0.14);
  padding: 14px 0;
  background: transparent;
}

.dp-list-item:hover {
  background: transparent;
}

.dp-list-item .dp-text:first-child {
  color: #111111;
  font-size: 20px;
  font-weight: 620;
}

.dp-list-item .dp-text:not(:first-child) {
  color: #4d4d52;
  font-size: 15px;
}

[data-dp-id="invoices_count"],
[data-dp-id="customers_count"],
[data-dp-id="services_count"],
[data-dp-id$="_no_more"] {
  width: auto;
  padding: 0;
  background: transparent;
  color: #8a8a90;
  font-size: 14px;
  font-weight: 560;
}

[data-crud-action="add"] {
  position: sticky;
  bottom: 18px;
  z-index: 8;
  align-self: stretch;
  width: 100%;
  min-height: 64px;
  border-radius: 999px;
  background: #000000;
  color: #ffffff;
  font-size: 22px;
  font-weight: 760;
  box-shadow: 0 10px 24px rgba(0, 0, 0, 0.18);
  order: 20;
}

[data-crud-action="add"]::before {
  margin-right: 12px;
  content: "+";
  font-size: 30px;
  font-weight: 500;
  line-height: 1;
}

[data-crud-action="edit"],
[data-crud-action="delete"] {
  min-height: 32px;
  border-radius: 999px;
  padding: 0 12px;
  font-size: 13px;
}

[data-crud-action="edit"] {
  background: rgba(0, 122, 255, 0.10);
  color: #007aff;
}

[data-crud-action="delete"] {
  background: rgba(255, 59, 48, 0.12);
  color: #ff3b30;
}

[data-crud-action="load-more"] {
  background: transparent;
  color: #007aff;
  box-shadow: none;
}

.dp-diagnostics,
[data-dp-id$="_page_result"] {
  display: none !important;
}

.crud-modal {
  border-radius: 22px 22px 0 0;
}

@media (max-width: 760px) {
  [data-dp-id="invoice_root"] {
    max-width: none;
  }

  .dp-layout-nav {
    margin-right: -10px;
    margin-left: -10px;
  }

  [data-dp-id="invoices_page_list"] .dp-list-item,
  [data-dp-id="customers_page_list"] .dp-list-item,
  [data-dp-id="services_page_list"] .dp-list-item {
    grid-template-columns: 1fr auto auto;
  }
}

/* Open M3 responsive left rail */
@media (min-width: 900px) {
  .dp-app {
    padding: 28px 28px 36px;
  }

  [data-dp-id="invoice_root"] {
    width: min(1180px, 100%);
    max-width: none;
    display: grid;
    grid-template-columns: 260px minmax(0, 1fr);
    grid-template-rows: auto 1fr;
    column-gap: 36px;
    align-items: start;
    margin: 0 auto;
  }

  [data-dp-id="app_header"],
  .dp-page-outlet,
  [data-dp-id$="_page"],
  [data-dp-id="crud_modal"] {
    grid-column: 2;
  }

  [data-dp-id="app_top_bar"] {
    grid-template-columns: 1fr auto;
    min-height: 58px;
  }

  [data-dp-id="app_menu_icon"] {
    display: none;
  }

  [data-dp-id="app_identity"] {
    align-items: flex-start;
  }

  [data-dp-id="app_title"],
  [data-dp-id="app_subtitle"] {
    text-align: left;
  }

  [data-dp-id="app_more_icon"] {
    justify-self: end;
  }

  [data-dp-id="app_search"] {
    max-width: 620px;
  }

  .dp-layout-nav {
    grid-column: 1;
    grid-row: 1 / span 2;
    position: sticky;
    top: 28px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-height: calc(100vh - 64px);
    margin: 0;
    border: 0;
    border-radius: 0;
    padding: 54px 0 24px;
    overflow: visible;
    background: transparent;
  }

  .dp-layout-nav::before {
    margin: 0 6px 24px;
    color: #111111;
    font-size: 31px;
    line-height: 1;
    font-weight: 800;
    content: "Open M3";
  }

  .dp-layout-nav::after {
    margin: auto 16px 0;
    border-radius: 999px;
    padding: 18px 22px;
    background: #000000;
    color: #ffffff;
    font-size: 20px;
    font-weight: 760;
    text-align: center;
    content: "+  New task";
  }

  .dp-link {
    width: 100%;
    min-height: 58px;
    justify-content: flex-start;
    border-radius: 8px;
    padding: 0 18px 0 56px;
    color: #111111;
    font-size: 22px;
    font-weight: 720;
  }

  .dp-link::before {
    position: absolute;
    left: 18px;
    display: block;
    width: 22px;
    height: 22px;
    border: 3px solid currentColor;
    border-radius: 7px;
    background: transparent;
    content: "";
  }

  [data-dp-id="nav_dashboard"]::before {
    border-radius: 999px;
  }

  [data-dp-id="nav_workspace_invoices"]::before,
  [data-dp-id="nav_workspace_customers"]::before,
  [data-dp-id="nav_workspace_invoice_items"]::before {
    border-top-width: 8px;
  }

  [data-dp-id="nav_reports"]::before {
    border-radius: 999px;
    box-shadow: 11px 0 0 -5px currentColor, -11px 0 0 -5px currentColor;
  }

  .dp-link:hover,
  .dp-link:focus-visible {
    background: rgba(0, 0, 0, 0.05);
    color: #111111;
  }

  .dp-link.is-active {
    background: #f0f0f1;
    color: #111111;
    box-shadow: none;
  }

  .dp-page-outlet > .dp-view,
  [data-dp-id$="_page"] {
    max-width: 760px;
  }
}

@media (max-width: 899px) {
  .dp-layout-nav {
    display: none;
  }
}

/* Open M3 mobile drawer menu */
[data-dp-id="app_menu_icon"] {
  cursor: pointer;
}

@media (max-width: 899px) {
  .openm3-menu-open body {
    overflow: hidden;
  }

  .openm3-menu-open body::before {
    position: fixed;
    inset: 0;
    z-index: 29;
    background: rgba(0, 0, 0, 0.18);
    content: "";
  }

  .openm3-menu-open .dp-layout-nav {
    position: fixed;
    inset: 0 auto 0 0;
    z-index: 30;
    width: min(82vw, 360px);
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin: 0;
    border: 0;
    border-radius: 0 22px 22px 0;
    padding: max(58px, env(safe-area-inset-top)) 16px max(22px, env(safe-area-inset-bottom));
    overflow-y: auto;
    background: #ffffff;
    box-shadow: 16px 0 48px rgba(0, 0, 0, 0.18);
  }

  .openm3-menu-open .dp-layout-nav::before {
    margin: 0 6px 20px;
    color: #111111;
    font-size: 31px;
    line-height: 1;
    font-weight: 800;
    content: "Open M3";
  }

  .openm3-menu-open .dp-layout-nav::after {
    margin: auto 6px 0;
    border-radius: 999px;
    padding: 18px 22px;
    background: #000000;
    color: #ffffff;
    font-size: 20px;
    font-weight: 760;
    text-align: center;
    content: "+  New task";
  }

  .openm3-menu-open .dp-link {
    width: 100%;
    min-height: 58px;
    justify-content: flex-start;
    border-radius: 8px;
    padding: 0 18px 0 56px;
    color: #111111;
    font-size: 22px;
    font-weight: 720;
  }

  .openm3-menu-open .dp-link::before {
    position: absolute;
    left: 18px;
    display: block;
    width: 22px;
    height: 22px;
    border: 3px solid currentColor;
    border-radius: 7px;
    background: transparent;
    content: "";
  }

  .openm3-menu-open [data-dp-id="nav_dashboard"]::before {
    border-radius: 999px;
  }

  .openm3-menu-open [data-dp-id="nav_workspace_invoices"]::before,
  .openm3-menu-open [data-dp-id="nav_workspace_customers"]::before,
  .openm3-menu-open [data-dp-id="nav_workspace_invoice_items"]::before {
    border-top-width: 8px;
  }

  .openm3-menu-open [data-dp-id="nav_reports"]::before {
    border-radius: 999px;
    box-shadow: 11px 0 0 -5px currentColor, -11px 0 0 -5px currentColor;
  }

  .openm3-menu-open .dp-link.is-active {
    background: #f0f0f1;
    color: #111111;
  }
}

/* Open M3 wide backend-app density */
@media (min-width: 900px) {
  :root {
    --backend-bg: #f5f6f8;
    --backend-panel: #ffffff;
    --backend-border: #d9dde5;
    --backend-muted: #657083;
    --backend-text: #172033;
    --backend-accent: #2563eb;
  }

  body {
    background: var(--backend-bg);
  }

  .dp-app {
    min-height: 100vh;
    padding: 18px 22px;
    background: var(--backend-bg);
  }

  [data-dp-id="invoice_root"] {
    width: min(1440px, 100%);
    grid-template-columns: 228px minmax(0, 1fr);
    column-gap: 22px;
  }

  .dp-layout-nav {
    top: 18px;
    min-height: calc(100vh - 36px);
    gap: 4px;
    border: 1px solid var(--backend-border);
    border-radius: 8px;
    padding: 16px 10px;
    background: var(--backend-panel);
  }

  .dp-layout-nav::before {
    margin: 0 8px 14px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--backend-border);
    color: var(--backend-text);
    font-size: 18px;
    font-weight: 760;
    content: "Open M3";
  }

  .dp-layout-nav::after {
    display: none;
  }

  .dp-link {
    min-height: 36px;
    border-radius: 6px;
    padding: 0 10px 0 38px;
    color: #344054;
    font-size: 14px;
    font-weight: 620;
  }

  .dp-link::before {
    left: 12px;
    width: 16px;
    height: 16px;
    border-width: 2px;
    border-radius: 5px;
  }

  [data-dp-id="nav_workspace_invoices"]::before,
  [data-dp-id="nav_workspace_customers"]::before,
  [data-dp-id="nav_workspace_invoice_items"]::before {
    border-top-width: 6px;
  }

  [data-dp-id="nav_reports"]::before {
    box-shadow: 8px 0 0 -4px currentColor, -8px 0 0 -4px currentColor;
  }

  .dp-link:hover,
  .dp-link:focus-visible {
    background: #f1f5f9;
    color: var(--backend-text);
  }

  .dp-link.is-active {
    background: #eaf1ff;
    color: #1d4ed8;
  }

  [data-dp-id="app_header"] {
    gap: 10px;
    border: 1px solid var(--backend-border);
    border-radius: 8px;
    padding: 14px 16px;
    background: var(--backend-panel);
  }

  [data-dp-id="app_top_bar"] {
    min-height: 34px;
  }

  [data-dp-id="app_title"] {
    color: var(--backend-text);
    font-size: 22px;
    font-weight: 760;
  }

  [data-dp-id="app_more_icon"] {
    width: 32px;
    height: 32px;
    border-radius: 6px;
    color: var(--backend-muted);
    font-size: 20px;
  }

  [data-dp-id="app_more_icon"]:hover {
    background: #f1f5f9;
  }

  [data-dp-id="app_search"] {
    max-width: 460px;
    min-height: 36px;
    border: 1px solid var(--backend-border);
    border-radius: 6px;
    padding: 0 12px 0 38px;
    background: #ffffff;
    color: var(--backend-muted);
    font-size: 14px;
  }

  [data-dp-id="app_search"]::before {
    left: 13px;
    width: 13px;
    height: 13px;
    border-width: 2px;
  }

  [data-dp-id="app_search"]::after {
    left: 25px;
    top: 23px;
    width: 8px;
    height: 2px;
  }

  .dp-page-outlet > .dp-view,
  [data-dp-id$="_page"] {
    max-width: none;
    gap: 12px;
    border: 1px solid var(--backend-border);
    border-radius: 8px;
    padding: 16px;
    background: var(--backend-panel);
  }

  [data-dp-id$="_page_title"],
  [data-dp-id="dashboard_section_title"] {
    margin: 0;
    color: var(--backend-text);
    font-size: 20px;
    font-weight: 740;
  }

  [data-dp-id$="_page_intro"] {
    display: block;
    color: var(--backend-muted);
    font-size: 13px;
  }

  [data-dp-id="invoices_count"],
  [data-dp-id="customers_count"],
  [data-dp-id="services_count"],
  [data-dp-id$="_no_more"] {
    color: var(--backend-muted);
    font-size: 12px;
    font-weight: 560;
  }

  .dp-list {
    overflow: hidden;
    border: 1px solid var(--backend-border);
    border-radius: 8px;
    background: #ffffff;
  }

  .dp-list-item,
  [data-dp-id="invoices_page_list"] .dp-list-item,
  [data-dp-id="customers_page_list"] .dp-list-item,
  [data-dp-id="services_page_list"] .dp-list-item {
    min-height: 44px;
    grid-template-columns: minmax(140px, 1.1fr) minmax(160px, 1.2fr) minmax(110px, 0.8fr) minmax(80px, 0.55fr) auto auto;
    gap: 10px;
    align-items: center;
    border-bottom: 1px solid #edf0f5;
    padding: 8px 10px;
    background: #ffffff;
  }

  .dp-list-item:hover {
    background: #f8fafc;
  }

  .dp-list-item .dp-text:first-child {
    color: var(--backend-text);
    font-size: 13px;
    font-weight: 650;
  }

  .dp-list-item .dp-text:not(:first-child) {
    color: #475467;
    font-size: 13px;
  }

  .dp-button,
  [data-crud-action="add"],
  [data-crud-action="edit"],
  [data-crud-action="delete"],
  [data-crud-action="load-more"],
  [data-crud-action="save"],
  [data-crud-action="cancel"] {
    min-height: 30px;
    border-radius: 6px;
    padding: 0 10px;
    font-size: 12px;
    font-weight: 650;
    box-shadow: none;
  }

  [data-crud-action="add"] {
    position: static;
    z-index: auto;
    order: 0;
    align-self: flex-start;
    width: auto;
    min-height: 32px;
    background: var(--backend-accent);
    color: #ffffff;
    font-size: 13px;
  }

  [data-crud-action="add"]::before {
    margin-right: 6px;
    font-size: 16px;
  }

  [data-crud-action="edit"] {
    background: #eff6ff;
    color: #1d4ed8;
  }

  [data-crud-action="delete"] {
    background: #fff1f2;
    color: #be123c;
  }

  [data-crud-action="load-more"] {
    color: var(--backend-accent);
  }

  .dp-input {
    min-height: 34px;
    border-radius: 6px;
    background: #ffffff;
    font-size: 13px;
  }

  .crud-modal {
    inset: 50% auto auto 50%;
    width: min(460px, calc(100vw - 48px));
    max-height: calc(100vh - 80px);
    border-radius: 8px;
    padding: 18px;
    transform: translate(-50%, -50%);
    box-shadow: 0 24px 64px rgba(15, 23, 42, 0.24);
  }

  .crud-modal .dp-button {
    width: auto;
  }

  .crud-modal [data-crud-action="cancel"] {
    background: #f1f5f9;
    color: #344054;
  }

  [data-dp-id="dashboard_workspace_card"],
  [data-dp-id="dashboard_summary_list"] {
    border: 1px solid var(--backend-border);
    border-radius: 8px;
    padding: 12px;
    background: #ffffff;
  }

  [data-dp-id="dashboard_workspace_name"] {
    font-size: 16px;
  }

  [data-dp-id="dashboard_workspace_name"]::before {
    width: 18px;
    height: 14px;
    margin-right: 8px;
    border-width: 2px;
    border-radius: 4px;
  }

  [data-dp-id="dashboard_workspace_path"],
  [data-dp-id="dashboard_workspace_status"] {
    color: var(--backend-muted);
    font-size: 13px;
  }
}

/* Open M3 dashboard cleanup */
[data-dp-id="invoice_items"] {
  overflow: visible;
  gap: 0;
  border: 0;
  background: transparent;
}

[data-dp-id="invoice_items"] .dp-list-item {
  display: block;
  min-height: 0;
  border-bottom: 0;
  padding: 0;
}

[data-dp-id="invoice_line_component"] {
  width: 100%;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto auto;
  align-items: center;
  gap: 10px;
  border-bottom: 1px solid rgba(60, 60, 67, 0.14);
  border-radius: 0;
  padding: 12px 0;
  background: transparent;
}

[data-dp-id="invoice_line_component"] .dp-text {
  min-width: 0;
  font-size: 15px;
}

[data-dp-id="invoice_item_description"] {
  font-weight: 650;
}

[data-dp-id="invoice_item_qty"],
[data-dp-id="invoice_item_unit"],
[data-dp-id="invoice_item_total"] {
  color: #4d4d52;
  text-align: right;
  white-space: nowrap;
}

[data-dp-id="invoice_reload"] {
  align-self: flex-start;
  width: auto;
}

@media (max-width: 640px) {
  [data-dp-id="invoice_line_component"] {
    grid-template-columns: 1fr auto;
    gap: 6px 10px;
  }

  [data-dp-id="invoice_item_description"] {
    grid-column: 1 / -1;
  }

  [data-dp-id="invoice_item_total"] {
    font-weight: 700;
  }
}

@media (min-width: 900px) {
  [data-dp-id="invoice_dashboard_page"] {
    display: grid;
    grid-template-columns: minmax(0, 1.1fr) minmax(320px, 0.9fr);
    gap: 14px;
  }

  [data-dp-id="dashboard_section_title"] {
    grid-column: 1 / -1;
  }

  [data-dp-id="dashboard_workspace_card"],
  [data-dp-id="dashboard_summary_list"] {
    align-self: start;
  }

  [data-dp-id="invoice_items"] {
    grid-column: 1 / -1;
    border: 1px solid var(--backend-border);
    border-radius: 8px;
    background: #ffffff;
  }

  [data-dp-id="invoice_items"] .dp-list-item {
    padding: 0 12px;
  }

  [data-dp-id="invoice_line_component"] {
    min-height: 40px;
    padding: 8px 0;
  }

  [data-dp-id="invoice_line_component"] .dp-text {
    font-size: 13px;
  }

  [data-dp-id="invoice_reload"] {
    grid-column: 1 / -1;
  }
}

/* Open M3 mobile dashboard cleanup */
@media (max-width: 640px) {
  [data-dp-id="invoice_dashboard_page"] {
    gap: 14px;
  }

  [data-dp-id="dashboard_section_title"] {
    font-size: 24px;
  }

  [data-dp-id="dashboard_workspace_card"] {
    gap: 7px;
    min-height: 0;
    padding: 6px 0 12px;
  }

  [data-dp-id="dashboard_workspace_name"] {
    font-size: 21px;
  }

  [data-dp-id="dashboard_workspace_name"]::before {
    width: 22px;
    height: 16px;
    margin-right: 10px;
    border-width: 2px;
    border-radius: 5px;
  }

  [data-dp-id="dashboard_workspace_path"],
  [data-dp-id="dashboard_workspace_status"] {
    color: #55555b;
    font-size: 15px;
    line-height: 1.3;
  }

  [data-dp-id="dashboard_summary_list"] {
    gap: 0;
    border: 0;
    border-radius: 0;
    padding: 0;
    background: transparent;
  }

  [data-dp-id="dashboard_summary_list"] > .dp-text {
    min-height: 46px;
    display: flex;
    align-items: center;
    border-bottom: 1px solid rgba(60, 60, 67, 0.14);
    padding: 10px 0;
    color: #111111;
    font-size: 17px;
    line-height: 1.25;
  }

  [data-dp-id="invoice_items"] {
    display: grid;
    gap: 0;
    overflow: visible;
    border: 0;
    padding: 0;
  }

  [data-dp-id="invoice_items"] .dp-list-item {
    display: block;
    min-height: 0;
    border-bottom: 0;
    padding: 0;
  }

  [data-dp-id="invoice_line_component"] {
    width: 100%;
    min-height: 62px;
    display: grid;
    grid-template-columns: minmax(0, 1fr) max-content;
    grid-template-rows: auto auto;
    align-items: center;
    gap: 4px 12px;
    border-bottom: 1px solid rgba(60, 60, 67, 0.14);
    padding: 10px 0;
    background: transparent;
  }

  [data-dp-id="invoice_line_component"] .dp-text {
    min-width: 0;
    font-size: 14px;
    line-height: 1.25;
  }

  [data-dp-id="invoice_item_description"] {
    grid-column: 1;
    grid-row: 1;
    overflow: hidden;
    color: #111111;
    font-weight: 650;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  [data-dp-id="invoice_item_total"] {
    grid-column: 2;
    grid-row: 1;
    color: #111111;
    font-weight: 720;
    text-align: right;
    white-space: nowrap;
  }

  [data-dp-id="invoice_item_qty"] {
    grid-column: 1;
    grid-row: 2;
    color: #77777d;
    white-space: nowrap;
  }

  [data-dp-id="invoice_item_unit"] {
    grid-column: 2;
    grid-row: 2;
    color: #77777d;
    text-align: right;
    white-space: nowrap;
  }

  [data-dp-id="invoice_reload"] {
    min-height: 40px;
    align-self: flex-start;
    border-radius: 999px;
    padding: 0 16px;
  }
}

/* Open M3 mobile dashboard invoice-line specificity fix */
@media (max-width: 640px) {
  [data-dp-id="invoice_line_component"] [data-dp-id="invoice_item_description"] {
    grid-column: 1;
    grid-row: 1;
  }

  [data-dp-id="invoice_line_component"] [data-dp-id="invoice_item_total"] {
    grid-column: 2;
    grid-row: 1;
  }

  [data-dp-id="invoice_line_component"] [data-dp-id="invoice_item_qty"] {
    grid-column: 1;
    grid-row: 2;
  }

  [data-dp-id="invoice_line_component"] [data-dp-id="invoice_item_unit"] {
    grid-column: 2;
    grid-row: 2;
  }
}
