"use strict";

const byId = id => document.getElementById(id);
const dialog = byId("dialog");
const frame = document.querySelector("iframe");
const sources = {
  connected: ["На связи", "Из готового текста получаем срок обещания. Аудио нет."],
  waiting: ["Выключено", "Включите распознавание в «Читаю чат». Подключимся сами."],
  paused: ["На паузе", "Пропускаем новые фразы. Таймер не останавливаем."],
  unsupported: ["Нужен мост", "Перезапустите «Читаю чат» с локальным мостом. Подробнее в справке."],
  offline: ["Не запущено", "Откройте «Читаю чат». Подключимся автоматически."],
  error: ["Нет связи", "Панель не видит приложение. Пробуем подключиться снова."]
};
const prompts = {
  reset: [
    "Начать новый эфир?",
    "Текущий чек исчезнет, а статистика обнулится. Восстановить её не получится.",
    "Начать эфир"
  ],
  quit: [
    "Завершить приложение?",
    "Оверлей отключится, таймер и статистика сбросятся. «Читаю чат» продолжит работать независимо.",
    "Завершить"
  ],
  help: [
    "Как подключить OBS",
    "Панель и источник работают на одном компьютере.",
    "Понятно"
  ]
};

let state = null;
let posting = false;
let stopped = false;
let pending = null;
let revision = 0;
let pollTimer;
let notificationTimer;

function notify(text) {
  clearTimeout(notificationTimer);
  byId("notice").textContent = text;
  byId("notice").hidden = false;
  notificationTimer = setTimeout(() => { byId("notice").hidden = true; }, 3300);
}

function clock(seconds) {
  const whole = Math.max(0, Math.floor(seconds));
  const parts = [Math.floor(whole / 60) % 60, whole % 60];
  if (whole >= 3600) parts.unshift(Math.floor(whole / 3600));
  return parts.map(part => String(part).padStart(2, "0")).join(":");
}

function updateButtons() {
  for (const id of ["test", "public", "duration", "pause", "quit", "reset", "done", "cancel", "skip"]) {
    byId(id).disabled = !state || posting || stopped;
  }
}

function updatePreview(ticket) {
  const local = ticket?.demo && !ticket.public;
  const kind = byId("kind");
  kind.textContent = !ticket ? "Пример" : local ? "Локальный тест" : ticket.demo ? "Тест в OBS" : "Для OBS";
  kind.dataset.mode = ticket && !local ? "public" : "local";
  byId("previewHint").textContent = !ticket
    ? "В ожидании чека в OBS ничего не видно."
    : local ? "Тест виден только здесь. Статистика не изменится."
    : ticket.demo ? "Этот тест виден в OBS и не влияет на статистику."
    : "На чеке только цифры и статус, без текста речи.";
}

function render(next) {
  if (state?.token !== next?.token || next?.ticket) byId("public").checked = false;
  state = next;
  updateButtons();
  const source = state?.paused ? "paused" : state?.source ?? "error";
  const [label, hint] = sources[source] ?? sources.error;
  if (byId("source").dataset.status !== source) {
    byId("source").dataset.status = source;
    byId("connection").textContent = label;
    byId("connectionHint").textContent = hint;
  }
  const paused = state?.paused;
  byId("pause").querySelector("use").setAttribute("href", paused ? "#i-play" : "#i-pause");
  byId("pause").querySelector("span").textContent = paused ? "Продолжить" : "Пауза";
  byId("pause").title = paused ? "Возобновить приём обещаний" : "Приостановить только приём новых обещаний";
  byId("idleTitle").textContent = !state ? "Подключаемся…" : paused ? "Приём на паузе" :
    source === "connected" ? "Ждём обещание" : "Тест без микрофона";
  for (const key of ["total", "ontime", "late"]) {
    byId(key).textContent = state?.stats[key] ?? "—";
  }

  const ticket = state?.ticket;
  byId("ticket").hidden = !ticket;
  byId("idle").hidden = !!ticket;
  frame.hidden = !state;
  updatePreview(ticket);
  if (!state) {
    byId("kind").textContent = "Нет связи";
    byId("previewHint").textContent = "Предпросмотр недоступен.";
  }
  if (!ticket) return;

  const running = ticket.status === "running";
  const late = ticket.status === "late" || ticket.elapsed > ticket.limit;
  byId("ticketTitle").textContent = !running
    ? late ? "Выполнено с опозданием" : "Выполнено в срок"
    : ticket.demo ? "Тестовый чек" : "Чек № " + String(ticket.number).padStart(3, "0");
  byId("timer").textContent = "Прошло " + clock(ticket.elapsed) + "  /  Обещано " + clock(ticket.limit);
  byId("overdue").hidden = !late;
  byId("overdue").textContent = ticket.overdue ? "+" + ticket.overdue + "%" : "<1%";
  byId("done").hidden = !running;
  byId("cancel").hidden = !running;
  byId("cancel").title = ticket.demo ? "Убрать тестовый чек" : "Убрать ложное срабатывание из статистики";
  byId("skip").hidden = !running || !ticket.demo || (ticket.limit === 300 && ticket.elapsed >= 2820);
}

async function poll() {
  if (posting || stopped) return;
  const current = revision;
  try {
    const response = await fetch("/api/state", { cache: "no-store", signal: AbortSignal.timeout(3000) });
    if (!response.ok) throw new Error();
    const next = await response.json();
    if (revision !== current) return;
    if (!state && frame.hidden) frame.src = "/overlay?preview=1";
    render(next);
  } catch {
    if (revision === current) render(null);
  } finally {
    if (revision === current && !stopped) pollTimer = setTimeout(poll, state ? 480 : 1300);
  }
}

async function send(action, number = state?.ticket?.number ?? null) {
  if (!state || posting || stopped) return;
  clearTimeout(pollTimer);
  revision++;
  posting = true;
  updateButtons();
  const request = { action, number, public: action === "test" && byId("public").checked };
  if (action === "test") {
    request.limit = Number(byId("duration").value);
    byId("public").checked = false;
  }
  try {
    const response = await fetch("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Token": state.token },
      body: JSON.stringify(request),
      signal: AbortSignal.timeout(4500)
    });
    if (response.status === 409) {
      notify("Чек уже изменился. Проверьте новое состояние.");
    } else if (!response.ok) {
      notify("Не удалось выполнить действие. Проверьте состояние панели.");
    } else if (action === "quit") {
      stopped = true;
      frame.remove();
      byId("app").hidden = true;
      byId("closed").hidden = false;
    } else if (action === "reset") {
      notify("Новый эфир начат. Счётчики сброшены.");
    } else if (action === "cancel") {
      notify("Чек убран. В статистике он не учитывается.");
    } else if (action === "skip") {
      notify("Пример просрочки на 840 % при обещании на 5 минут.");
    }
  } catch {
    notify("Нет ответа от приложения. Обновляем состояние.");
  } finally {
    posting = false;
    if (!stopped) poll();
  }
}

function showPrompt(action) {
  pending = { action, number: state?.ticket?.number ?? null, token: state?.token };
  const [title, description, confirmation] = prompts[action];
  byId("dialogTitle").textContent = title;
  byId("description").textContent = description;
  byId("confirm").textContent = confirmation;
  byId("instructions").hidden = action !== "help";
  byId("dismiss").hidden = action === "help";
  dialog.showModal();
}

byId("dismiss").onclick = () => dialog.close();
byId("confirm").onclick = () => {
  dialog.close();
  if (pending.action === "help") return;
  if (!state || state.token !== pending.token) return notify("Связь изменилась. Повторите действие.");
  send(pending.action, pending.number);
};
for (const action of ["help", "reset", "quit"]) byId(action).onclick = () => showPrompt(action);
for (const action of ["test", "skip", "cancel", "done"]) byId(action).onclick = () => send(action);
byId("pause").onclick = () => send(state?.paused ? "resume" : "pause");
byId("duration").onchange = () => {
  byId("example").textContent = byId("duration").value === "10" ?
    "Через десять секунд вернусь" : "Щас за пять минут сделаю";
};
byId("public").onchange = () => {
  if (byId("public").checked) notify("Следующий тест будет виден зрителям в OBS.");
};
document.addEventListener("visibilitychange", () => {
  if (document.hidden) byId("public").checked = false;
});
byId("address").value = location.origin + "/overlay";
byId("address").onclick = () => byId("address").select();
byId("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(byId("address").value);
    notify("Адрес для OBS скопирован.");
  } catch {
    byId("address").focus();
    byId("address").select();
    notify("Адрес выделен. Нажмите Ctrl + C.");
  }
};
poll();
