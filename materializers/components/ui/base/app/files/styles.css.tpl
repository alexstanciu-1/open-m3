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
  width: min(720px, 100%);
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

.dp-button:focus-visible,
.dp-input:focus-visible,
.dp-link:focus-visible {
  outline: 3px solid #92d7c8;
  outline-offset: 2px;
}

.dp-bound-text {
  min-height: 28px;
  padding-top: 4px;
  color: #346169;
  font-weight: 620;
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

.dp-input::placeholder {
  color: #76908b;
}

.dp-layout-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.dp-link {
  display: inline-flex;
  align-items: center;
  min-height: 38px;
  border-radius: 6px;
  padding: 0 12px;
  color: #20535c;
  text-decoration: none;
  font-weight: 650;
}

.dp-link:hover,
.dp-link:focus-visible,
.dp-link.is-active {
  background: #e8f3f0;
}

.dp-page-outlet > .dp-view {
  width: 100%;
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

@media (max-width: 640px) {
  .dp-app {
    padding: 18px 12px;
  }

  .dp-view {
    padding: 20px;
  }

  .dp-text-title {
    font-size: 28px;
  }

  .dp-list-item {
    grid-template-columns: 1fr;
    gap: 4px;
  }
}
