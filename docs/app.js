"use strict";

// ------------------------------------------------------------ утилиты
const $app = document.getElementById("app");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let META = null;
let refresh;
let ME = null;

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {"X-Snab":"1", ...opts.headers}, credentials: "same-origin" };
  if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  let res;
  try { res = await fetch(path, init); }
  catch (_) { throw Error("Нет связи с ноутбуком. Проверьте интернет и попросите новую ссылку, если ноутбук перезапустили."); }
  let data = null;
  try { data = await res.json(); } catch (_) { /* пусто */ }
  if (res.status === 428) { needLink(data?.error); throw new Error("Нужно приглашение"); }
  if (res.status === 401) { ME = null; go("#/login"); throw new Error("Нужно войти"); }
  if (!res.ok) throw new Error((data && (data.error || data.detail?.[0]?.msg)) || "Ошибка " + res.status);
  return data;
}

function toast(text) {
  const el = document.createElement("div");
  el.className = "toast"; el.setAttribute("role","status");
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
const CHANNEL = { email: "почта", max: "MAX", manual: "вручную" };
const chName = (c) => CHANNEL[c] || c;
const modeName = (m) => (m === "sell" ? "Ищу покупателей" : "Ищу поставщиков");
const who = (m, many) => (m === "sell" ? (many ? "покупатели" : "покупатель") : (many ? "поставщики" : "поставщик"));

function funnel(counts) {
  const total = FUNNEL.reduce((a, [k]) => a + (counts[k] || 0), 0);
  if (!total) return "";
  return `<div class="funnel">${FUNNEL.map(([k, col]) => counts[k] ? `<i style="width:${(counts[k] / total) * 100}%;background:${col}"></i>` : "").join("")}</div>
    <div class="legend">${FUNNEL.filter(([k]) => counts[k]).map(([k, col]) => `<span><i style="background:${col}"></i>${STATUS[k].t}: ${counts[k]}</span>`).join("")}</div>`;
}

const paths = {
  home:"M3 3h7v8H3z M14 3h7v5h-7z M3 15h7v6H3z M14 12h7v9h-7z",
  search:"M20.5 20.5 16 16M18 10.5A7.5 7.5 0 1 1 3 10.5a7.5 7.5 0 1 1 15 0",
  plus:"M12 4v16M4 12h16", phone:"M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2M11 18h2",
  send:"m3 10 18-7-7 18-3-8-8-3zm8 3L21 3",
  chat:"M4 16a9 9 0 1 1 5 4l-6 1z M8 10h8m-8 4h5",
  check:"M5 12l5 5L20 6", done:"M21 12a9 9 0 1 1-9-9q2 0 3 .6 M8 11l4 4 9-10",
  settings:"M3 6h4m4 0h10M3 18h10m4 0h4M7 4h4v4H7zm6 12h4v4h-4zM3 12h18",
  next:"m9 6 6 6-6 6", key:"M14 14a6 6 0 1 0-4-4L3 17v4h4v-3h3z M16 8h.1",
  copy:"M8 8h12v13H8zM15 5V3H4v13h1", bolt:"M14 2 4 14h7l-1 8 10-12h-7z",
};
function ico(name) {
  return `<svg class="symbol" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
}
const brand = '<span class="brand"><i></i>Снабженец</span>';
function layout(html, tab) {
  const tabs = [["home","#/","home","Сводка"],["campaigns","#/campaigns","search","Поиски"],["new","#/new","plus","Новый поиск"],["settings","#/settings","settings","Настройки"]];
  const user = esc(ME.company_name || ME.email);
  $app.innerHTML = `<div class="shell">
    <nav class="tabbar" aria-label="Основное меню">${brand}
      ${tabs.map(([id,url,icon,t])=>`<a href="${url}" class="${id === tab ? "on" : ""} ${id}">${ico(icon)}<span>${t}</span></a>`).join("")}
      <div class="navfoot">${META.local ? '<a href="#/host">'+ico('phone')+'Доступ с телефона</a>' : ""}
      <a href="#/settings"><span class="avatar">${esc((ME.company_name || ME.email).trim()[0]?.toUpperCase())}</span><b>${user}</b></a></div>
    </nav>
    <main class="wrap ${tab}"><div class="mobilehead">${brand}<a href="#/settings" class="avatar">${esc((ME.company_name || ME.email).trim()[0]?.toUpperCase())}</a></div>${html}</main></div>`;
}
function intro(title, text, html) {
  $app.innerHTML = `<main class="welcome"><header>${brand}<span>Поиск и переговоры</span></header>
  <div class="pair"><div class="blue"><div class="art"></div><h1>${title}</h1><p>${text}</p></div>
  <div class="entry">${html}</div></div></main>`;
}
function needLink(message) {
  intro("Личное приглашение", "Ссылка соединяет ваш телефон с ноутбуком через интернет.",
    `<h2>Подключение</h2><p>${esc(message)}</p><p class="muted small">На ноутбуке откройте «Доступ с телефона» и создайте ссылку. На iPhone откройте её сразу в Safari.</p>
    <form id="pairform"><label>Новая ссылка</label><input required name="link" type="url" autocomplete="off" placeholder="https://…trycloudflare.com/…"><button class="full">Подключиться</button></form>`);
  bindForm(document.getElementById("pairform"), d=>{
    if (!/^https:\/\/(?:[a-z0-9-]+\.)+[a-z]{2,63}\/#\/invite\/[A-Za-z0-9_-]{43}$/.test(d.link.trim())) throw Error("Проверьте ссылку приглашения");
    location.href=d.link.trim();
  });
}
async function viewHost() {
  const status = await api("/api/host");
  if (location.hash!=="#/host") return;
  intro("Доступ с телефона","Оставьте ноутбук включённым и подключённым к интернету. Телефон может быть в другой сети.",
  `<div class="row spread"><h2>Ваш ноутбук</h2><span class="badge ok">● Запущен</span></div>
   <p class="muted">Один личный аккаунт. ${status.registered ? "На телефоне войдите с той же почтой и паролем." : "Аккаунт можно создать сразу на телефоне."}</p>
   <h3>Подключить устройство</h3>
   <p class="small muted">${status.domain?"Постоянный адрес · "+esc(status.domain):"Временный адрес через Cloudflare для ознакомления. Для регулярной работы настройте постоянный адрес ниже."} Поделитесь приглашением только с доверенным человеком.</p>
   <button class="full" id="invite">${ico("phone")}${status.active ? "Создать новую ссылку" : "Создать ссылку"}</button>
   <div id="result" aria-live="polite"></div>
   <button id="stop" class="full ghost ${status.active ? "" : "hidden"}">Отключить удалённый доступ</button>
   <div class="divider"></div>
   <a class="btn full secondary" href="${status.registered ? "#/" : "#/register"}">Открыть на ноутбуке ${ico("next")}</a>
   <details class="advanced"><summary>Постоянный адрес и реквизиты</summary>
   <form id="domainform"><label>Свой домен HTTPS · необязательно</label>
   <input type="text" name="domain" value="${esc(status.domain)}" placeholder="app.company.ru" autocapitalize="off">
   <p class="small muted">Для постоянной ссылки сначала направьте свой HTTPS-прокси на http://127.0.0.1:18238. Сохраните заголовок Host и задайте X-Forwarded-Proto равным https. Внешний доступ к порту 18237 запрещён. Укажите только свой настроенный домен. При запуске он подключится снова.</p>
   <label>Оператор персональных данных</label>
   <textarea name="operator" maxlength="750" placeholder="Название, ИНН, адрес и почта для обращений">${esc(status.operator)}</textarea>
   <p class="small muted">Реквизиты появятся в <a href="privacy.html" target="_blank" rel="noopener">политике данных</a>. До работы с реальными данными проверьте текст с юристом, локализацию в РФ, уведомления Роскомнадзора и условия передачи за рубеж.</p>
   <button class="full secondary" type="submit">Сохранить настройки</button></form></details>
   <button class="full ghost" id="quit">Завершить работу приложения</button>`);
  const result = document.getElementById("result"), invite=document.getElementById("invite"), stop=document.getElementById("stop");
  bindForm(document.getElementById("domainform"),async d=>{
    await api("/api/host/settings",{method:"PUT",body:d});toast("Сохранено");await viewHost();
  });
  invite.onclick=async()=>{
    invite.disabled=true;
    result.textContent="Подключаемся к Cloudflare…";
    try {
      const r=await api("/api/host/invite",{method:"POST"});
      invite.innerHTML=ico("phone")+"Создать новую ссылку";
      stop.classList.remove("hidden");
      result.innerHTML=`<label for="url">Одно устройство · 15 минут на вход</label><input readonly id="url" value="${esc(r.link)}">
        <button class="full secondary" id="copy">${ico("copy")} Скопировать приглашение</button>
        <p class="muted small">iPhone — открыть в Safari. Android — вставить в приложение или открыть в Chrome. Новая ссылка заменит неиспользованную. ${status.domain?"Повторный вход на том же устройстве доступен по постоянному адресу.":"После перезапуска отправьте новую."}</p>`;
      document.getElementById("copy").onclick=async()=>{
        const box=document.getElementById("url");box.select();
        try {await navigator.clipboard.writeText(box.value);toast("Ссылка скопирована");}
        catch (_) {toast("Скопируйте выделенную ссылку");}
      };
    } catch(e){result.textContent=e.message;} finally{invite.disabled=false;}
  };
  stop.onclick=async()=>{await api("/api/host/stop",{method:"POST"});toast("Доступ закрыт");viewHost();};
  document.getElementById("quit").onclick=async()=>{
    if(!confirm("Завершить работу на ноутбуке и отключить телефон?"))return;
    await api("/api/host/quit",{method:"POST"});
    $app.innerHTML='<main class="wrap"><h1>Работа завершена</h1>Можно закрыть вкладку. Для нового запуска откройте Снабженец.exe.</main>';
  };
}
async function viewKeys() {
  const state=await api("/api/keys");
  if (location.hash!=="#/keys") return;
  META.llm_configured=state.proxy; META.dadata_configured=state.dadata;
  const field=(k,title,help)=>`<div class="keyblock"><div class="row spread"><h3>${title}</h3><span class="badge ${state[k]?"ok":""}">${state[k]?"Сохранён":k==="proxy"?"Для ИИ":"По желанию"}</span></div>
  <p class="small muted">${help}</p><label for="${k}">API-ключ</label>
  <input id="${k}" type="text" class="secret" name="${k}" autocomplete="off" data-lpignore="true" data-1p-ignore autocapitalize="off" spellcheck="false" placeholder="${state[k]?"Оставьте пустым, чтобы сохранить":"Вставьте ключ"}">
  ${state[k]?`<label class="row"><input type="checkbox" name="clear_${k}">Удалить сохранённый ключ</label>`:""}</div>`;
  layout(`<a class="back" href="#/settings">‹ Настройки</a><h1>Подключения</h1>
   <section class="card basic-intro"><h3>Поиск без ИИ</h3>
    <p>Находите компании и открытые контакты без ключа ProxyAPI. Для поиска по OpenStreetMap достаточно интернета.</p>
    <a class="btn full" href="#/contacts">Искать без ИИ ${ico("next")}</a></section>
   <p class="muted">Ключи сохраняются в зашифрованном виде на ноутбуке. Владелец ноутбука контролирует данные. Не отправляйте ключи в чат.</p>
   <form id="keys" class="card">${field("proxy","ProxyAPI","GPT-5.4 nano подберёт компании, GPT-5.4 mini подготовит сообщения. Используйте отдельный ключ с лимитом у провайдера.")}
   <label>Месячный лимит ИИ, ₽</label><input name="budget" required type="number" min="1" max="2500" step="1" value="${state.budget}" inputmode="numeric">
   <p class="small muted">Расчёт ориентировочный. Списания проверяйте в ProxyAPI.</p><div class="divider"></div>
   ${field("dadata","DaData","Дополняет поиск по открытым картам данными реестра ФНС. Нужен обычный API-ключ.")}
   <button type="submit" class="full">Сохранить</button>
   <button id="testkeys" type="button" class="secondary full">Проверить ключи</button>
   <p class="small muted">Проверка отправит два коротких платных запроса ИИ и один запрос в DaData, если она подключена. Сообщения компаниям не отправляются.</p>
   <div id="checkresult" aria-live="polite"></div></form>
   <div class="card"><h3>MAX через GREEN-API</h3><p class="muted small">Нужен только для переписки. ID и токен вводятся в настройках MAX. Можно подключить позже.</p><a class="btn secondary full" href="#/max">Настроить MAX</a></div>
   ${state.proxy?`<a class="btn full" href="${ME.persona.is_set?"#/":"#/persona"}">${ME.persona.is_set?"К сводке":"Далее · Как представляться"} ${ico("next")}</a>`:""}`, "settings");
  const form=document.getElementById("keys"), check=document.getElementById("testkeys");
  const save=async()=>{
    const d=Object.fromEntries(new FormData(form));
    d.budget=Number(d.budget);d.clear_proxy=!!d.clear_proxy;d.clear_dadata=!!d.clear_dadata;
    const r=await api("/api/keys",{method:"PUT",body:d});META.llm_configured=r.proxy;return r;
  };
  bindForm(form, async()=>{await save();toast("Настройки сохранены");await viewKeys();});
  // "Check" saves what is in the fields first, so a browser autofill or an unsaved edit can't block it.
  check.onclick=async()=>{
    const el=document.getElementById("checkresult");
    if(!form.reportValidity())return;
    check.disabled=true;el.textContent="Сохраняем и проверяем подключение…";
    try{
      const typed=form.proxy.value.trim()||form.dadata.value.trim();
      const st=await save();
      if(!st.proxy){el.textContent="Сначала вставьте ключ ProxyAPI.";return;}
      const r=await api("/api/keys/test",{method:"POST"});
      el.textContent="Обе модели ответили."+(r.dadata?" DaData доступна.":"");
      if(typed){form.proxy.value="";form.dadata.value="";}
    }catch(e){el.textContent=e.message;}finally{check.disabled=false;}
  };
}

function bindForm(form, handler) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = form.querySelector("button[type=submit]");
    if (btn) btn.disabled = true;
    try { if(form.isConnected) await handler(Object.fromEntries(new FormData(form))); }
    catch (err) { toast(err.message); }
    finally { if (btn) btn.disabled = false; }
  });
}

function choice(container, name, onChange) {
  container.querySelectorAll(".option").forEach(el=>{
    el.tabIndex=0;el.setAttribute("role","button");el.setAttribute("aria-pressed",el.classList.contains("on"));
    el.onkeydown=e=>{if(e.key===" "||e.key==="Enter"){e.preventDefault();el.click();}};
  });
  container.querySelectorAll(".option").forEach((el) => el.addEventListener("click", () => {
    container.querySelectorAll(".option").forEach((x) => x.classList.remove("on"));
    el.classList.add("on");
    container.querySelectorAll(".option").forEach(x=>x.setAttribute("aria-pressed",x===el));
    const input = container.querySelector(`input[name=${name}]`);
    input.value = el.dataset.value;
    if (onChange) onChange(el.dataset.value);
  }));
}

// ------------------------------------------------------------ вход
function viewAuth(mode) {
  const reg = mode === "register";
  intro("От поиска до сделки", "Выберите товар и регион. Снабженец найдёт компании и подготовит сообщения. Вы решаете, что отправить.",
   `<h2>${reg ? "Создать аккаунт" : "С возвращением"}</h2>
    <p class="muted small">${META.desktop ? "Данные хранятся на ноутбуке организатора. Используйте отдельный пароль." : "Войдите, чтобы продолжить работу."}</p>
    <form id="f">
      <label>Почта</label><input name="email" type="email" autocomplete="email" required>
      <label>Пароль</label><input name="password" type="password" minlength="${META.desktop ? 10 : 6}" placeholder="${reg && META.desktop ? "Не меньше 10 символов" : ""}" autocomplete="${reg ? "new-password" : "current-password"}" required>
      ${reg ? `
      <label>Название компании</label><input name="company_name" placeholder="ООО «Ромашка»">
      <label>Кто вы</label>
      <div class="choice compact" id="role">
        <input type="hidden" name="role" value="buyer">
        <div class="option on" data-value="buyer"><b>Ищу поставщиков</b><span>Закупаю товар, нужны выгодные поставщики</span></div>
        <div class="option" data-value="supplier"><b>Я поставщик</b><span>Продаю товар, ищу покупателей</span></div>
        <div class="option" data-value="both"><b>И то и другое</b><span>Закупаю и продаю</span></div>
      </div>
      <label class="row consent"><input type="checkbox" required name="consent"><span>Принимаю <a href="privacy.html" target="_blank" rel="noopener">правила и политику данных</a></span></label>` : ""}
      <button class="full" type="submit">${reg ? "Создать аккаунт" : "Войти"} ${ico("next")}</button>
    </form>
    <p style="text-align:center;margin-top:16px">${reg ? `Уже есть аккаунт? <a href="#/login">Войти</a>` : `Нет аккаунта? <a href="#/register">Зарегистрироваться</a>`}</p>
  `);
  const form = document.getElementById("f");
  if (reg) choice(document.getElementById("role"), "role");
  bindForm(form, async (d) => {
    if (reg) d.consent = !!d.consent;
    ME = await api(reg ? "/api/register" : "/api/login", { method: "POST", body: d });
    go(reg ? (META.desktop ? "#/keys" : "#/persona") : "#/");
  });
}

// ------------------------------------------------------------ сводка
async function viewHome() {
  if (!document.querySelector("main.home")) layout(`<h1>Сводка</h1><p class="muted">Загрузка…</p>`, "home");
  const d = await api("/api/dashboard");
  if (!["","#/"].includes(location.hash)) return;
  const c = d.counts;
  const contacted = (c.contacted || 0) + (c.replied || 0) + (c.negotiating || 0) + (c.agreed || 0) + (c.declined || 0);
  const answered = (c.replied || 0) + (c.negotiating || 0) + (c.agreed || 0);
  const found = contacted + (c.found || 0) + (c.no_contact || 0);
  const warns = [];
  if (!META.llm_configured) warns.push(`<div class="alert info">Доступен поиск без ИИ. Для оценки компаний и переписки ${META.desktop?'<a href="#/keys">подключите ProxyAPI</a>':'подключите ИИ'}.</div>`);
  if (META.llm_configured && !META.desktop && !ME.max_auto && ME.preferred_channel === "max") warns.push(`<div class="alert">MAX не подключён — ИИ готовит сообщения, но отправлять их в MAX придётся вам. <a href="#/settings">Подключить, чтобы ИИ писал сам</a></div>`);
  if (META.llm_configured && !ME.mail_connected && ME.preferred_channel === "email") warns.push(`<div class="alert">Почта не подключена — ИИ готовит сообщения, но отправлять их придётся вручную. <a href="#/settings">Подключить</a></div>`);
  if (META.llm_configured && !ME.persona.is_set) warns.push(`<div class="alert info">Выберите, как ИИ будет представляться собеседникам. <a href="#/persona">Настроить</a></div>`);
  if ((META.max_configured || META.telegram_configured) && !ME.max_connected && !ME.telegram_connected) warns.push(`<div class="alert info">Подключите уведомления в MAX${META.telegram_configured ? " или Telegram" : ""}. <a href="#/settings">Подключить</a></div>`);

  const metrics = [[found,"Найдено","search"],[contacted,"Написали","send"],[answered,"В диалоге","chat"],[c.agreed||0,"Договорились","done"]];
  layout(`
    <div class="pagehead"><h1>Сводка</h1><a class="btn" href="#/new">${ico("plus")}Новый поиск</a></div>
    ${warns.join("")}
    <div class="stats">${metrics.map(([n,t,i])=>`<div class="stat"><i>${ico(i)}</i><div><span>${t}</span><b>${n}</b></div></div>`).join("")}</div>
    ${!d.campaigns.length ? `<section class="blue start"><div><h2>С чего начать?</h2><p>${META.llm_configured?"Укажите товар и регион. В режиме «Помощник» вы сами подтверждаете каждое сообщение.":"Введите название компании или вид бизнеса и город. Результаты появятся в таблице."}</p>
    <a class="btn" href="#/new">${META.llm_configured?"Начать поиск":"Искать без ИИ"} ${ico("next")}</a></div><div class="art"></div></section>`:""}
    <div class="columns"><div>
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
          <div class="grow"><b>${esc(m.supplier)}</b><div class="small muted">${m.kind === "first" ? "Первое сообщение" : "Ответ"} · ${m.channel === "email" ? "почта" : "отправить в " + chName(m.channel)}</div></div></div>`).join("")}
      </div>` : ""}

    ${d.campaigns.length ? '<h2>Поиски</h2>'+d.campaigns.slice(0, 5).map(campaignCard).join("") : ""}</div><div>

    <h2>События</h2>
    <div class="card">${d.events.length ? d.events.map((e) => `
      <div class="list-item ${e.supplier_id ? "link" : ""}" ${e.supplier_id ? `data-go="#/s/${e.supplier_id}"` : ""}>
        <div class="dot" style="background:${e.kind === "error" ? "var(--bad)" : e.kind === "agreed" ? "var(--ok)" : e.kind === "needs_human" ? "var(--warn)" : "var(--accent)"}"></div>
        <div class="grow small">${esc(e.text)}<div class="muted">${timeAgo(e.at)}</div></div></div>`).join("") : `<p class="muted small">Событий пока нет.</p>`}
    </div>
    <h2>Лимиты</h2><div class="card meters">
    ${[[d.sent_today,d.daily_limit,"Новые контакты сегодня",""],[d.ai_spent_month_rub,d.ai_budget_rub,"ИИ за месяц"," ₽"]].map(([n,max,t,unit])=>`<div class="row spread small"><span>${t}</span><b>${n}${max?" / "+max:""}${unit}</b></div><progress max="${max||1}" value="${max?n:0}"></progress>`).join("")}
    </div></div></div>
  `, "home");
  bindGo();
  if(META.desktop) {
    clearTimeout(refresh);
    refresh=setTimeout(()=>{
      if (!document.hidden && ["","#/"].includes(location.hash) && !document.querySelector(":focus")) {
        route();
      }
    },60000);
  }
}

function campaignCard(c) {
  const st = { searching: ["Ищем…", "accent"], active: ["Работает", "ok"], paused: ["Пауза", "warn"], done: ["Завершён", ""] }[c.status] || [c.status, ""];
  return `<div class="card link" data-go="#/c/${c.id}">
    <div class="row spread"><span class="badge">${modeName(c.mode)}</span><span class="badge ${st[1]}">${st[0]}</span></div>
    <h3 style="margin-top:8px">${esc(c.product)}</h3>
    <div class="small muted">${esc(c.region)} · ${c.contacts_only?"Без ИИ":esc(META.autonomy[c.autonomy].name)}${c.attention ? ` · <span style="color:var(--warn)">ждут ответа: ${c.attention}</span>` : ""}</div>
    ${c.contacts_only?`<p class="small">Компаний в таблице · ${Object.values(c.counts).reduce((a,b)=>a+b,0)}</p>`:funnel(c.counts)}
  </div>`;
}

function bindGo() {
  document.querySelectorAll("[data-go]").forEach(el=>{
    el.setAttribute("role","link");el.tabIndex=0;
    el.onkeydown=e=>{if(e.key==="Enter" && e.target===el)go(el.dataset.go);};
  });
  document.querySelectorAll("[data-go]").forEach((el) => el.addEventListener("click", (e) => {
    if (e.target.closest("a,button")) return;
    go(el.dataset.go);
  }));
}

// ------------------------------------------------------------ список поисков
async function viewCampaigns() {
  const d = await api("/api/dashboard");
  if (location.hash!=="#/campaigns") return;
  layout(`<h1>Поиски</h1>
    ${d.campaigns.length ? d.campaigns.map(campaignCard).join("") : `<div class="card empty">Пока пусто.</div>`}
    <a class="btn fab" href="#/new">＋ Новый поиск</a>`, "campaigns");
  bindGo();
}

// ------------------------------------------------------------ новый поиск
function viewContactsNew(previous = null) {
  const mode = previous?.mode || (ME.role === "supplier" ? "sell" : "buy");
  layout(`<div class="row spread"><h1>Новый поиск</h1><span class="badge accent">Без ИИ</span></div>
    <p class="muted">Соберём контакты в таблицу без отправки сообщений.</p>
    <form class="card newform" id="contacts-form">
      <div class="choice two" id="mode">
        <input type="hidden" name="mode" value="${mode}">
        <div class="option ${mode==="buy"?"on":""}" data-value="buy"><b>Ищу поставщиков</b></div>
        <div class="option ${mode==="sell"?"on":""}" data-value="sell"><b>Ищу покупателей</b></div>
      </div>
      <label id="query-label" for="query"></label>
      <input id="query" name="product" required minlength="2" maxlength="160">
      <p class="muted small" id="query-hint"></p>
      <label for="region">Город или регион</label>
      <input id="region" name="region" required minlength="2" maxlength="120" placeholder="Казань">
      <p class="muted small">Одно название, например «Казань».</p>
      <div class="divider"></div>
      <h3>Источники</h3>
      <p>OpenStreetMap${META.dadata_configured?" и DaData":""}</p>
      <p class="small muted">Проверим и сайты компаний. Доступны только опубликованные контакты.</p>
      <button class="full" type="submit">${ico("search")} Найти компании</button>
    </form>
    ${META.llm_configured?'<a class="btn secondary full" href="#/new">Новый поиск с ИИ</a>':META.desktop?'<a class="btn secondary full" href="#/keys">Настроить DaData или ИИ</a>':""}`, "new");
  const hint = m => {
    const sell = m === "sell";
    document.getElementById("query-label").textContent = sell ? "Кто покупает ваш товар" : "Что или кого найти";
    document.getElementById("query").placeholder = sell ? "Кофейни" : "Упаковка";
    document.getElementById("query-hint").textContent = sell
      ? "Например, для продажи выпечки введите «кофейни». Для рекламы нужно согласие."
      : "Короткий запрос или название компании. Например, «упаковка» или «типография».";
  };
  if (previous) {
    document.getElementById("region").value = previous.region;
    document.getElementById("query").value = (mode === "sell" ? previous.audience : previous.product).slice(0,160);
  }
  hint(mode);
  choice(document.getElementById("mode"),"mode",hint);
  bindForm(document.getElementById("contacts-form"), async d=>{
    const c=await api("/api/campaigns",{method:"POST",body:{...d,contacts_only:true,autonomy:0}});
    go(`#/c/${c.id}`);
  });
}

function viewNew() {
  if (!META.llm_configured) return viewContactsNew();
  const defMode = ME.role === "supplier" ? "sell" : "buy";
  const levels = Object.entries(META.autonomy).map(([k, v]) => `
    <div class="option ${k === "0" ? "on" : ""}" data-value="${k}"><b>${k}. ${esc(v.name)}</b><span>${esc(v.short)}</span></div>`).join("");
  layout(`<h1>Новый поиск</h1>
    ${META.desktop?'<a class="btn secondary full" href="#/contacts">Искать без ИИ</a>':""}
    <form id="f" class="card newform">
      <div class="choice two" id="mode">
        <input type="hidden" name="mode" value="${defMode}">
        <div class="option ${defMode === "buy" ? "on" : ""}" data-value="buy"><b>Ищу поставщиков</b><span>Я закупаю</span></div>
        <div class="option ${defMode === "sell" ? "on" : ""}" data-value="sell"><b>Ищу покупателей</b><span>Я поставщик</span></div>
      </div>
      <label id="l-product">Что закупаете</label>
      <input name="product" required placeholder="Например: крафт-пакеты с логотипом">
      <label>Регион</label>
      <input name="region" required placeholder="Казань и область">
      <details class="advanced"><summary>Уточнить условия и цену</summary>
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
      </details><h2>Действия ИИ</h2>
      <div class="choice" id="aut"><input type="hidden" name="autonomy" value="0">${levels}</div>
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
      ? `Для рекламы нужно предварительное согласие адресата. Только персональные обращения, не больше ${META.sell_daily_limit} новых в день, без напоминаний. После «нет» больше не пишет.`
      : "На уровне 0 вы подтверждаете каждое сообщение. На уровнях 1–3 возможна автоматическая отправка. После отказа компания попадает в стоп-лист.";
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
function contactsTable(c) {
  const priority = s => s.status === "declined" ? 3 : s.phone || s.email || s.whatsapp || s.telegram ? 0 : s.website ? 1 : 2;
  const rows = [...c.suppliers].sort((a,b)=>priority(a)-priority(b)).map(s => {
    const blocked = s.status === "declined";
    const source = ({osm:"OpenStreetMap",dadata:"DaData",manual:"Вручную"})[s.source] || s.source;
    const site = /^https?:\/\//i.test(s.website) ? s.website : "https://"+s.website;
    const website = s.website && /^https?:\/\/[^\s/@]+(\/|$)/i.test(site)
      ? `<a href="${esc(site)}" target="_blank" rel="noopener noreferrer">${esc(s.website)}</a>` : "";
    const contacts = [s.phone, s.email, s.telegram, s.whatsapp ? "WhatsApp "+s.whatsapp : ""].filter(Boolean).map(esc);
    return `<tr><td><a href="#/s/${s.id}"><b>${esc(s.name)}</b></a><small>${esc(s.address)}</small></td>
     <td>${blocked?'<span class="badge warn">Стоп-лист</span>':contacts.join("<br>")||'<span class="muted">Нет данных</span>'}</td>
     <td>${website}<small>${esc(source)}</small></td></tr>`;
  });
  const pending = c.status === "searching";
  return `<div class="row spread"><h2>Компании · ${rows.length}</h2><span class="badge accent">Без ИИ</span></div>
    ${pending?'<p class="alert info" role="status">Ищем компании и проверяем сайты. Таблица обновится автоматически.</p>':""}
    ${rows.length?`<table class="contacts"><thead><tr><th>Компания и адрес</th><th>Контакты</th><th>Сайт и источник</th></tr></thead><tbody>${rows.join("")}</tbody></table>`:
      pending?"":'<div class="card empty">Компаний пока нет. Попробуйте короткое название бизнеса и один город.</div>'}
    <p class="small muted">Данные © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">участники OpenStreetMap</a>. Проверьте соответствие компаний запросу. Сообщения не отправляются.</p>`;
}

let filter = "all", pollSearch;
async function viewCampaign(id) {
  const c = await api(`/api/campaigns/${id}`);
  if (location.hash!=="#/c/"+id) return;
  // While the search runs, refresh by itself so its progress and result show without reloading.
  if (c.status === "searching") setTimeout(() => { if (location.hash === "#/c/" + id && !document.querySelector("form:not(.hidden) :focus")) viewCampaign(id); }, 5000);
  const tabs = [["all", "Все"], ["attention", "Ждут вас"], ["agreed", "Договорились"], ["talk", "В диалоге"], ["contacted", "Написали"], ["found", "Найдены"], ["other", "Прочие"]];
  const pick = (s) => filter === "all" ? !["rejected"].includes(s.status)
    : filter === "attention" ? s.needs_human
    : filter === "talk" ? ["replied", "negotiating"].includes(s.status)
    : filter === "other" ? ["declined", "rejected", "no_contact"].includes(s.status)
    : s.status === filter;
  const list = c.suppliers.filter(pick);
  const levels = Object.entries(META.autonomy).map(([k, v]) => `<option value="${k}" ${Number(k) === c.autonomy ? "selected" : ""}>${k}. ${esc(v.name)}</option>`).join("");
  const failedSearch = c.status === "paused" && c.search_note && !c.suppliers.length;
  const priceWord = c.mode === "sell" ? ["Ваша цена", "минимум"] : ["Цель", "максимум"];

  layout(`<a class="back" href="#/campaigns">‹ Поиски</a>
    <div class="row spread"><span class="badge">${modeName(c.mode)}</span>
      ${c.status === "searching" ? `<span class="badge accent">Ищем…</span>` : c.status === "paused" ? `<span class="badge warn">Пауза</span>` : c.status === "done" ? `<span class="badge">Завершён</span>` : `<span class="badge ok">Работает</span>`}</div>
    <h1 style="margin-top:8px">${esc(c.product)}</h1>
    <p class="muted small">${esc(c.region)}${c.audience ? " · " + esc(c.audience) : ""}${c.quantity ? " · " + esc(c.quantity) : ""}${c.target_price ? ` · ${priceWord[0]}: ${c.target_price} ${esc(c.price_unit)}` : ""}${c.limit_price ? `, ${priceWord[1]}: ${c.limit_price}` : ""}</p>
    ${c.contacts_only?"":funnel(c.counts)}
    ${c.search_note ? `<div class="alert small" style="margin-top:10px">${esc(c.search_note)}</div>` : ""}
    <div class="card" style="margin-top:12px">
      ${c.contacts_only?"":`<label style="margin-top:0">Самостоятельность ИИ</label>
      <select id="aut">${levels}</select>`}
      <div class="row wrap-row" style="margin-top:10px">
        ${c.contacts_only || failedSearch ? "" : c.status === "paused" ? `<button class="secondary" data-act="active">▶ Продолжить</button>` : c.status !== "done" ? `<button class="secondary" data-act="paused">❚❚ Пауза</button>` : ""}
        <button class="secondary" data-act="searching" ${c.status==="searching"?"disabled":""}>${c.contacts_only?"Повторить поиск":"Искать ещё"}</button>
        ${failedSearch?`<a class="btn" href="#/contacts/${c.id}">Искать без ИИ</a>`:""}
        <button class="ghost" id="add">＋ Добавить вручную</button>
        <button class="ghost" id="addbulk">📋 Вставить списком</button>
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
    <form id="bulkf" class="card hidden">
      <h3>Вставить список</h3>
      <p class="muted small">Одна строка — одна компания: название, телефон, почта, сайт, @telegram в любом порядке.
        Например, из своих контактов, с выставки или из каталога.</p>
      <textarea name="text" required placeholder="ПакОпт, +7 843 111-22-33, pakopt.ru&#10;Тара+ info@tara.ru"></textarea>
      <p></p><button class="full" type="submit">Добавить всех</button>
    </form>
    ${c.contacts_only ? contactsTable(c) : `<div class="chips">${tabs.map(([k, t]) => `<button class="chip ${filter === k ? "on" : ""}" data-f="${k}">${t}</button>`).join("")}</div>
    ${list.length ? list.map(supplierCard).join("") : `<div class="card empty">${c.status === "searching" ? "Ищем компании. Список обновится автоматически." : "Здесь пусто."}</div>`}`}
    <p style="margin-top:20px"><button class="danger full" id="del">Удалить поиск и все данные</button></p>
  `, "campaigns");
  bindGo();
  if (c.status==="searching") {
    clearInterval(pollSearch);
    pollSearch=setInterval(async()=>{
      if(location.hash!=="#/c/"+id) return clearInterval(pollSearch);
      if(document.hidden || document.querySelector("#addf:not(.hidden),#bulkf:not(.hidden)"))return;
      try {
        const updated=await api("/api/campaigns/"+id);
        if(updated.status!=="searching" && location.hash==="#/c/"+id){clearInterval(pollSearch);viewCampaign(id);}
      } catch(_){clearInterval(pollSearch);}
    },8000);
  }
  document.querySelectorAll("[data-f]").forEach((b) => b.addEventListener("click", () => { filter = b.dataset.f; viewCampaign(id); }));
  document.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/campaigns/${id}`, { method: "PATCH", body: { status: b.dataset.act } });
    toast(b.dataset.act === "searching" ? "Ищем ещё" : "Готово");
    viewCampaign(id);
  }));
  document.getElementById("aut")?.addEventListener("change", async (e) => {
    await api(`/api/campaigns/${id}`, { method: "PATCH", body: { autonomy: Number(e.target.value) } });
    toast("Уровень изменён");
  });
  document.getElementById("add").addEventListener("click", () => document.getElementById("addf").classList.toggle("hidden"));
  document.getElementById("addbulk").addEventListener("click", () => document.getElementById("bulkf").classList.toggle("hidden"));
  bindForm(document.getElementById("bulkf"), async (d) => {
    const r = await api(`/api/campaigns/${id}/suppliers/bulk`, { method: "POST", body: d });
    toast(`Добавлено: ${r.added}` + (r.skipped ? `, уже были: ${r.skipped}` : ""));
    viewCampaign(id);
  });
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
  if (location.hash!=="#/s/"+id) return;
  const o = s.offer || {};
  const offerRows = [["Цена", o.price_text || (o.price != null ? `${o.price} ${o.unit || ""}` : "")], ["Партия / объём", o.moq],
    ["Сроки", o.lead_time], ["Доставка", o.delivery], ["Оплата", o.payment_terms], ["Заметки", o.notes]].filter(([, v]) => v);

  const msgs = s.messages.map((m) => {
    if (m.direction === "out" && (m.status === "draft" || m.status === "failed")) {
      const links = m.links || {};
      const manual = m.channel === "manual";
      const canEmail = s.email && ME.mail_connected;
      return `<div class="bubble draft">
        <div class="small" style="color:var(--warn);margin-bottom:6px">${m.status === "failed" ? "Не отправилось: " + esc(m.error) : manual ? "Черновик — проверьте и отправьте сами: текст скопируется при нажатии" : "Черновик — проверьте и отправьте"}</div>
        ${links.max ? `<div class="small muted">Номер в MAX: <b>${esc(m.max_phone)}</b> <button type="button" class="ghost" data-copytext="${esc(m.max_phone)}">копировать</button></div>` : ""}
        ${m.subject ? `<div class="small muted">Тема: ${esc(m.subject)}</div>` : ""}
        <textarea data-body="${m.id}" style="min-height:160px">${esc(m.body)}</textarea>
        <div class="row wrap-row" style="margin-top:8px">
          ${manual ? `
            ${links.max && ME.max_auto ? `<button data-approve="${m.id}" data-send="max">Отправить в MAX</button>` : ""}
            ${links.max ? `<a class="btn ${ME.max_auto ? "secondary" : ""}" target="_blank" href="${esc(links.max)}" data-copy="${m.id}" data-ch="manual">${ME.max_auto ? "Открыть MAX самому" : "Скопировать и открыть MAX"}</a>` : ""}
            ${canEmail ? `<button class="secondary" data-approve="${m.id}" data-send="email">Отправить письмом</button>` : ""}
            ${links.whatsapp ? `<a class="btn secondary" target="_blank" href="${esc(links.whatsapp)}" data-copy="${m.id}" data-ch="manual">WhatsApp</a>` : ""}
            ${links.telegram ? `<a class="btn secondary" target="_blank" href="${esc(links.telegram)}" data-copy="${m.id}" data-ch="manual">Telegram</a>` : ""}
            ${links.email && !canEmail ? `<a class="btn secondary" href="${esc(links.email)}" data-ch="manual">Почта</a>` : ""}
            ${links.call ? `<a class="btn ghost" href="${esc(links.call)}">Позвонить</a>` : ""}
            <button class="ok" data-approve="${m.id}">✓ Я отправил</button>`
          : `<button data-approve="${m.id}">${m.channel === "max" ? "Отправить в MAX" : "Отправить письмом"}</button>`}
          <button class="ghost" data-cancel="${m.id}">Не отправлять</button>
        </div>
      </div>`;
    }
    const cls = m.direction === "in" ? "in" : "out";
    return `<div class="bubble ${cls} ${m.status}">${esc(m.body)}<div class="meta">${m.direction === "in" ? who(s.campaign.mode) : "Мы"} · ${chName(m.channel)} · ${timeAgo(m.at)}${m.status === "cancelled" ? " · не отправлено" : ""}</div></div>`;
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
        ${/^https?:\/\//i.test(s.source_url || "") ? `<dt>Источник</dt><dd><a target="_blank" rel="noopener" href="${esc(s.source_url)}">${esc(s.source)}</a></dd>` : ""}
        ${s.relevance_reason ? `<dt>Почему</dt><dd>${esc(s.relevance_reason)} (${s.relevance}%)</dd>` : ""}
      </dl>
    </div>
    ${s.campaign.contacts_only ? `<div class="alert info">Поиск без ИИ. Переписка отключена.</div>
    ${s.status==="declined"?'<p>Компания в стоп-листе.</p>':'<button class="ghost" id="optout">Больше не писать этой компании</button>'}` : `<h2>Переписка</h2>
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
    <button class="ghost" id="optout">Больше не писать этой компании</button>` : `<div class="alert small" style="margin-top:12px">Компания отказалась или попросила не писать — сообщения ей больше не отправляются.</div>`}`}
    <button class="ghost" id="del" style="color:var(--bad)">Удалить данные о компании</button>
  `, "campaigns");

  const refresh = () => viewSupplier(id);
  const sentVia = {};
  document.querySelectorAll("[data-ch]").forEach((a) => a.addEventListener("click", () => {
    const id = a.dataset.copy || a.closest(".bubble").querySelector("[data-body]").dataset.body;
    sentVia[id] = a.dataset.ch;
  }));
  document.querySelectorAll("[data-copy]").forEach((a) => a.addEventListener("click", () => {
    const t = document.querySelector(`[data-body="${a.dataset.copy}"]`).value;
    navigator.clipboard?.writeText(t).then(() => toast("Текст скопирован — вставьте его в чат"), () => {});
  }));
  document.querySelectorAll("[data-copytext]").forEach((b) => b.addEventListener("click", () => {
    navigator.clipboard?.writeText(b.dataset.copytext).then(() => toast("Номер скопирован"), () => {});
  }));
  document.querySelectorAll("[data-approve]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    try {
      const body = document.querySelector(`[data-body="${b.dataset.approve}"]`).value;
      const channel = b.dataset.send || sentVia[b.dataset.approve] || undefined;
      await api(`/api/messages/${b.dataset.approve}/approve`, { method: "POST", body: { body, channel } });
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
  const st = META.persona_styles[u.persona.style] || META.persona_styles.ai;
  layout(`<h1>Настройки</h1>
    ${META.local ? '<a class="btn secondary full" href="#/host">Доступ с телефона</a>' : ""}
    ${META.desktop ? `<a class="card link row spread" href="#/keys"><div><h3>Подключения</h3><span class="small muted">ProxyAPI, DaData и лимит расходов</span></div>${ico("next")}</a>` : ""}
    <div class="card link" data-go="#/persona">
      <div class="row spread"><h3>Как представляться</h3><span class="badge accent">${esc(st.name)}</span></div>
      <p class="small muted">${esc(u.persona.preview[u.role === "supplier" ? "sell" : "buy"].greeting)}</p>
      <span class="small" style="color:var(--accent)">Изменить ›</span>
    </div>

    <form id="chan" class="card ${META.desktop?"hidden":""}">
      <h3>Куда писать в первую очередь</h3>
      <div class="choice two" id="pc">
        <input type="hidden" name="preferred_channel" value="${u.preferred_channel}">
        <div class="option ${u.preferred_channel === "max" ? "on" : ""}" data-value="max"><b>MAX</b><span>${u.max_auto ? "Если у компании есть мобильный. ИИ пишет сам с вашего номера." : "Если у компании есть мобильный. Подключите MAX ниже, чтобы ИИ писал сам."}</span></div>
        <div class="option ${u.preferred_channel === "email" ? "on" : ""}" data-value="email"><b>Почта</b><span>ИИ отправляет и отвечает сам (нужна подключённая почта).</span></div>
      </div>
    </form>

    <form id="maxf" class="card">
      <div class="row spread"><h3>MAX — ИИ пишет сам</h3>${u.max_auto ? `<span class="badge ok">подключён</span>` : `<span class="badge">не подключён</span>`}</div>
      <p class="small muted">Бот MAX не может написать первым, поэтому ИИ пишет с вашего номера через сервис GREEN-API.</p>
      <ol class="small muted" style="padding-left:18px;margin:6px 0">
        <li>Зарегистрируйтесь на green-api.com и создайте инстанс для MAX.</li>
        <li>В личном кабинете войдите в свой MAX по номеру и SMS-коду. Лучше отдельный рабочий номер.</li>
        <li>Скопируйте сюда ID инстанса и токен.</li>
      </ol>
      <label>ID инстанса (idInstance)</label><input name="max_gw_instance" inputmode="numeric" value="${esc(u.max_gw_instance)}">
      <label>Токен (apiTokenInstance)</label><input name="max_gw_token" type="password" placeholder="${u.max_auto ? "сохранён — введите, чтобы заменить" : ""}">
      <details class="small muted ${META.desktop?"hidden":""}" style="margin-top:8px"><summary>Адрес API (обычно не нужен)</summary>
        <input name="max_gw_host" value="${esc(u.max_gw_host)}" placeholder="https://api.green-api.com/v3"></details>
      <div class="alert small" style="margin-top:12px">Правила MAX против массовых рассылок. Чтобы номер не заблокировали, ИИ начинает не больше ${META.max_daily_limit} новых диалогов в день, с паузой между ними и только в рабочее время. Тем, кто ответил «нет», больше не пишет.</div>
      <div class="row"><button class="grow" type="submit">Сохранить</button><button type="button" class="secondary" id="checkmax">Проверить</button></div>
      <p class="small muted">Сначала сохраните ID и токен, затем нажмите «Проверить».</p>
      ${u.max_auto ? `<button type="button" class="ghost" id="offmax">Отключить</button>` : ""}
    </form>

    ${META.desktop && !u.persona.is_set ? '<a class="btn full" href="#/persona">Далее · Как представляться</a>' : ""}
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

    <form id="mail" class="card ${META.desktop?"hidden":""}">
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

    <div class="card ${META.desktop?"hidden":""}">
      <h3>Уведомления</h3>
      <p class="small muted">Бот пришлёт, когда кого-то нашли, кто-то ответил или нужен ваш ответ.</p>
      ${META.max_configured || META.telegram_configured ? `<div class="row wrap-row">
        ${META.max_configured ? `<button class="secondary" data-notify="max">${u.max_connected ? "MAX ✓ — заново" : "Подключить MAX"}</button>` : ""}
        ${META.telegram_configured ? `<button class="secondary" data-notify="telegram">${u.telegram_connected ? "Telegram ✓ — заново" : "Подключить Telegram"}</button>` : ""}
      </div>` : `<p class="small muted">Бот не настроен администратором.</p>`}
    </div>

    <div class="card">
      <h3>Приложение на телефон</h3>
      <p class="small muted">${META.desktop ? "Адрес действует до остановки туннеля. Для входа с нового устройства или из отдельного приложения запросите новое приглашение." : ""}</p><p class="small muted">iPhone: в Safari нажмите «Поделиться» → «На экран „Домой“». Android: меню Chrome → «Добавить на главный экран».</p>
    </div>

    <div class="card">
      <p class="small muted">${esc(u.email)} · <a href="privacy.html" target="_blank">Правила и данные</a></p>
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
    ME = await api("/api/me", { method: "PUT", body: d }); toast("Сохранено"); if(["#/max","#/settings"].includes(location.hash))viewSettings();
  });
  document.getElementById("check").addEventListener("click", async (e) => {
    e.target.disabled = true;
    try { await api("/api/me/check-mail", { method: "POST" }); toast("Почта работает ✓"); }
    catch (err) { toast(err.message); }
    e.target.disabled = false;
  });
  if(location.hash==="#/max") document.getElementById("maxf").scrollIntoView();
  bindForm(document.getElementById("maxf"), async (d) => {
    if (!d.max_gw_token) delete d.max_gw_token;
    if (!d.max_gw_instance || (!d.max_gw_token && !u.max_auto)) throw Error("Нужны ID инстанса и токен");
    if (META.desktop) delete d.max_gw_host;
    ME = await api("/api/me", { method: "PUT", body: d }); toast("Сохранено"); if(["#/max","#/settings"].includes(location.hash))viewSettings();
  });
  document.getElementById("maxf").addEventListener("input",()=>{
    document.getElementById("checkmax").disabled=true;
  });
  document.getElementById("checkmax").addEventListener("click", async (e) => {
    e.target.disabled = true;
    try { await api("/api/me/check-max", { method: "POST" }); toast("MAX подключён ✓"); }
    catch (err) { toast(err.message); }
    e.target.disabled = false;
  });
  const offmax = document.getElementById("offmax");
  if (offmax) offmax.addEventListener("click", async () => {
    ME = await api("/api/me", { method: "PUT", body: { max_gw_instance: "" } }); toast("Отключено"); viewSettings();
  });
  bindGo();
  choice(document.getElementById("pc"), "preferred_channel", async (v) => {
    ME = await api("/api/me", { method: "PUT", body: { preferred_channel: v } });
    toast(v === "max" ? "Сначала MAX" : "Сначала почта");
  });
  document.querySelectorAll("[data-notify]").forEach((b) => b.addEventListener("click", async () => {
    const r = await api("/api/me/notify-link", { method: "POST" });
    location.href = r[b.dataset.notify];
  }));
  document.getElementById("logout").addEventListener("click", async () => { await api("/api/logout", { method: "POST" }); ME = null; go("#/login"); });
  document.getElementById("delme").addEventListener("click", async () => {
    if (!confirm("Удалить аккаунт и все данные без возможности восстановления?")) return;
    await api("/api/me", { method: "DELETE" }); ME = null; go("#/register");
  });
}

// ------------------------------------------------------------ как представляться
function viewPersona() {
  const p = ME.persona;
  const first = !p.is_set;
  const previewMode = ME.role === "supplier" ? "sell" : "buy";
  const opts = Object.entries(META.persona_styles).map(([k, v]) => `
    <div class="option ${p.style === k ? "on" : ""}" data-value="${k}"><b>${esc(v.name)}</b><span>${esc(v.short)}</span></div>`).join("");
  layout(`${first ? "" : `<a class="back" href="#/settings">‹ Настройки</a>`}
    <h1>Как представляться</h1>
    <p class="muted">От чьего имени ИИ пишет поставщикам и покупателям.</p>
    <form id="f">
      <div class="choice" id="st"><input type="hidden" name="style" value="${esc(p.style)}">${opts}</div>
      <div id="f-employee">
        <label>Имя</label><input name="name" value="${esc(p.name || ME.contact_name)}" placeholder="Анна">
        <label>Должность (необязательно)</label><input name="position" value="${esc(p.position)}" placeholder="менеджер по закупкам">
      </div>
      <div id="f-custom">
        <label>Как представиться</label>
        <textarea name="intro" placeholder="Меня зовут Анна, я занимаюсь закупками в сети кофеен «Зерно».">${esc(p.intro)}</textarea>
        <label>Подпись (необязательно)</label>
        <textarea name="signature" style="min-height:70px" placeholder="Анна, кофейни «Зерно»&#10;+7 900 000-00-00">${esc(p.signature)}</textarea>
      </div>
      <h2>Так будет выглядеть</h2>
      <div class="chips"><button type="button" class="chip ${previewMode === "buy" ? "on" : ""}" data-pm="buy">Поставщикам</button><button type="button" class="chip ${previewMode === "sell" ? "on" : ""}" data-pm="sell">Покупателям</button></div>
      <div class="bubble out" id="pv" style="max-width:100%"></div>
      <div class="alert info small" style="margin-top:12px">При любом варианте: если собеседник прямо спросит «вы бот?», ИИ ответит честно. В подписи всегда есть возможность отказаться. Для рекламы требуется предварительное согласие адресата.</div>
      <button class="full" type="submit">${first ? "Сохранить и продолжить" : "Сохранить"}</button>
    </form>`, "settings");

  const form = document.getElementById("f");
  let pm = previewMode;
  let timer = null;
  const show = () => {
    const style = form.elements.style.value;
    document.getElementById("f-employee").classList.toggle("hidden", style !== "employee");
    document.getElementById("f-custom").classList.toggle("hidden", style !== "custom");
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const d = Object.fromEntries(new FormData(form));
      try {
        const r = await api("/api/me/persona/preview", { method: "POST", body: d });
        document.getElementById("pv").textContent = `${r[pm].greeting}\n…\n\n${r[pm].signature}`;
      } catch (_) { /* ничего */ }
    }, 250);
  };
  choice(document.getElementById("st"), "style", show);
  form.addEventListener("input", show);
  document.querySelectorAll("[data-pm]").forEach((b) => b.addEventListener("click", () => {
    pm = b.dataset.pm;
    document.querySelectorAll("[data-pm]").forEach((x) => x.classList.toggle("on", x === b));
    show();
  }));
  show();
  bindForm(form, async (d) => {
    ME = await api("/api/me/persona", { method: "PUT", body: d });
    toast("Сохранено");
    if(location.hash==="#/persona")go(first ? "#/new" : "#/settings");
  });
}

// ------------------------------------------------------------ маршруты
async function route() {
  const h = location.hash || "#/";
  try {
    clearInterval(pollSearch);
    clearTimeout(refresh);
    if (h.startsWith("#/invite/")) {
      const token = h.slice(9);
      history.replaceState(null,"",location.pathname);
      intro("Личное приглашение","Для работы оставьте ноутбук включённым. Вы можете находиться в разных сетях.",
        `<h2>Подключиться к ноутбуку</h2><p class="muted">Убедитесь, что вы получили ссылку от владельца. Он контролирует данные на этом компьютере.</p>
        <p class="small muted">${esc(location.hostname)}</p><button class="full" id="accept">Принять приглашение ${ico("next")}</button>
        <p class="small muted">На iPhone откройте исходную ссылку в Safari. Приглашение можно принять только один раз.</p>`);
      document.getElementById("accept").onclick=async e=>{
      e.currentTarget.disabled=true;
      try {
        const r=await api("/api/pair",{method:"POST",headers:{"X-Invitation":token}});
        META=null;ME=null;return go(r.registered?"#/login":"#/register");
      } catch(err) { return needLink(err.message); }
      };return;
    }
    if (!META) META = await api("/api/meta");
    if ((location.hash || "#/") !== h) return;
    if (h==="#/host" && META.local) return await viewHost();
    if (h === "#/login") return viewAuth("login");
    if (h === "#/register") return viewAuth("register");
    if (!ME) ME = await api("/api/me");
    if ((location.hash || "#/") !== h) return;
    let m;
    if (h === "#/" || h === "") return await viewHome();
    if (h === "#/campaigns") return await viewCampaigns();
    if (h === "#/new") return viewNew();
    if (h === "#/contacts") return viewContactsNew();
    if ((m = h.match(/^#\/contacts\/(\d+)$/))) {
      const previous = await api(`/api/campaigns/${m[1]}`);
      if (h === location.hash) return viewContactsNew(previous);
      return;
    }
    if (h === "#/settings" || h === "#/max") return viewSettings();
    if (META.desktop && h==="#/keys") return await viewKeys();
    if (h === "#/persona") return viewPersona();
    if ((m = h.match(/^#\/c\/(\d+)$/))) return await viewCampaign(m[1]);
    if ((m = h.match(/^#\/s\/(\d+)$/))) return await viewSupplier(m[1]);
    go("#/");
  } catch (err) {
    if (err.message === "Нужно приглашение") return;
    if (err.message==="Нужно войти") return;
    if (!$app.innerHTML) return needLink(err.message);
    toast(err.message);
  }
}

window.addEventListener("hashchange", () => { window.scrollTo(0, 0); route(); });
setTimeout(() => document.getElementById("splash")?.remove(), 1800);
route();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
