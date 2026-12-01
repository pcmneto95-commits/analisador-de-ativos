/* tema.js - aplica o tema salvo (escuro por padrão) antes de a página aparecer. */
(function () {
  var t = "dark";
  try { t = localStorage.getItem("tema") === "light" ? "light" : "dark"; } catch (e) { /* sem armazenamento */ }
  document.documentElement.setAttribute("data-tema", t);
})();
