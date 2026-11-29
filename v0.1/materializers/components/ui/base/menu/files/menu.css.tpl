.dp-layout-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  border: 0;
  border-radius: 0;
  padding: 0;
  background: transparent;
  box-shadow: none;
}

.dp-link {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 38px;
  border-radius: 6px;
  padding: 0 12px;
  color: #20535c;
  background: transparent;
  text-decoration: none;
  font-weight: 650;
}

.dp-link::before,
.dp-link::after,
.dp-layout-nav::before,
.dp-layout-nav::after {
  display: none;
  content: none;
}

.dp-link:hover,
.dp-link:focus-visible,
.dp-link.is-active {
  background: #e8f3f0;
}

[data-openm3-menu-group] {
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
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

[data-menu-action="toggle"] {
  cursor: pointer;
}

@media (max-width: 760px) {
  .dp-layout-nav {
    display: none;
  }

  .openm3-menu-open .dp-layout-nav {
    position: fixed;
    z-index: 30;
    top: 0;
    right: 0;
    bottom: 0;
    left: auto;
    width: min(320px, 86vw);
    display: flex;
    flex-direction: column;
    align-items: stretch;
    padding: 72px 18px 18px;
    border-left: 1px solid #cbdad5;
    background: #ffffff;
    box-shadow: -20px 0 48px rgba(30, 57, 52, 0.18);
  }

  .openm3-menu-open [data-openm3-menu-group],
  .openm3-menu-open [data-openm3-menu-level="nested"] {
    display: flex;
    flex-direction: column;
    align-items: stretch;
  }

  .openm3-menu-open .dp-link {
    justify-content: flex-start;
    width: 100%;
  }
}
