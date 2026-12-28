import { mountSurvey } from "./survey.js";
import { mountAdmin } from "./admin.js";

const appEl = document.getElementById("app");
const btnContrast = document.getElementById("btn-contrast");
const btnFontDec = document.getElementById("btn-font-dec");
const btnFontInc = document.getElementById("btn-font-inc");

if (btnContrast) {
  btnContrast.addEventListener("click", () => {
    document.body.classList.toggle("high-contrast");
  });
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

let fontScale = 1;
function updateFontScale(delta) {
  fontScale = Math.min(1.4, Math.max(0.85, Number((fontScale + delta).toFixed(2))));
  document.documentElement.style.setProperty("--font-scale", String(fontScale));
}
btnFontDec.addEventListener("click", () => updateFontScale(-0.1));
btnFontInc.addEventListener("click", () => updateFontScale(0.1));

const path = window.location.pathname;
if (path === "/admin" || window.location.hash === "#/admin") {
  appEl.classList.add("admin-wide");
  mountAdmin(appEl);
} else if (path.startsWith("/encuesta/")) {
  const slug = path.split("/encuesta/")[1].replace(/\/+$/, "") || "sapu-lampa";
  mountSurvey(appEl, slug);
} else {
  mountSurvey(appEl, "sapu-lampa");
}
