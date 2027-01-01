document.addEventListener("submit", (event) => {
  const source = event.submitter?.dataset.confirm != null ? event.submitter : event.target;
  const {confirm, confirmEn} = source.dataset;
  const message = document.documentElement.dataset.language === "en" && confirmEn ? confirmEn : confirm;
  if (message && !window.confirm(message)) event.preventDefault();
});
