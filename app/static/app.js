const $ = (s) => document.querySelector(s);
const log = $("#log"), form = $("#form"), input = $("#input"), sendBtn = $("#send");
const sessionsNav = $("#sessions"), titleEl = $("#chat-title"), welcome = $("#welcome");
const appEl = $(".app"), scrim = $("#scrim");

let sessionId = new URLSearchParams(location.search).get("c");
let sessions = [];
let busy = false;

const ICON = {
  plane: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z"/></svg>',
  edit: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" d="M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4"/></svg>',
  trash: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>',
  ext: '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" d="M14 4h6v6M20 4l-9 9M18 14v6H4V6h6"/></svg>',
};

const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
};
const dur = (m) => (m == null ? "" : `${Math.floor(m / 60)}h ${m % 60}m`);
const clock = (s) => (s ? s.slice(11, 16) : "");
const day = (s) => {
  if (!s) return "";
  const d = new Date(s.slice(0, 10) + "T00:00:00");
  return isNaN(d) ? "" : d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
};
const ago = (iso) => {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
};
// Tiny markdown for bot replies: escapes HTML first, then bold, italics, code and https links.
const md = (src) => {
  const esc = src.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  return esc
    .replace(/\[([^\]]+)\]\((https:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/^#{1,6}\s+(.*)$/gm, "<strong>$1</strong>");
};
const scrollDown =() => requestAnimationFrame(() => (log.scrollTop = log.scrollHeight));

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}

/* ---------- rendering ---------- */

function renderTickets(flights) {
  const wrap = el("div", "tickets");
  const head = el("div", "tickets-head");
  head.append(el("span", "", `${flights.length} option${flights.length > 1 ? "s" : ""}, cheapest first`), el("span", "", day(flights[0]?.departs)));
  wrap.append(head);
  for (const f of flights) {
    const t = el("article", "ticket" + (f.best ? " best" : ""));
    const main = el("div", "main");

    const top = el("div", "top");
    top.append(el("span", "airline", (f.airlines || []).join(", ") || "Airline"));
    if (f.best) top.append(el("span", "badge best", "Best pick"));
    if (f.price_level === "low") top.append(el("span", "badge low", "Low price"));

    const line = el("div", "flightline");
    const a = el("div", "pt"); a.append(el("div", "time", clock(f.departs)), el("div", "code", f.from));
    const b = el("div", "pt end"); b.append(el("div", "time", clock(f.arrives)), el("div", "code", f.to));
    const path = el("div", "path");
    path.append(el("span", "", `${dur(f.duration_mins)} · ${f.stops === 0 ? "Nonstop" : f.stops + " stop" + (f.stops > 1 ? "s" : "")}`));
    line.append(a, path, b);
    main.append(top, line);

    const stub = el("div", "stub");
    const price = el("div", "price", String(f.price));
    price.append(el("small", "", f.currency || ""));
    const link = el("a");
    link.href = f.link; link.target = "_blank"; link.rel = "noopener noreferrer";
    link.append("Google Flights");
    link.insertAdjacentHTML("beforeend", ICON.ext);
    stub.append(price, link);

    t.append(main, stub);
    wrap.append(t);
  }
  return wrap;
}

function addUser(text) {
  const row = el("div", "row user");
  row.append(el("div", "bubble", text));
  log.append(row);
}

function addBot({ content, flights, error, pending } = {}) {
  const row = el("div", "row bot");
  const av = el("div", "avatar"); av.innerHTML = ICON.plane;
  const stack = el("div", "stack");
  row.append(av, stack);
  if (pending) {
    const b = el("div", "bubble");
    b.innerHTML = '<span class="typing"><i></i><i></i><i></i><em>Searching fares…</em></span>';
    stack.append(b);
  } else {
    if (content) {
      const b = el("div", "bubble" + (error ? " error" : ""));
      b.innerHTML = md(content);
      stack.append(b);
    }
    if (flights?.length) stack.append(renderTickets(flights));
  }
  log.append(row);
  return row;
}

function clearLog() {
  log.querySelectorAll(".row").forEach((n) => n.remove());
}

function renderSessions() {
  sessionsNav.replaceChildren();
  if (!sessions.length) {
    sessionsNav.append(el("div", "empty-list", "No chats yet. Start one!"));
    return;
  }
  for (const s of sessions) {
    const item = el("div", "session" + (s.id === sessionId ? " active" : ""));
    const a = el("a");
    a.href = `?c=${s.id}`;
    a.append(el("span", "t", s.title), el("span", "d", ago(s.updated_at)));
    a.addEventListener("click", (e) => { e.preventDefault(); openSession(s.id); });

    const actions = el("div", "actions");
    const ren = el("button"); ren.type = "button"; ren.title = "Rename"; ren.setAttribute("aria-label", "Rename chat"); ren.innerHTML = ICON.edit;
    ren.addEventListener("click", () => renameSession(s));
    const del = el("button"); del.type = "button"; del.title = "Delete"; del.setAttribute("aria-label", "Delete chat"); del.innerHTML = ICON.trash;
    del.addEventListener("click", () => deleteSession(s));
    actions.append(ren, del);

    item.append(a, actions);
    sessionsNav.append(item);
  }
}

function setUrl(id) {
  const url = id ? `?c=${id}` : location.pathname;
  history.replaceState(null, "", url);
}

/* ---------- session actions ---------- */

async function loadSessions() {
  try { sessions = await api("/api/sessions"); } catch { sessions = []; }
  renderSessions();
}

function newChat() {
  sessionId = null;
  setUrl(null);
  clearLog();
  welcome.hidden = false;
  titleEl.textContent = "New trip";
  renderSessions();
  closeDrawer();
  input.focus();
}

async function openSession(id) {
  closeDrawer();
  try {
    const data = await api(`/api/sessions/${id}`);
    sessionId = data.id;
    setUrl(id);
    clearLog();
    welcome.hidden = data.messages.length > 0;
    titleEl.textContent = data.title;
    for (const m of data.messages) {
      if (m.role === "user") addUser(m.content);
      else addBot({ content: m.content, flights: m.flights });
    }
    renderSessions();
    scrollDown();
  } catch {
    newChat();
  }
}

async function renameSession(s) {
  const title = prompt("Rename chat", s.title)?.trim();
  if (!title || title === s.title) return;
  try {
    const upd = await api(`/api/sessions/${s.id}`, { method: "PATCH", body: JSON.stringify({ title }) });
    s.title = upd.title;
    if (s.id === sessionId) titleEl.textContent = upd.title;
    renderSessions();
  } catch (err) { alert(`Couldn't rename: ${err.message}`); }
}

async function deleteSession(s) {
  if (!confirm(`Delete "${s.title}"? This can't be undone.`)) return;
  try {
    await api(`/api/sessions/${s.id}`, { method: "DELETE" });
    sessions = sessions.filter((x) => x.id !== s.id);
    if (s.id === sessionId) newChat(); else renderSessions();
  } catch (err) { alert(`Couldn't delete: ${err.message}`); }
}

/* ---------- chat ---------- */

async function send(text) {
  if (busy) return;
  busy = true; sendBtn.disabled = true;
  welcome.hidden = true;
  addUser(text);
  const pending = addBot({ pending: true });
  scrollDown();

  try {
    const data = await api("/api/chat", { method: "POST", body: JSON.stringify({ session_id: sessionId, message: text }) });
    pending.remove();
    addBot({ content: data.reply, flights: data.flights });
    sessionId = data.session.id;
    setUrl(sessionId);
    titleEl.textContent = data.session.title;
    sessions = [data.session, ...sessions.filter((s) => s.id !== sessionId)];
    renderSessions();
  } catch (err) {
    pending.remove();
    addBot({ content: `Something went wrong: ${err.message}. Try again.`, error: true });
  } finally {
    busy = false; sendBtn.disabled = false;
    scrollDown();
    input.focus();
  }
}

/* ---------- wiring ---------- */

function autosize() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 180) + "px";
}
function openDrawer() { appEl.classList.add("drawer"); scrim.hidden = false; }
function closeDrawer() { appEl.classList.remove("drawer"); scrim.hidden = true; }

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || busy) return;
  input.value = ""; autosize();
  send(text);
});
input.addEventListener("input", autosize);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
});
document.querySelectorAll(".suggestion").forEach((b) =>
  b.addEventListener("click", () => send(b.lastChild.textContent.trim()))
);
$("#new-chat").addEventListener("click", newChat);
$("#menu").addEventListener("click", openDrawer);
scrim.addEventListener("click", closeDrawer);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });

loadSessions();
if (sessionId) openSession(sessionId);
