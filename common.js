/* Shared helpers: API client, auth storage, toasts, modals, formatting, calendar, widgets. */
const API_BASE = "/api";

const Auth = {
  get token() { return localStorage.getItem("hr_token"); },
  get user() { try { return JSON.parse(localStorage.getItem("hr_user") || "null"); } catch { return null; } },
  save(token, user) { localStorage.setItem("hr_token", token); localStorage.setItem("hr_user", JSON.stringify(user)); },
  clear() { localStorage.removeItem("hr_token"); localStorage.removeItem("hr_user"); },
  logout() { Auth.clear(); location.href = "/"; },
};

async function api(path, opts = {}) {
  const headers = {};
  let body = opts.body;
  if (body !== undefined && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  if (Auth.token) headers.Authorization = "Bearer " + Auth.token;
  let res;
  try {
    res = await fetch(API_BASE + path, { method: opts.method || (body !== undefined ? "POST" : "GET"), headers, body });
  } catch {
    throw new Error("Can't reach the server. Check your connection.");
  }
  if (res.status === 401 && !opts.noRedirect) { Auth.logout(); throw new Error("Session expired"); }
  const isJson = (res.headers.get("content-type") || "").includes("application/json");
  const data = isJson ? await res.json() : null;
  if (!res.ok) throw new Error((data && data.error) || `Request failed (${res.status})`);
  return data;
}

async function downloadAuthed(path, filename) {
  const res = await fetch(API_BASE + path, { headers: { Authorization: "Bearer " + Auth.token } });
  if (!res.ok) { toast("Download failed", "error"); return; }
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename || "file" });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function toast(msg, type = "") {
  let box = $("#toasts");
  if (!box) { box = Object.assign(document.createElement("div"), { id: "toasts" }); document.body.appendChild(box); }
  const t = Object.assign(document.createElement("div"), { className: "toast " + type, textContent: msg });
  box.appendChild(t);
  setTimeout(() => t.remove(), type === "error" ? 6000 : 3500);
}

/* Run an async action with a busy button. */
async function busy(btn, fn) {
  const label = btn ? btn.innerHTML : "";
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>'; }
  try { return await fn(); }
  catch (e) { toast(e.message, "error"); }
  finally { if (btn) { btn.disabled = false; btn.innerHTML = label; } }
}

/* ---------- formatting ---------- */
const fmtDateTime = (iso) => iso ? new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" }) : "—";
const fmtDate = (iso) => iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—";
const fmtTime = (iso) => new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
const dayKey = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const rupees = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");
const fileSize = (b) => b > 1048576 ? (b / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1024)) + " KB";
function stars(n, max = 5) {
  if (!n) return '<span class="muted">—</span>';
  return `<span class="stars" title="${n}/${max}">${"★".repeat(n)}<span class="off">${"★".repeat(max - n)}</span></span>`;
}
const STATUS_BADGE = {
  scheduled: "info", in_progress: "warn", submitted: "", expired: "bad",
  booked: "warn", details_sent: "info", completed: "ok", cancelled: "bad", paid: "ok", failed: "bad",
};
const STATUS_LABEL = { details_sent: "Details sent", in_progress: "In progress" };
const badge = (s) => `<span class="badge ${STATUS_BADGE[s] ?? ""}">${esc(STATUS_LABEL[s] || (s[0].toUpperCase() + s.slice(1)))}</span>`;

/* ---------- modal ---------- */
function openModal(title, html, { wide = false } = {}) {
  const bg = document.createElement("div");
  bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true">
    <div class="modal-head"><h2>${esc(title)}</h2><button type="button" aria-label="Close">×</button></div>
    <div class="modal-body">${html}</div></div>`;
  const close = () => bg.remove();
  bg.addEventListener("click", (e) => { if (e.target === bg) close(); });
  $(".modal-head button", bg).onclick = close;
  document.body.appendChild(bg);
  return { el: $(".modal-body", bg), close };
}

/* ---------- month calendar ----------
   Calendar(el, { onSelect(key), marked(key) -> bool, minDate: Date, maxDate: Date }) */
function Calendar(el, { onSelect, marked = () => false, minDate = null, maxDate = null } = {}) {
  el.classList.add("cal");
  const view = new Date(); view.setDate(1);
  let selected = null;
  const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  function render() {
    const y = view.getFullYear(), m = view.getMonth();
    const first = new Date(y, m, 1).getDay();
    const days = new Date(y, m + 1, 0).getDate();
    const todayKey = dayKey(new Date());
    let html = `<div class="cal-head"><button type="button" data-nav="-1" aria-label="Previous month">‹</button>
      <span>${view.toLocaleString(undefined, { month: "long", year: "numeric" })}</span>
      <button type="button" data-nav="1" aria-label="Next month">›</button></div><div class="cal-grid">`;
    html += DOW.map((d) => `<div class="cal-dow">${d}</div>`).join("");
    html += "<div></div>".repeat(first);
    for (let d = 1; d <= days; d++) {
      const dt = new Date(y, m, d);
      const k = dayKey(dt);
      const end = new Date(y, m, d, 23, 59, 59);
      const disabled = (minDate && end < minDate) || (maxDate && dt > maxDate);
      const mk = !disabled && marked(k);
      html += `<button type="button" class="cal-day ${k === todayKey ? "today" : ""} ${mk ? "marked" : ""} ${k === selected ? "selected" : ""}"
        data-day="${k}" ${disabled ? "disabled" : ""}>${d}${mk ? '<span class="dot"></span>' : ""}</button>`;
    }
    el.innerHTML = html + "</div>";
    $$("[data-nav]", el).forEach((b) => (b.onclick = () => { view.setMonth(view.getMonth() + Number(b.dataset.nav)); render(); }));
    $$("[data-day]", el).forEach((b) => (b.onclick = () => { selected = b.dataset.day; render(); onSelect && onSelect(selected); }));
  }
  render();
  return {
    refresh: render,
    get selected() { return selected; },
    goTo(key) { const [yy, mm] = key.split("-").map(Number); view.setFullYear(yy, mm - 1, 1); selected = key; render(); },
  };
}

/* ---------- tag input ---------- */
function TagInput(el, initial = [], { placeholder = "Type and press Enter", suggestions = [] } = {}) {
  let values = [...initial];
  const listId = "dl-" + Math.random().toString(36).slice(2);
  function render() {
    el.className = "tags";
    el.innerHTML = values.map((v, i) => `<span class="tag">${esc(v)}<button type="button" data-i="${i}" aria-label="Remove">×</button></span>`).join("")
      + `<input type="text" placeholder="${esc(placeholder)}" list="${listId}"><datalist id="${listId}">${suggestions.map((s) => `<option value="${esc(s)}">`).join("")}</datalist>`;
    const input = $("input", el);
    $$("button[data-i]", el).forEach((b) => (b.onclick = () => { values.splice(Number(b.dataset.i), 1); render(); }));
    const add = () => {
      input.value.split(",").map((s) => s.trim()).filter(Boolean).forEach((v) => {
        if (!values.some((x) => x.toLowerCase() === v.toLowerCase())) values.push(v);
      });
      input.value = ""; render(); $("input", el).focus();
    };
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); }
      else if (e.key === "Backspace" && !input.value && values.length) { values.pop(); render(); $("input", el).focus(); }
    });
    input.addEventListener("change", () => { if (suggestions.includes(input.value)) add(); });
    input.addEventListener("blur", () => { if (input.value.trim()) add(); });
  }
  render();
  return { get values() { return [...values]; }, set(v) { values = [...v]; render(); } };
}

/* ---------- repeatable list (projects / experience) ---------- */
function RepeatList(el, fields, items = [], addLabel = "Add") {
  let rows = items.map((x) => ({ ...x }));
  function sync() {
    $$(".repeat-item", el).forEach((item, i) => fields.forEach((f) => { rows[i][f.key] = $(`[data-k="${f.key}"]`, item).value; }));
  }
  function render() {
    el.innerHTML = rows.map((r, i) => `<div class="repeat-item">
      <button type="button" class="btn ghost sm remove" data-rm="${i}">Remove</button>
      ${fields.map((f) => `<div class="field"><label>${esc(f.label)}</label>${f.type === "textarea"
        ? `<textarea data-k="${f.key}" rows="2" placeholder="${esc(f.placeholder || "")}">${esc(r[f.key])}</textarea>`
        : `<input type="${f.type || "text"}" data-k="${f.key}" value="${esc(r[f.key])}" placeholder="${esc(f.placeholder || "")}">`}</div>`).join("")}
    </div>`).join("") + `<button type="button" class="btn secondary sm" data-add>+ ${esc(addLabel)}</button>`;
    $$("[data-rm]", el).forEach((b) => (b.onclick = () => { sync(); rows.splice(Number(b.dataset.rm), 1); render(); }));
    $("[data-add]", el).onclick = () => { sync(); rows.push(Object.fromEntries(fields.map((f) => [f.key, ""]))); render(); };
  }
  render();
  return { get values() { sync(); return rows.filter((r) => Object.values(r).some((v) => String(v).trim())); }, set(v) { rows = v.map((x) => ({ ...x })); render(); } };
}

/* ---------- star rating input ---------- */
function StarInput(el, value = 0) {
  let v = value;
  function render() {
    el.className = "star-input";
    el.innerHTML = [1, 2, 3, 4, 5].map((n) => `<button type="button" data-n="${n}" class="${n <= v ? "on" : ""}" aria-label="${n} star">★</button>`).join("");
    $$("button", el).forEach((b) => (b.onclick = () => { v = Number(b.dataset.n); render(); }));
  }
  render();
  return { get value() { return v; } };
}

function loadScript(src) {
  return new Promise((resolve, reject) => {
    if ($(`script[src="${src}"]`)) return resolve();
    const s = Object.assign(document.createElement("script"), { src, onload: resolve, onerror: () => reject(new Error("Could not load payment window.")) });
    document.head.appendChild(s);
  });
}

/* Password field show/hide toggles */
function wirePasswordToggles(root = document) {
  $$(".toggle-pw", root).forEach((b) => (b.onclick = () => {
    const input = b.previousElementSibling;
    input.type = input.type === "password" ? "text" : "password";
    b.textContent = input.type === "password" ? "Show" : "Hide";
  }));
}
