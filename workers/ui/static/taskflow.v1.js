(() => {
  document.body.addEventListener('htmx:afterSwap', (event) => {
    const focusTarget = event.target.querySelector?.('[role="status"], [role="alert"]');
    if (focusTarget) focusTarget.focus();
  });
})();
