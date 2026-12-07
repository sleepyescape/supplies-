"use strict";
// Демо без сервера: подменяет fetch("/api/...") данными в памяти браузера.
// Логика упрощена (ответы ИИ имитируются), интерфейс — настоящий из app/static.
(() => {
  const now = () => new Date().toISOString().replace(/Z?$/, "");
  const ago = (min) => new Date(Date.now() - min * 60000).toISOString().replace(/Z$/, "");
  const AUT = {
    0: { name: "Помощник", short: "Ищет и готовит сообщения. Каждое отправляете вы, одной кнопкой." },
    1: { name: "Разведчик", short: "Сам пишет первые сообщения и уточняет условия. Не торгуется и ничего не обещает." },
    2: { name: "Переговорщик", short: "Торгуется в пределах вашей цены. Итоговое «договорились» — только после вашего подтверждения." },
    3: { name: "Агент", short: "Сам договаривается о предварительных условиях в пределах лимита. Договор и оплата — всегда вы." },
  };
  const STYLES = {
    ai: { name: "ИИ-помощник компании", short: "«Я ИИ-помощник по закупкам компании…». Самый прозрачный вариант." },
    assistant: { name: "Помощник компании", short: "«Я помощник по закупкам компании…», без слова «ИИ»." },
    employee: { name: "От имени сотрудника", short: "Пишет от вашего имени и должности: «Анна, менеджер по закупкам»." },
    custom: { name: "Свой текст", short: "Вы сами пишете, как представиться и какую поставить подпись." },
  };
  const META = {
    modes: { buy: { name: "Ищу поставщиков" }, sell: { name: "Ищу покупателей" } },
    autonomy: AUT, persona_styles: STYLES, search_configured: true, llm_configured: true,
    telegram_configured: true, max_configured: true, sell_daily_limit: 10, max_daily_limit: 20,
  };
  const persona = { style: "employee", name: "Анна", position: "менеджер по закупкам", intro: "", signature: "", is_set: true };
  const ME = {
    id: 1, email: "demo@example.ru", company_name: "Кофейня «Зерно»", contact_name: "Анна", contact_phone: "+7 900 555-01-23",
    role: "buyer", daily_limit: 25, smtp_host: "smtp.yandex.ru", smtp_port: 465, imap_host: "imap.yandex.ru", imap_port: 993,
    mail_login: "zakupki@zerno.example", mail_connected: true, telegram_connected: false, max_connected: true,
    preferred_channel: "max", max_auto: true, max_gw_instance: "1100000001", max_gw_host: "",
  };

  // ---- как представляться (как app/persona.py)
  const dept = (m) => (m === "buy" ? "по закупкам" : "отдела продаж");
  const pos = (p, m) => p.position || (m === "buy" ? "менеджер по закупкам" : "менеджер по продажам");
  const intro = (p, m) => p.style === "assistant" ? `помощник ${dept(m)} компании ${ME.company_name}`
    : p.style === "employee" ? `${p.name || ME.contact_name}, ${pos(p, m)} компании ${ME.company_name}`
    : p.style === "custom" && p.intro ? p.intro : `ИИ-помощник ${dept(m)} компании ${ME.company_name}`;
  const signature = (p, m) => {
    const l = ["—"];
    if (p.style === "custom" && p.signature) l.push(p.signature);
    else if (p.style === "employee") l.push(`${p.name || ME.contact_name}, ${pos(p, m)}`, ME.company_name, ME.contact_phone);
    else l.push(`${p.style === "ai" ? "ИИ-помощник" : "Помощник"} ${dept(m)} ${ME.company_name}`, `Ответственный сотрудник: ${ME.contact_name}, ${ME.contact_phone}`);
    l.push("Если вам это неинтересно, ответьте «нет» — больше не напишем.");
    return l.join("\n");
  };
  const greeting = (p, m) => p.style === "employee" ? `Здравствуйте! Меня зовут ${p.name || ME.contact_name}, я ${pos(p, m)} компании ${ME.company_name}.`
    : p.style === "custom" && p.intro ? `Здравствуйте! ${p.intro}` : `Здравствуйте! Я ${intro(p, m)}.`;
  const preview = (p) => ({ buy: { greeting: greeting(p, "buy"), signature: signature(p, "buy") }, sell: { greeting: greeting(p, "sell"), signature: signature(p, "sell") } });
  const me = () => ({ ...ME, persona: { ...persona, preview: preview(persona) } });

  // ---- данные
  let seq = 100;
  const campaigns = [
    { id: 1, mode: "buy", product: "Бумажные стаканы 250 мл с логотипом", region: "Казань", audience: "производители", details: "Двухслойные, печать в 1 цвет",
      quantity: "5000 шт. в месяц", target_price: 6, limit_price: 8, price_unit: "₽ за шт.", autonomy: 2, status: "active", search_note: "",
      search_queries: ["производство бумажных стаканов", "одноразовая посуда оптом", "печать на стаканах"], created_at: ago(2900) },
    { id: 2, mode: "sell", product: "Кофе в зёрнах собственной обжарки", region: "Казань", audience: "кафе, офисы, коворкинги", details: "Обжарка раз в неделю, доставка своим транспортом",
      quantity: "от 5 кг", target_price: 1900, limit_price: 1600, price_unit: "₽ за кг", autonomy: 1, status: "active", search_note: "", search_queries: [], created_at: ago(1500) },
  ];
  const first = (body) => `${greeting(persona, "buy")} ${body}\n\n${signature(persona, "buy")}`;
  const S = (id, cid, name, status, rel, extra = {}) => ({ id, campaign_id: cid, name, status, relevance: rel, offer: {}, summary: "", needs_human: false, human_reason: "",
    address: "Казань", categories: "Упаковка, одноразовая посуда", email: "", phone: "", website: "", telegram: "", whatsapp: "", source: "2gis",
    source_url: "", relevance_reason: "Производитель бумажной посуды", messages: [], last_activity: ago(60), ...extra });
  const ask = "Ищем бумажные стаканы 250 мл с логотипом, около 5000 шт. в месяц, Казань. Подскажите цену за штуку, минимальную партию и сроки?";
  const M = (dir, ch, body, status, min, kind = "reply") => ({ id: ++seq, direction: dir, channel: ch, kind, subject: "", body, status, error: "", at: ago(min) });
  const suppliers = [
    S(1, 1, "ПакПром", "negotiating", 95, { phone: "+7 917 200-11-22", email: "sales@pakprom.example", website: "pakprom.example",
      offer: { price: 6.5, price_text: "6,5 ₽/шт.", moq: "3000 шт.", lead_time: "7 дней", delivery: "бесплатно по Казани" },
      summary: "Готовы 6,5 ₽ при 5000 шт., доставка бесплатно.", needs_human: true, human_reason: "поставщик согласен — подтвердите договорённость",
      messages: [M("out", "max", first(ask), "sent", 1500, "first"), M("in", "max", "Добрый день! 7 ₽/шт. при партии от 3000, срок 7 дней.", "received", 900),
        M("out", "max", "Спасибо! При объёме 5000 шт. ежемесячно сможете предложить 6 ₽?", "sent", 880),
        M("in", "max", "Можем 6,5 ₽ при 5000 шт., доставка по Казани бесплатно.", "received", 40),
        M("out", "max", "Отлично, условия подходят. Передаю предложение руководителю на подтверждение и вернусь с ответом.\n\n" + signature(persona, "buy"), "draft", 39)] }),
    S(2, 1, "Тара-Казань", "negotiating", 88, { phone: "+7 927 300-44-55", offer: { price: 7.2, price_text: "7,2 ₽/шт.", moq: "5000 шт.", lead_time: "10 дней" },
      summary: "Предложили 7,2 ₽, ИИ торгуется к 6 ₽.", messages: [M("out", "max", first(ask), "sent", 1400, "first"),
        M("in", "max", "Здравствуйте. 7,2 рубля, партия от 5000, 10 рабочих дней.", "received", 300),
        M("out", "max", "Спасибо! У других поставщиков есть предложения около 6,5 ₽. Сможете снизить цену при ежемесячных заказах?", "sent", 290)] }),
    S(3, 1, "ЭкоУпак", "replied", 80, { email: "opt@ekoupak.example", phone: "+7 843 250-00-00", offer: { price_text: "прайс в файле", moq: "1000 шт." },
      summary: "Прислали прайс, просят созвониться.", needs_human: true, human_reason: "просят созвониться",
      messages: [M("out", "email", first(ask), "sent", 1300, "first"), M("in", "email", "Добрый день, прайс во вложении. Давайте созвонимся, обсудим печать.", "received", 120)] }),
    S(4, 1, "Бумажный двор", "contacted", 76, { phone: "+7 960 111-22-33", messages: [M("out", "max", first(ask), "sent", 200, "first")] }),
    S(5, 1, "Полиграф+", "found", 70, { phone: "+7 903 444-55-66",
      messages: [M("out", "manual", first(ask), "draft", 5, "first")] }),
    S(6, 1, "СтаканОпт", "declined", 82, { summary: "Ответил «не актуально» — больше не пишем.", messages: [M("out", "max", first(ask), "sent", 1600, "first"), M("in", "max", "Не актуально, спасибо", "received", 1000)] }),
    S(7, 1, "Посуда-Маркет", "rejected", 30, { relevance_reason: "Розничный магазин, не производитель" }),
    S(8, 2, "Кофейня «Утро»", "contacted", 85, { categories: "Кофейня", messages: [M("out", "max", "Здравствуйте! Меня зовут Анна… предлагаем свежую обжарку для кофеен, доставка в день заказа. Актуально для вас?", "sent", 300, "first")] }),
    S(9, 2, "Коворкинг «Точка»", "replied", 78, { categories: "Коворкинг", offer: { moq: "8 кг в месяц", notes: "просят образцы" },
      summary: "Интересно, нужно около 8 кг в месяц, просят образцы.", messages: [M("out", "email", "Здравствуйте! … кофе для гостей коворкинга. Кому лучше направить предложение?", "sent", 700, "first"),
        M("in", "email", "Интересно. Берём около 8 кг в месяц. Можно образцы?", "received", 100), M("out", "email", "Конечно! Привезём 2 сорта по 250 г на этой неделе. Какой день удобен?", "sent", 95)] }),
    S(10, 2, "Пекарня «Хлебница»", "found", 72, { categories: "Пекарня, кафе" }),
  ];
  const events = [
    { id: 4, kind: "needs_human", text: "ПакПром: нужен ваш ответ — поставщик согласен, подтвердите", supplier_id: 1, campaign_id: 1, at: ago(39) },
    { id: 3, kind: "offer", text: "ЭкоУпак: прислали прайс, просят созвониться", supplier_id: 3, campaign_id: 1, at: ago(120) },
    { id: 2, kind: "offer", text: "Коворкинг «Точка»: нужно около 8 кг в месяц, просят образцы", supplier_id: 9, campaign_id: 2, at: ago(100) },
    { id: 1, kind: "found", text: "«Бумажные стаканы»: найдено 18, подходят 7 (поставщики)", campaign_id: 1, at: ago(2880) },
  ];
  const event = (kind, text, sup) => events.unshift({ id: ++seq, kind, text, supplier_id: sup?.id, campaign_id: sup?.campaign_id, at: now() });

  // ---- представления (как app/main.py)
  const counts = (cid) => suppliers.filter((s) => cid == null || s.campaign_id === cid).reduce((a, s) => (a[s.status] = (a[s.status] || 0) + 1, a), {});
  const camp = (c) => ({ ...c, counts: counts(c.id), attention: suppliers.filter((s) => s.campaign_id === c.id && s.needs_human).length });
  const brief = (s) => ({ ...s, has_email: !!s.email, has_phone: !!s.phone, pending_drafts: s.messages.filter((m) => m.status === "draft").length, messages: undefined });
  const mobile = (s) => { const d = (s.phone || "").replace(/\D/g, ""); return d.length === 11 && d.startsWith("79") ? "+" + d : ""; };
  const msgOut = (m, s) => {
    const d = { ...m };
    if (m.direction === "out" && m.channel === "manual") {
      d.links = {};
      if (mobile(s)) { d.links.max = "https://max.ru/"; d.max_phone = mobile(s); d.links.whatsapp = `https://wa.me/${mobile(s).slice(1)}?text=${encodeURIComponent(m.body)}`; }
    }
    return d;
  };
  const full = (s) => ({ ...brief(s), ...s, campaign: { id: s.campaign_id, product: campaigns.find((c) => c.id === s.campaign_id).product, mode: campaigns.find((c) => c.id === s.campaign_id).mode },
    messages: s.messages.map((m) => msgOut(m, s)) });
  const sup = (id) => suppliers.find((s) => s.id === +id);
  const msg = (id) => { for (const s of suppliers) { const m = s.messages.find((x) => x.id === +id); if (m) return [m, s]; } return [null, null]; };

  // ---- «ИИ» для демо: достаёт цену из ответа и предлагает следующий шаг
  function fakeAI(s, text) {
    const c = campaigns.find((x) => x.id === s.campaign_id);
    const low = text.toLowerCase();
    if (/не пиш|не актуал|не интерес|нет, спасибо|отпиш/.test(low)) {
      s.status = "declined"; s.summary = "Отказался — больше не пишем."; s.needs_human = false;
      s.messages.forEach((m) => { if (m.status === "draft") m.status = "cancelled"; });
      event("declined", `${s.name}: отказался, больше не пишем`, s); return;
    }
    const num = low.match(/(\d+[.,]?\d*)\s*(₽|руб|р\.|р\b)/) || low.match(/цена\D{0,10}(\d+[.,]?\d*)/);
    const price = num ? parseFloat(num[1].replace(",", ".")) : null;
    const moq = low.match(/(от\s*\d[\d\s]*\s*(шт|кг|уп)\S*)/);
    if (price != null) s.offer = { ...s.offer, price, price_text: `${num[1]} ${c.price_unit}` };
    if (moq) s.offer = { ...s.offer, moq: moq[1] };
    const reasons = [];
    if (/договор|предоплат|оплат|счёт|счет\b|реквизит/.test(low)) reasons.push("речь о договоре или оплате");
    if (/позвон|созвон|звонок/.test(low)) reasons.push("просят созвониться");
    let reply;
    if (price != null && c.limit_price && (c.mode === "buy" ? price > c.limit_price : price < c.limit_price)) {
      if (c.autonomy >= 2) reply = `Спасибо! Для нас это дороговато. При регулярных заказах сможете предложить ${c.target_price} ${c.price_unit}?`;
      else reasons.push(`цена ${price} ${c.mode === "buy" ? "выше максимума" : "ниже минимума"} ${c.limit_price}`);
    } else if (price != null) {
      reply = c.autonomy >= 3 ? "Спасибо, условия подходят. Ответственный сотрудник свяжется для оформления." : "Спасибо! Условия интересные, передаю руководителю и вернусь с ответом.";
      if (c.autonomy < 3) reasons.push("условия в пределах цены — подтвердите договорённость");
      else { s.status = "agreed"; event("agreed", `${s.name}: договорились по ${price}`, s); }
    } else {
      reply = "Спасибо за ответ! Подскажите, пожалуйста, цену, минимальную партию и сроки?";
    }
    if (s.status !== "agreed") s.status = price != null ? "negotiating" : "replied";
    s.summary = price != null ? `Предлагают ${price} ${c.price_unit}${s.offer.moq ? ", " + s.offer.moq : ""}.` : "Ответили, уточняем условия.";
    s.needs_human = reasons.length > 0; s.human_reason = reasons.join("; ");
    if (reply) {
      const auto = !s.needs_human && c.autonomy >= 1;
      s.messages.push(M("out", "max", reply + "\n\n" + signature(persona, c.mode), auto ? "sent" : "draft", 0));
    }
    if (price != null) event("offer", `${s.name}: ${s.summary}`, s);
    if (s.needs_human) event("needs_human", `${s.name}: нужен ваш ответ — ${s.human_reason}`, s);
  }

  // ---- поиск для новой кампании (имитация)
  const NAMES = { buy: ["ОптТорг", "Завод «Прогресс»", "Регион-Снаб", "ТД «Северный»", "ПромСклад"], sell: ["Кафе «Лето»", "Офис-центр «Плаза»", "Сеть «Вкусно рядом»", "Кофейня «Бариста»", "Коворкинг «Улей»"] };
  function simulateSearch(c) {
    setTimeout(() => {
      NAMES[c.mode].forEach((n, i) => {
        const s = S(++seq, c.id, n, i === 4 ? "rejected" : "contacted", [92, 85, 80, 74, 35][i], { categories: c.audience || c.product, address: c.region, phone: `+7 9${i}0 123-45-6${i}` });
        if (s.status === "contacted") s.messages.push(M("out", "max", `${greeting(persona, c.mode)} …\n\n${signature(persona, c.mode)}`, c.autonomy ? "sent" : "draft", 0, "first"));
        if (!c.autonomy && s.status === "contacted") s.status = "found";
        suppliers.push(s);
      });
      c.status = "active";
      event("found", `«${c.product}»: найдено 5, подходят 4`, null);
    }, 2500);
  }

  // ---- маршруты
  const routes = [
    ["GET", /^\/api\/meta$/, () => META],
    ["GET", /^\/api\/me$/, () => me()],
    ["PUT", /^\/api\/me$/, (b) => { Object.assign(ME, Object.fromEntries(Object.entries(b).filter(([k]) => k in ME))); return me(); }],
    ["POST", /^\/api\/me\/persona\/preview$/, (b) => preview(b)],
    ["PUT", /^\/api\/me\/persona$/, (b) => { if (b.style === "employee" && !b.name) throw "Укажите имя, от которого писать"; Object.assign(persona, b, { is_set: true }); return me(); }],
    ["POST", /^\/api\/me\/(check-mail|check-max|notify-link)$/, () => { throw "В демо подключения не проверяются"; }],
    ["POST", /^\/api\/(login|register)$/, () => me()],
    ["POST", /^\/api\/logout$/, () => { throw "В демо выйти нельзя"; }],
    ["DELETE", /^\/api\/me$/, () => { throw "В демо удалить аккаунт нельзя"; }],
    ["GET", /^\/api\/dashboard$/, () => {
      const drafts = [];
      suppliers.forEach((s) => s.messages.forEach((m) => { if (m.status === "draft") drafts.push({ message_id: m.id, supplier_id: s.id, supplier: s.name, kind: m.kind, channel: m.channel }); }));
      return { counts: counts(), campaigns: campaigns.slice().reverse().map(camp), attention: suppliers.filter((s) => s.needs_human).map(brief), drafts,
        events: events.slice(0, 30), sent_today: 6, daily_limit: ME.daily_limit, ai_spent_month_rub: 214.6, ai_budget_rub: 2500 };
    }],
    ["POST", /^\/api\/campaigns$/, (b) => { const c = { ...b, id: ++seq, status: "searching", search_note: "", search_queries: [], created_at: now() }; campaigns.push(c); simulateSearch(c); return camp(c); }],
    ["GET", /^\/api\/campaigns\/(\d+)$/, (b, id) => { const c = campaigns.find((x) => x.id === +id); const order = { agreed: 0, negotiating: 1, replied: 2 };
      return { ...camp(c), suppliers: suppliers.filter((s) => s.campaign_id === c.id).sort((a, z) => (z.needs_human - a.needs_human) || ((order[a.status] ?? 5) - (order[z.status] ?? 5)) || (z.relevance - a.relevance)).map(brief) }; }],
    ["PATCH", /^\/api\/campaigns\/(\d+)$/, (b, id) => { const c = campaigns.find((x) => x.id === +id); if (b.status === "searching") { c.status = "searching"; simulateSearch(c); } else if (b.status) c.status = b.status; if (b.autonomy != null) c.autonomy = b.autonomy; return camp(c); }],
    ["DELETE", /^\/api\/campaigns\/(\d+)$/, () => { throw "В демо удалять нельзя"; }],
    ["POST", /^\/api\/campaigns\/(\d+)\/suppliers$/, (b, id) => { const s = S(++seq, +id, b.name, "found", 100, { phone: b.phone || "", email: b.email || "", source: "manual" }); suppliers.push(s); return brief(s); }],
    ["POST", /^\/api\/campaigns\/(\d+)\/suppliers\/bulk$/, (b, id) => { let added = 0;
      for (const line of (b.text || "").split("\n")) { const t = line.trim(); if (!t) continue;
        const phone = (t.match(/(?:\+7|8)[\d\s()\-]{10,}/) || [""])[0].trim(), email = (t.match(/\S+@\S+\.\w+/) || [""])[0];
        const name = t.replace(phone, "").replace(email, "").replace(/[,;]+/g, " ").replace(/\s+/g, " ").trim() || email || phone;
        suppliers.push(S(++seq, +id, name, "found", 100, { phone, email, source: "manual" })); added++; }
      return { added, skipped: 0 }; }],
    ["GET", /^\/api\/suppliers\/(\d+)$/, (b, id) => full(sup(id))],
    ["DELETE", /^\/api\/suppliers\/(\d+)$/, () => { throw "В демо удалять нельзя"; }],
    ["POST", /^\/api\/suppliers\/(\d+)\/incoming$/, (b, id) => { const s = sup(id); s.messages.forEach((m) => { if (m.status === "draft") m.status = "cancelled"; });
      s.messages.push(M("in", "manual", b.text, "received", 0, "incoming")); fakeAI(s, b.text); return full(s); }],
    ["POST", /^\/api\/suppliers\/(\d+)\/send$/, (b, id) => { const s = sup(id); s.messages.push(M("out", "max", b.text, "sent", 0)); s.needs_human = false; return full(s); }],
    ["POST", /^\/api\/suppliers\/(\d+)\/resolve$/, (b, id) => { const s = sup(id); if (b.status) s.status = b.status; s.needs_human = false; s.human_reason = ""; return full(s); }],
    ["POST", /^\/api\/suppliers\/(\d+)\/optout$/, (b, id) => { const s = sup(id); s.status = "declined"; s.needs_human = false; return full(s); }],
    ["POST", /^\/api\/messages\/(\d+)\/approve$/, (b, id) => { const [m, s] = msg(id); if (b.body) m.body = b.body; if (b.channel) m.channel = b.channel;
      m.status = "sent"; if (s.status === "found") s.status = "contacted"; s.needs_human = false; return full(s); }],
    ["POST", /^\/api\/messages\/(\d+)\/cancel$/, (b, id) => { const [m, s] = msg(id); m.status = "cancelled"; return full(s); }],
  ];

  const realFetch = window.fetch.bind(window);
  window.fetch = async (url, init = {}) => {
    const path = String(url).split("?")[0];
    if (!path.startsWith("/api/")) return realFetch(url, init);
    const method = (init.method || "GET").toUpperCase();
    const body = init.body ? JSON.parse(init.body) : {};
    await new Promise((r) => setTimeout(r, 120));
    for (const [m, re, fn] of routes) {
      const hit = m === method && path.match(re);
      if (!hit) continue;
      try { return new Response(JSON.stringify(fn(body, hit[1])), { status: 200, headers: { "Content-Type": "application/json" } }); }
      catch (e) { return new Response(JSON.stringify({ error: String(e) }), { status: 400, headers: { "Content-Type": "application/json" } }); }
    }
    return new Response(JSON.stringify({ error: "В демо это недоступно" }), { status: 400, headers: { "Content-Type": "application/json" } });
  };
  window.confirm = () => true;
})();
