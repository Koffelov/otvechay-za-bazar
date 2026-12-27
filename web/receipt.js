"use strict";

const preview = new URLSearchParams(location.search).get("preview") === "1";
const endpoint = preview ? "/api/overlay?preview=1" : "/api/overlay";
const sample = { number: 47, limit: 300, elapsed: 2820, status: "running", overdue: 840, demo: true };
const byId = id => document.getElementById(id);
const stage = byId("stage");
const receipt = byId("receipt");
let previous = "";

function resize() {
  stage.style.setProperty("--scale", Math.min(innerWidth / 480, innerHeight / 720));
}
window.addEventListener("resize", resize);
resize();

function duration(seconds) {
  const whole = Math.max(0, Math.floor(seconds));
  const pair = n => String(n).padStart(2, "0");
  const hours = Math.floor(whole / 3600);
  return (hours ? hours + ":" : "") + pair(Math.floor(whole / 60) % 60) + ":" + pair(whole % 60);
}

function valid(t) {
  return t && Number.isSafeInteger(t.number) && t.number >= 0 &&
    Number.isSafeInteger(t.limit) && t.limit > 0 &&
    Number.isFinite(t.elapsed) && t.elapsed >= 0 &&
    Number.isSafeInteger(t.overdue) && t.overdue >= 0 &&
    ["running", "done", "late"].includes(t.status) && typeof t.demo === "boolean";
}

function put(id, value) {
  const node = byId(id);
  if (node.textContent !== value) node.textContent = value;
}

function clearReceipt() {
  stage.hidden = true;
  previous = "";
}

function render(ticket) {
  // Only render numbers and fixed labels. The public overlay never fabricates a ticket.
  const t = preview && ticket === null ? sample : ticket;
  if (!valid(t)) return clearReceipt();
  const running = t.status === "running";
  const failed = t.status === "late" || (running && t.elapsed > t.limit);
  const mode = failed ? "failed" : running ? "open" : "kept";
  const key = [t === sample, t.number, t.demo, t.limit].join("/");
  const fresh = previous !== key;
  const strike = fresh || receipt.dataset.mode !== mode;

  put("serial", String(t.number).padStart(4, "0"));
  byId("badge").hidden = !t.demo;
  put("badge", t === sample ? "ПРИМЕР" : "ТЕСТ");
  put("status", running ? (failed ? "ПРОСРОЧЕНО" : "В РАБОТЕ") : (failed ? "С ОПОЗДАНИЕМ" : "ВЫПОЛНЕНО"));
  put("limit", duration(t.limit));
  put("clock", duration(t.elapsed));
  byId("fill").style.transform = "scaleX(" + Math.min(t.elapsed / t.limit, 1) + ")";
  put("label", failed ? "Просрочка" : running ? "Осталось" : "В запасе");
  put("value", failed ? (t.overdue ? "+" + t.overdue + "%" : "<1%") : duration(Math.ceil(t.limit - t.elapsed)));
  put("stamp", failed ? "БАЗАР НЕ ВЫВЕЗ" : running ? "СЛОВО ДАНО" : "СЛОВО СДЕРЖАЛ");

  receipt.dataset.mode = mode;
  stage.hidden = false;
  if (strike) {
    stage.className = "";
    if (t !== sample) {
      // Re-arm the CSS animations once per receipt or status change, never per poll.
      void stage.offsetWidth;
      stage.className = fresh ? "print strike" : "strike";
    }
  }
  previous = key;
}

async function poll() {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 1800);
  try {
    const response = await fetch(endpoint, { cache: "no-store", signal: controller.signal });
    if (!response.ok) throw new Error();
    render((await response.json()).ticket);
  } catch {
    clearReceipt();
  } finally {
    clearTimeout(timeout);
    setTimeout(poll, 500);
  }
}
poll();
