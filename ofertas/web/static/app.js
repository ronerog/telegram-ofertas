// Confirmacao antes de acoes destrutivas (formularios com data-confirm).
// Fica em arquivo proprio para a pagina funcionar com uma CSP sem 'unsafe-inline'.
document.addEventListener("submit", (event) => {
  const message = event.target.dataset.confirm;
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});
