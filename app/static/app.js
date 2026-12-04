"use strict";

// ------------------------------------------------------------ утилиты
const $app = document.getElementById("app");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let META = null;
let ME = null;

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {}, credentials: "same-origin" };
  if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, init);
  let data = null;
  try { data = await res.json(); } catch (_) { /* пусто */ }
  if (res.status === 401) { ME = null; go("#/login"); throw new Error("Нужно войти"); }
  if (!res.ok) throw new Error((data && (data.error || data.detail?.[0]?.msg)) || "Ошибка " + res.status);
  return data;
}

function toast(text) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = text;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 2800);
}

function go(hash) { if (location.hash !== hash) location.hash = hash; else route(); }

function timeAgo(iso) {
  const d = (Date.now() - new Date(iso).getTime()) / 1000;
  if (d < 60) return "только что";
  if (d < 3600) return Math.floor(d / 60) + " мин назад";
  if (d < 86400) return Math.floor(d / 3600) + " ч назад";
  return new Date(iso).toLocaleDateString("ru-RU", { day: "numeric", month: "short" });
}

const STATUS = {
  found: { t: "Найден", c: "" },
  contacted: { t: "Написали", c: "accent" },
  replied: { t: "Ответил", c: "accent" },
  negotiating: { t: "Переговоры", c: "warn" },
  agreed: { t: "Договорились", c: "ok" },
  declined: { t: "Отказ", c: "bad" },
  rejected: { t: "Не подходит", c: "" },
  no_contact: { t: "Нет контактов", c: "" },
};
const FUNNEL = [
  ["found", "#9ca3af"], ["contacted", "#60a5fa"], ["replied", "#2563eb"],
  ["negotiating", "#f59e0b"], ["agreed", "#16a34a"], ["declined", "#ef4444"],
];
const badge = (st) => `<span class="badge ${STATUS[st]?.c || ""}">${esc(STATUS[st]?.t || st)}</span>`;
const modeName = (m) => (m === "sell" ? "Ищу покупателей" : "Ищу поставщиков");
const who = (m, many) => (m === "sell" ? (many ? "покупатели" : "покупатель") : (many ? "поставщики" : "поставщик"));

function funnel(counts) {
  const total = FUNNEL.reduce((a, [k]) => a + (counts[k] || 0), 0);
  if (!total) return "";
  return `<div class="funnel">${FUNNEL.map(([k, col]) => counts[k] ? `<i style="width:${(counts[k] / total) * 100}%;background:${col}"></i>` : "").join("")}</div>
    <div class="legend">${FUNNEL.filter(([k]) => counts[k]).map(([k, col]) => `<span><i style="background:${col}"></i>${STATUS[k].t}: ${counts[k]}</span>`).join("")}</div>`;
}

function layout(html, tab) {
  $app.innerHTML = `<div class="wrap">${html}</div>
  <nav class="tabbar">
    <a href="#/" class="${tab === "home" ? "on" : ""}"><span class="ico">◎</span>Сводка</a>
    <a href="#/campaigns" class="${tab === "campaigns" ? "on" : ""}"><span class="ico">☰</span>Поиски</a>
    <a href="#/new" class="${tab === "new" ? "on" : ""}"><span class="ico">＋</span>Новый</a>
    <a href="#/settings" class="${tab === "settings" ? "on" : ""}"><span class="ico">⚙</span>Настройки</a>
  </nav>`;
}

function bindForm(form, handler) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = form.querySelector("button[type=submit]");
    if (btn) btn.disabled = true;
    try { await handler(Object.fromEntries(new FormData(form))); }
    catch (err) { toast(err.message); }
    finally { if (btn) btn.disabled = false; }
  });
}

function choice(container, name, onChange) {
  container.querySelectorAll(".option").forEach((el) => el.addEventListener("click", () => {
    container.querySelectorAll(".option").forEach((x) => x.classList.remove("on"));
    el.classList.add("on");
    const input = container.querySelector(`input[name=${name}]`);
    input.value = el.dataset.value;
    if (onChange) onChange(el.dataset.value);
  }));
}

// ------------------------------------------------------------ вход
function viewAuth(mode) {
  const reg = mode === "register";
  $app.innerHTML = `<div class="wrap auth">
    <div class="logo">◎</div>
    <h1>${reg ? "Регистрация" : "Вход"}</h1>
    <p class="muted">ИИ находит поставщиков или покупателей, пишет им и ведёт переговоры. Вам — только итог.</p>
    <form id="f">
      <label>Почта</label><input name="email" type="email" autocomplete="email" required>
      <label>Пароль</label><input name="password" type="password" minlength="6" autocomplete="${reg ? "new-password" : "current-password"}" required>
      ${reg ? `
      <label>Название компании</label><input name="company_name" placeholder="ООО «Ромашка»">
      <label>Кто вы</label>
      <div class="choice" id="role">
        <input type="hidden" name="role" value="buyer">
        <div class="option on" data-value="buyer"><b>Ищу поставщиков</b><span>Закупаю товар, нужны выгодные поставщики</span></div>
        <div class="option" data-value="supplier"><b>Я поставщик</b><span>Продаю товар, ищу покупателей</span></div>
        <div class="option" data-value="both"><b>И то и другое</b><span>Закупаю и продаю</span></div>
      </div>
      <label class="row" style="color:var(--text)"><input type="checkbox" name="consent" style="width:auto"> Согласен с <a href="/privacy" target="_blank">правилами и политикой данных</a></label>` : ""}
      <p></p>
      <button class="full" type="submit">${reg ? "Создать аккаунт" : "Войти"}</button>
    </form>
    <p style="text-align:center;margin-top:16px">${reg ? `Уже есть аккаунт? <a href="#/login">Войти</a>` : `Нет аккаунта? <a href="#/register">Зарегистрироваться</a>`}</p>
  </div>`;
  const form = document.getElementById("f");
  if (reg) choice(document.getElementById("role"), "role");
  bindForm(form, async (d) => {
    if (reg) d.consent = !!d.consent;
    ME = await api(reg ? "/api/register" : "/api/login", { method: "POST", body: d });
    go(reg ? "#/new" : "#/");
  });
}

// ------------------------------------------------------------ сводка
async function viewHome() {
  layout(`<h1>Сводка</h1><p class="muted">Загрузка…</p>`, "home");
  const d = await api("/api/dashboard");
  const c = d.counts;
  const contacted = (c.contacted || 0) + (c.replied || 0) + (c.negotiating || 0) + (c.agreed || 0) + (c.declined || 0);
  const answered = (c.replied || 0) + (c.negotiating || 0) + (c.agreed || 0);
  const found = contacted + (c.found || 0);
  const warns = [];
  if (!META.llm_configured) warns.push(`<div class="alert bad">ИИ не подключён: администратору нужно указать ключ OPENAI_API_KEY.</div>`);
  if (!ME.mail_connected) warns.push(`<div class="alert">Почта не подключена — ИИ готовит сообщения, но отправлять их придётся вручную. <a href="#/settings">Подключить</a></div>`);
  if (META.telegram_configured && !ME.telegram_connected) warns.push(`<div class="alert info">Подключите Telegram, чтобы получать уведомления. <a href="#/settings">Подключить</a></div>`);

  layout(`
    <h1>Сводка</h1>
    ${warns.join("")}
    <div class="stats">
      <div class="stat"><b>${found}</b><span>Найдено</span></div>
      <div class="stat"><b>${contacted}</b><span>Написали</span></div>
      <div class="stat"><b>${answered}</b><span>В диалоге</span></div>
      <div class="stat"><b>${c.agreed || 0}</b><span>Договорились</span></div>
    </div>

    <h2>Нужен ваш ответ ${d.attention.length ? `<span class="badge warn">${d.attention.length}</span>` : ""}</h2>
    ${d.attention.length ? d.attention.map((s) => `
      <div class="card link" data-go="#/s/${s.id}">
        <div class="row spread"><h3 class="grow">${esc(s.name)}</h3>${badge(s.status)}</div>
        <p class="small" style="color:var(--warn)">${esc(s.human_reason)}</p>
        ${s.summary ? `<p class="small muted">${esc(s.summary)}</p>` : ""}
      </div>`).join("") : `<div class="card muted small">Сейчас ничего не ждёт вашего решения.</div>`}

    ${d.drafts.length ? `<h2>Ждут отправки <span class="badge accent">${d.drafts.length}</span></h2>
      <div class="card">${d.drafts.slice(0, 10).map((m) => `
        <div class="list-item link" data-go="#/s/${m.supplier_id}"><div class="dot"></div>
          <div class="grow"><b>${esc(m.supplier)}</b><div class="small muted">${m.kind === "first" ? "Первое сообщение" : "Ответ"} · ${m.channel === "email" ? "почта" : "отправить вручную"}</div></div></div>`).join("")}
      </div>` : ""}

    <h2>Поиски</h2>
    ${d.campaigns.length ? d.campaigns.slice(0, 5).map(campaignCard).join("") : `<div class="card empty">Пока нет ни одного поиска.<p><a class="btn" href="#/new">Начать первый</a></p></div>`}

    <h2>Что происходит</h2>
    <div class="card">${d.events.length ? d.events.map((e) => `
      <div class="list-item ${e.supplier_id ? "link" : ""}" ${e.supplier_id ? `data-go="#/s/${e.supplier_id}"` : ""}>
        <div class="dot" style="background:${e.kind === "error" ? "var(--bad)" : e.kind === "agreed" ? "var(--ok)" : e.kind === "needs_human" ? "var(--warn)" : "var(--accent)"}"></div>
        <div class="grow small">${esc(e.text)}<div class="muted">${timeAgo(e.at)}</div></div></div>`).join("") : `<p class="muted small">Событий пока нет.</p>`}
    </div>
    <p class="small muted">Сегодня новых контактов: ${d.sent_today} из ${d.daily_limit}. ИИ в этом месяце: ${d.ai_spent_month_rub} ₽${d.ai_budget_rub ? ` из ${d.ai_budget_rub} ₽` : ""}.</p>
  `, "home");
  bindGo();
}

function campaignCard(c) {
  const st = { searching: ["Ищем…", "accent"], active: ["Работает", "ok"], paused: ["Пауза", "warn"], done: ["Завершён", ""] }[c.status] || [c.status, ""];
  return `<div class="card link" data-go="#/c/${c.id}">
    <div class="row spread"><span class="badge">${modeName(c.mode)}</span><span class="badge ${st[1]}">${st[0]}</span></div>
    <h3 style="margin-top:8px">${esc(c.product)}</h3>
    <div class="small muted">${esc(c.region)} · ${esc(META.autonomy[c.autonomy].name)}${c.attention ? ` · <span style="color:var(--warn)">ждут ответа: ${c.attention}</span>` : ""}</div>
    ${funnel(c.counts)}
  </div>`;
}

function bindGo() {
  document.querySelectorAll("[data-go]").forEach((el) => el.addEventListener("click", (e) => {
    if (e.target.closest("a,button")) return;
    go(el.dataset.go);
  }));
}

// ------------------------------------------------------------ список поисков
async function viewCampaigns() {
  const d = await api("/api/dashboard");
  layout(`<h1>Поиски</h1>
    ${d.campaigns.length ? d.campaigns.map(campaignCard).join("") : `<div class="card empty">Пока пусто.</div>`}
    <a class="btn fab" href="#/new">＋ Новый поиск</a>`, "campaigns");
  bindGo();
}

// ------------------------------------------------------------ новый поиск
function viewNew() {
  const defMode = ME.role === "supplier" ? "sell" : "buy";
  const levels = Object.entries(META.autonomy).map(([k, v]) => `
    <div class="option ${k === "1" ? "on" : ""}" data-value="${k}"><b>${k}. ${esc(v.name)}</b><span>${esc(v.short)}</span></div>`).join("");
  layout(`<h1>Новый поиск</h1>
    <form id="f">
      <div class="choice two" id="mode">
        <input type="hidden" name="mode" value="${defMode}">
        <div class="option ${defMode === "buy" ? "on" : ""}" data-value="buy"><b>Ищу поставщиков</b><span>Я закупаю</span></div>
        <div class="option ${defMode === "sell" ? "on" : ""}" data-value="sell"><b>Ищу покупателей</b><span>Я поставщик</span></div>
      </div>
      <label id="l-product">Что закупаете</label>
      <input name="product" required placeholder="Например: крафт-пакеты с логотипом">
      <label>Регион</label>
      <input name="region" required placeholder="Казань и область">
      <label id="l-audience">Какие поставщики нужны (необязательно)</label>
      <input name="audience" placeholder="">
      <label id="l-details">Требования к товару</label>
      <textarea name="details" placeholder=""></textarea>
      <label id="l-qty">Объём</label>
      <input name="quantity" placeholder="1000 шт. в месяц">
      <div class="row">
        <div class="grow"><label id="l-target">Целевая цена</label><input name="target_price" type="number" step="any" inputmode="decimal"></div>
        <div class="grow"><label id="l-limit">Максимум</label><input name="limit_price" type="number" step="any" inputmode="decimal"></div>
      </div>
      <label>Единица цены</label><input name="price_unit" value="₽ за шт.">
      <label>Насколько ИИ может действовать сам</label>
      <div class="choice" id="aut"><input type="hidden" name="autonomy" value="1">${levels}</div>
      <div class="alert info small" id="legal" style="margin-top:14px"></div>
      <button class="full" type="submit">Начать поиск</button>
    </form>`, "new");

  const setMode = (m) => {
    const sell = m === "sell";
    document.getElementById("l-product").textContent = sell ? "Что вы продаёте" : "Что закупаете";
    document.querySelector("[name=product]").placeholder = sell ? "Например: свежая выпечка оптом" : "Например: крафт-пакеты с логотипом";
    document.getElementById("l-audience").textContent = sell ? "Кому продаёте (кого искать)" : "Какие поставщики нужны (необязательно)";
    document.querySelector("[name=audience]").placeholder = sell ? "Кофейни, кафе, небольшие магазины" : "Производители, не перекупщики";
    document.getElementById("l-details").textContent = sell ? "О товаре и условиях (что ИИ может рассказать)" : "Требования к товару";
    document.querySelector("[name=details]").placeholder = sell ? "Свежая выпечка каждое утро, доставка своим транспортом, от 3000 ₽ заказ…" : "Плотность 80 г/м², печать в 1 цвет, нужны образцы…";
    document.getElementById("l-qty").textContent = sell ? "Объёмы, которые можете поставлять" : "Объём";
    document.getElementById("l-target").textContent = sell ? "Ваша цена" : "Целевая цена";
    document.getElementById("l-limit").textContent = sell ? "Минимум (ниже нельзя)" : "Максимум (выше нельзя)";
    document.getElementById("legal").innerHTML = sell
      ? `Чтобы всё было законно, ИИ пишет только компаниям, каждое сообщение — персональное, не больше ${META.sell_daily_limit} новых в день, без напоминаний. После «нет» больше не пишет.`
      : "ИИ пишет как покупатель — это запрос цены, а не реклама. Представляется помощником вашей компании. После «нет» больше не пишет.";
  };
  choice(document.getElementById("mode"), "mode", setMode);
  choice(document.getElementById("aut"), "autonomy");
  setMode(defMode);

  bindForm(document.getElementById("f"), async (d) => {
    d.autonomy = Number(d.autonomy);
    d.target_price = d.target_price ? Number(d.target_price) : null;
    d.limit_price = d.limit_price ? Number(d.limit_price) : null;
    const c = await api("/api/campaigns", { method: "POST", body: d });
    toast("Поиск запущен");
    go(`#/c/${c.id}`);
  });
}

// ------------------------------------------------------------ поиск (кампания)
let filter = "all";
async function viewCampaign(id) {
  const c = await api(`/api/campaigns/${id}`);
  const tabs = [["all", "Все"], ["attention", "Ждут вас"], ["agreed", "Договорились"], ["talk", "В диалоге"], ["contacted", "Написали"], ["found", "Найдены"], ["other", "Прочие"]];
  const pick = (s) => filter === "all" ? !["rejected"].includes(s.status)
    : filter === "attention" ? s.needs_human
    : filter === "talk" ? ["replied", "negotiating"].includes(s.status)
    : filter === "other" ? ["declined", "rejected", "no_contact"].includes(s.status)
    : s.status === filter;
  const list = c.suppliers.filter(pick);
  const levels = Object.entries(META.autonomy).map(([k, v]) => `<option value="${k}" ${Number(k) === c.autonomy ? "selected" : ""}>${k}. ${esc(v.name)}</option>`).join("");
  const priceWord = c.mode === "sell" ? ["Ваша цена", "минимум"] : ["Цель", "максимум"];

  layout(`<a class="back" href="#/campaigns">‹ Поиски</a>
    <div class="row spread"><span class="badge">${modeName(c.mode)}</span>
      ${c.status === "searching" ? `<span class="badge accent">Ищем…</span>` : c.status === "paused" ? `<span class="badge warn">Пауза</span>` : c.status === "done" ? `<span class="badge">Завершён</span>` : `<span class="badge ok">Работает</span>`}</div>
    <h1 style="margin-top:8px">${esc(c.product)}</h1>
    <p class="muted small">${esc(c.region)}${c.audience ? " · " + esc(c.audience) : ""}${c.quantity ? " · " + esc(c.quantity) : ""}${c.target_price ? ` · ${priceWord[0]}: ${c.target_price} ${esc(c.price_unit)}` : ""}${c.limit_price ? `, ${priceWord[1]}: ${c.limit_price}` : ""}</p>
    ${funnel(c.counts)}
    ${c.search_note ? `<div class="alert small" style="margin-top:10px">${esc(c.search_note)}</div>` : ""}
    <div class="card" style="margin-top:12px">
      <label style="margin-top:0">Самостоятельность ИИ</label>
      <select id="aut">${levels}</select>
      <div class="row wrap-row" style="margin-top:10px">
        ${c.status === "paused" ? `<button class="secondary" data-act="active">▶ Продолжить</button>` : c.status !== "done" ? `<button class="secondary" data-act="paused">❚❚ Пауза</button>` : ""}
        <button class="secondary" data-act="searching">Искать ещё</button>
        <button class="ghost" id="add">＋ Добавить вручную</button>
      </div>
    </div>
    <form id="addf" class="card hidden">
      <h3>Добавить ${who(c.mode)} вручную</h3>
      <label>Название</label><input name="name" required>
      <label>Почта</label><input name="email" type="email">
      <label>Телефон / WhatsApp</label><input name="phone" type="tel">
      <label>Telegram</label><input name="telegram" placeholder="@username">
      <label>Заметка</label><input name="note">
      <p></p><button class="full" type="submit">Добавить</button>
    </form>
    <div class="chips">${tabs.map(([k, t]) => `<button class="chip ${filter === k ? "on" : ""}" data-f="${k}">${t}</button>`).join("")}</div>
    ${list.length ? list.map(supplierCard).join("") : `<div class="card empty">${c.status === "searching" ? "ИИ ищет компании, обновите страницу через минуту." : "Здесь пусто."}</div>`}
    <p style="margin-top:20px"><button class="danger full" id="del">Удалить поиск и все данные</button></p>
  `, "campaigns");
  bindGo();
  document.querySelectorAll("[data-f]").forEach((b) => b.addEventListener("click", () => { filter = b.dataset.f; viewCampaign(id); }));
  document.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/campaigns/${id}`, { method: "PATCH", body: { status: b.dataset.act } });
    toast(b.dataset.act === "searching" ? "Ищем ещё" : "Готово");
    viewCampaign(id);
  }));
  document.getElementById("aut").addEventListener("change", async (e) => {
    await api(`/api/campaigns/${id}`, { method: "PATCH", body: { autonomy: Number(e.target.value) } });
    toast("Уровень изменён");
  });
  document.getElementById("add").addEventListener("click", () => document.getElementById("addf").classList.toggle("hidden"));
  bindForm(document.getElementById("addf"), async (d) => {
    await api(`/api/campaigns/${id}/suppliers`, { method: "POST", body: d });
    toast("Добавлено");
    viewCampaign(id);
  });
  document.getElementById("del").addEventListener("click", async () => {
    if (!confirm("Удалить поиск, найденные компании и переписку?")) return;
    await api(`/api/campaigns/${id}`, { method: "DELETE" });
    go("#/campaigns");
  });
}

function offerLine(o) {
  const parts = [];
  if (o.price_text || o.price != null) parts.push(esc(o.price_text || `${o.price} ${o.unit || ""}`));
  if (o.moq) parts.push("партия: " + esc(o.moq));
  if (o.lead_time) parts.push("срок: " + esc(o.lead_time));
  return parts.join(" · ");
}

function supplierCard(s) {
  const offer = offerLine(s.offer || {});
  return `<div class="card link" data-go="#/s/${s.id}">
    <div class="row spread"><h3 class="grow">${esc(s.name)}</h3>${badge(s.status)}</div>
    ${s.needs_human ? `<p class="small" style="color:var(--warn)">⚑ ${esc(s.human_reason)}</p>` : ""}
    ${offer ? `<p class="small"><b>${offer}</b></p>` : ""}
    ${s.summary ? `<p class="small muted">${esc(s.summary)}</p>` : `<p class="small muted">${esc(s.address)}</p>`}
    <div class="small muted">${s.has_email ? "✉ почта" : ""} ${s.has_phone ? "☎ телефон" : ""} · подходит на ${s.relevance}%${s.pending_drafts ? ` · <span style="color:var(--warn)">черновик ждёт</span>` : ""}</div>
  </div>`;
}

// ------------------------------------------------------------ собеседник
async function viewSupplier(id) {
  const s = await api(`/api/suppliers/${id}`);
  const o = s.offer || {};
  const offerRows = [["Цена", o.price_text || (o.price != null ? `${o.price} ${o.unit || ""}` : "")], ["Партия / объём", o.moq],
    ["Сроки", o.lead_time], ["Доставка", o.delivery], ["Оплата", o.payment_terms], ["Заметки", o.notes]].filter(([, v]) => v);

  const msgs = s.messages.map((m) => {
    if (m.direction === "out" && (m.status === "draft" || m.status === "failed")) {
      const links = m.links || {};
      const manual = m.channel === "manual";
      return `<div class="bubble draft">
        <div class="small" style="color:var(--warn);margin-bottom:6px">${m.status === "failed" ? "Не отправилось: " + esc(m.error) : manual ? "Черновик — отправьте сами в мессенджере или почте" : "Черновик — проверьте и отправьте"}</div>
        ${m.subject ? `<div class="small muted">Тема: ${esc(m.subject)}</div>` : ""}
        <textarea data-body="${m.id}" style="min-height:160px">${esc(m.body)}</textarea>
        <div class="row wrap-row" style="margin-top:8px">
          ${manual ? `
            ${links.whatsapp ? `<a class="btn secondary" target="_blank" href="${esc(links.whatsapp)}" data-copy="${m.id}">WhatsApp</a>` : ""}
            ${links.telegram ? `<a class="btn secondary" target="_blank" href="${esc(links.telegram)}" data-copy="${m.id}">Telegram</a>` : ""}
            ${links.email ? `<a class="btn secondary" href="${esc(links.email)}">Почта</a>` : ""}
            ${links.call ? `<a class="btn ghost" href="${esc(links.call)}">Позвонить</a>` : ""}
            <button class="ok" data-approve="${m.id}">✓ Я отправил</button>`
          : `<button data-approve="${m.id}">Отправить</button>`}
          <button class="ghost" data-cancel="${m.id}">Не отправлять</button>
        </div>
      </div>`;
    }
    const cls = m.direction === "in" ? "in" : "out";
    return `<div class="bubble ${cls} ${m.status}">${esc(m.body)}<div class="meta">${m.direction === "in" ? who(s.campaign.mode) : "Мы"} · ${m.channel === "email" ? "почта" : "вручную"} · ${timeAgo(m.at)}${m.status === "cancelled" ? " · не отправлено" : ""}</div></div>`;
  }).join("");

  layout(`<a class="back" href="#/c/${s.campaign.id}">‹ ${esc(s.campaign.product)}</a>
    <div class="row spread"><h1 class="grow" style="margin-bottom:4px">${esc(s.name)}</h1>${badge(s.status)}</div>
    <p class="small muted">${esc(s.categories)}${s.address ? " · " + esc(s.address) : ""}</p>
    ${s.needs_human ? `<div class="alert"><b>Нужно ваше решение:</b> ${esc(s.human_reason)}
      <div class="row wrap-row" style="margin-top:10px">
        <button class="ok" data-resolve="agreed">Договорились</button>
        <button class="secondary" data-resolve="negotiating">ИИ, продолжай</button>
        <button class="danger" data-resolve="declined">Не подходит</button>
      </div></div>` : ""}
    ${s.summary ? `<div class="card"><b>Итог:</b> ${esc(s.summary)}</div>` : ""}
    ${offerRows.length ? `<div class="card"><h3>Условия</h3><dl class="kv">${offerRows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div>` : ""}
    <div class="card small">
      <dl class="kv">
        ${s.email ? `<dt>Почта</dt><dd><a href="mailto:${esc(s.email)}">${esc(s.email)}</a></dd>` : ""}
        ${s.phone ? `<dt>Телефон</dt><dd><a href="tel:${esc(s.phone)}">${esc(s.phone)}</a></dd>` : ""}
        ${s.telegram ? `<dt>Telegram</dt><dd>${esc(s.telegram)}</dd>` : ""}
        ${s.website ? `<dt>Сайт</dt><dd><a target="_blank" rel="noopener" href="${esc(/^https?:/.test(s.website) ? s.website : "https://" + s.website)}">${esc(s.website)}</a></dd>` : ""}
        ${s.source_url ? `<dt>Источник</dt><dd><a target="_blank" rel="noopener" href="${esc(s.source_url)}">${esc(s.source)}</a></dd>` : ""}
        ${s.relevance_reason ? `<dt>Почему</dt><dd>${esc(s.relevance_reason)} (${s.relevance}%)</dd>` : ""}
      </dl>
    </div>
    <h2>Переписка</h2>
    <div class="thread">${msgs || `<p class="muted small">Сообщений пока нет. ИИ подготовит первое в ближайшую минуту.</p>`}</div>
    ${s.status !== "declined" ? `
    <form id="inc" class="card" style="margin-top:14px">
      <h3>Ответ пришёл в мессенджер?</h3>
      <p class="small muted">Вставьте его сюда — ИИ разберёт условия и подготовит ответ.</p>
      <textarea name="text" required placeholder="Текст ответа"></textarea>
      <p></p><button class="secondary full" type="submit">Разобрать ответ</button>
    </form>
    <form id="own" class="card">
      <h3>Написать самому</h3>
      <textarea name="text" required></textarea>
      <p></p><button class="secondary full" type="submit">${s.email && ME.mail_connected ? "Отправить письмо" : "Подготовить для отправки"}</button>
    </form>
    <button class="ghost" id="optout">Больше не писать этой компании</button>` : `<div class="alert small" style="margin-top:12px">Компания отказалась или попросила не писать — сообщения ей больше не отправляются.</div>`}
    <button class="ghost" id="del" style="color:var(--bad)">Удалить данные о компании</button>
  `, "campaigns");

  const refresh = () => viewSupplier(id);
  document.querySelectorAll("[data-copy]").forEach((a) => a.addEventListener("click", () => {
    const t = document.querySelector(`[data-body="${a.dataset.copy}"]`).value;
    navigator.clipboard?.writeText(t).then(() => toast("Текст скопирован"), () => {});
  }));
  document.querySelectorAll("[data-approve]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    try {
      const body = document.querySelector(`[data-body="${b.dataset.approve}"]`).value;
      await api(`/api/messages/${b.dataset.approve}/approve`, { method: "POST", body: { body } });
      toast("Отправлено"); refresh();
    } catch (e) { toast(e.message); b.disabled = false; }
  }));
  document.querySelectorAll("[data-cancel]").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/messages/${b.dataset.cancel}/cancel`, { method: "POST" }); refresh();
  }));
  document.querySelectorAll("[data-resolve]").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/suppliers/${id}/resolve`, { method: "POST", body: { status: b.dataset.resolve } }); toast("Сохранено"); refresh();
  }));
  const inc = document.getElementById("inc");
  if (inc) bindForm(inc, async (d) => { toast("ИИ читает ответ…"); await api(`/api/suppliers/${id}/incoming`, { method: "POST", body: d }); refresh(); });
  const own = document.getElementById("own");
  if (own) bindForm(own, async (d) => { await api(`/api/suppliers/${id}/send`, { method: "POST", body: d }); toast("Готово"); refresh(); });
  const opt = document.getElementById("optout");
  if (opt) opt.addEventListener("click", async () => {
    if (!confirm("Больше никогда не писать этой компании?")) return;
    await api(`/api/suppliers/${id}/optout`, { method: "POST" }); refresh();
  });
  document.getElementById("del").addEventListener("click", async () => {
    if (!confirm("Удалить компанию и переписку с ней?")) return;
    await api(`/api/suppliers/${id}`, { method: "DELETE" }); go(`#/c/${s.campaign.id}`);
  });
}

// ------------------------------------------------------------ настройки
const MAIL_PRESETS = {
  yandex: { smtp_host: "smtp.yandex.ru", smtp_port: 465, imap_host: "imap.yandex.ru", imap_port: 993, hint: "Нужен пароль приложения: id.yandex.ru → Безопасность → Пароли приложений." },
  mailru: { smtp_host: "smtp.mail.ru", smtp_port: 465, imap_host: "imap.mail.ru", imap_port: 993, hint: "Нужен пароль для внешнего приложения: настройки Mail.ru → Безопасность." },
  gmail: { smtp_host: "smtp.gmail.com", smtp_port: 465, imap_host: "imap.gmail.com", imap_port: 993, hint: "Нужен пароль приложения Google (двухэтапная проверка включена)." },
};

function viewSettings() {
  const u = ME;
  layout(`<h1>Настройки</h1>
    <form id="prof" class="card">
      <h3>Компания</h3>
      <label>Название</label><input name="company_name" value="${esc(u.company_name)}">
      <label>Ответственный сотрудник</label><input name="contact_name" value="${esc(u.contact_name)}" placeholder="Имя (будет в подписи)">
      <label>Телефон для связи</label><input name="contact_phone" type="tel" value="${esc(u.contact_phone)}">
      <label>Кто вы</label>
      <select name="role">
        <option value="buyer" ${u.role === "buyer" ? "selected" : ""}>Ищу поставщиков</option>
        <option value="supplier" ${u.role === "supplier" ? "selected" : ""}>Я поставщик, ищу покупателей</option>
        <option value="both" ${u.role === "both" ? "selected" : ""}>И то и другое</option>
      </select>
      <label>Новых контактов в день (не больше)</label><input name="daily_limit" type="number" min="1" max="100" value="${u.daily_limit}">
      <p></p><button class="full" type="submit">Сохранить</button>
    </form>

    <form id="mail" class="card">
      <div class="row spread"><h3>Почта для переписки</h3>${u.mail_connected ? `<span class="badge ok">подключена</span>` : `<span class="badge">не подключена</span>`}</div>
      <p class="small muted">С неё ИИ пишет и получает ответы. Лучше завести отдельный ящик на домене компании.</p>
      <div class="chips">${Object.keys(MAIL_PRESETS).map((k) => `<button type="button" class="chip" data-preset="${k}">${{ yandex: "Яндекс", mailru: "Mail.ru", gmail: "Gmail" }[k]}</button>`).join("")}</div>
      <p class="small" id="hint" style="color:var(--accent)"></p>
      <label>Адрес почты</label><input name="mail_login" type="email" value="${esc(u.mail_login)}">
      <label>Пароль приложения</label><input name="mail_password" type="password" placeholder="${u.mail_connected ? "сохранён — введите, чтобы заменить" : ""}">
      <div class="row"><div class="grow"><label>SMTP</label><input name="smtp_host" value="${esc(u.smtp_host)}"></div><div style="width:90px"><label>Порт</label><input name="smtp_port" type="number" value="${u.smtp_port}"></div></div>
      <div class="row"><div class="grow"><label>IMAP</label><input name="imap_host" value="${esc(u.imap_host)}"></div><div style="width:90px"><label>Порт</label><input name="imap_port" type="number" value="${u.imap_port}"></div></div>
      <p></p>
      <div class="row"><button class="grow" type="submit">Сохранить</button><button type="button" class="secondary" id="check">Проверить</button></div>
    </form>

    <div class="card">
      <div class="row spread"><h3>Уведомления в Telegram</h3>${u.telegram_connected ? `<span class="badge ok">подключены</span>` : ""}</div>
      <p class="small muted">Бот пришлёт, когда кого-то нашли, кто-то ответил или нужен ваш ответ.</p>
      ${META.telegram_configured ? `<button class="secondary full" id="tg">${u.telegram_connected ? "Подключить заново" : "Подключить Telegram"}</button>` : `<p class="small muted">Бот не настроен администратором.</p>`}
    </div>

    <div class="card">
      <h3>Приложение на телефон</h3>
      <p class="small muted">iPhone: в Safari нажмите «Поделиться» → «На экран „Домой“». Android: меню Chrome → «Добавить на главный экран».</p>
    </div>

    <div class="card">
      <p class="small muted">${esc(u.email)} · <a href="/privacy" target="_blank">Правила и данные</a></p>
      <div class="row wrap-row"><button class="secondary" id="logout">Выйти</button><button class="danger" id="delme">Удалить аккаунт</button></div>
    </div>`, "settings");

  bindForm(document.getElementById("prof"), async (d) => {
    d.daily_limit = Number(d.daily_limit);
    ME = await api("/api/me", { method: "PUT", body: d }); toast("Сохранено");
  });
  const mail = document.getElementById("mail");
  document.querySelectorAll("[data-preset]").forEach((b) => b.addEventListener("click", () => {
    const p = MAIL_PRESETS[b.dataset.preset];
    for (const k of ["smtp_host", "smtp_port", "imap_host", "imap_port"]) mail.elements[k].value = p[k];
    document.getElementById("hint").textContent = p.hint;
  }));
  bindForm(mail, async (d) => {
    d.smtp_port = Number(d.smtp_port); d.imap_port = Number(d.imap_port);
    if (!d.mail_password) delete d.mail_password;
    ME = await api("/api/me", { method: "PUT", body: d }); toast("Сохранено"); viewSettings();
  });
  document.getElementById("check").addEventListener("click", async (e) => {
    e.target.disabled = true;
    try { await api("/api/me/check-mail", { method: "POST" }); toast("Почта работает ✓"); }
    catch (err) { toast(err.message); }
    e.target.disabled = false;
  });
  const tg = document.getElementById("tg");
  if (tg) tg.addEventListener("click", async () => {
    const r = await api("/api/me/telegram-link", { method: "POST" });
    location.href = r.url;
  });
  document.getElementById("logout").addEventListener("click", async () => { await api("/api/logout", { method: "POST" }); ME = null; go("#/login"); });
  document.getElementById("delme").addEventListener("click", async () => {
    if (!confirm("Удалить аккаунт и все данные без возможности восстановления?")) return;
    await api("/api/me", { method: "DELETE" }); ME = null; go("#/register");
  });
}

// ------------------------------------------------------------ маршруты
async function route() {
  const h = location.hash || "#/";
  try {
    if (!META) META = await api("/api/meta");
    if (h === "#/login") return viewAuth("login");
    if (h === "#/register") return viewAuth("register");
    if (!ME) {
      try { ME = await api("/api/me"); } catch (_) { return; }
    }
    let m;
    if (h === "#/" || h === "") return await viewHome();
    if (h === "#/campaigns") return await viewCampaigns();
    if (h === "#/new") return viewNew();
    if (h === "#/settings") return viewSettings();
    if ((m = h.match(/^#\/c\/(\d+)$/))) return await viewCampaign(m[1]);
    if ((m = h.match(/^#\/s\/(\d+)$/))) return await viewSupplier(m[1]);
    go("#/");
  } catch (err) {
    if (err.message !== "Нужно войти") toast(err.message);
  }
}

window.addEventListener("hashchange", () => { window.scrollTo(0, 0); route(); });
route();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
