export function setupOpenM3Menu(rootNode = document) {
  if (!rootNode?.addEventListener) {
    return;
  }

  const setOpen = (open) => {
    document.documentElement.classList.toggle('openm3-menu-open', open);
  };

  rootNode.addEventListener('click', (event) => {
    const menuAction = event.target.closest('[data-menu-action]');
    if (menuAction?.getAttribute('data-menu-action') === 'toggle') {
      event.preventDefault();
      setOpen(!document.documentElement.classList.contains('openm3-menu-open'));
      return;
    }

    if (event.target.closest('.dp-link')) {
      setOpen(false);
    }
  });
}
