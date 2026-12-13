"use strict";

const get = id => document.getElementById(id);
const source = get("source");
const limit = get("limit");
const model = get("model");
const federal = get("federal");
const slideLimit = get("slide-limit");
slideLimit.addEventListener("change", changed);

function setFormat() {
  get("volume").hidden = federal.checked;
  get("short-volume").hidden = !federal.checked;
  get("format-info").hidden = !federal.checked;
  get("format-info").textContent = federal.checked
    ? "Обложка и завершение входят в лимит. Тезисы войдут в заметки PowerPoint."
    : "Выберите объём и проверьте тезисы перед скачиванием.";
  get("generate").firstChild.textContent = deck ? "Обновить слайды " : "Создать презентацию ";
  changed();
}
for (const option of document.querySelectorAll('input[name="format"]')) {
  option.addEventListener("change", setFormat);
}
const tabs = Array.from(document.querySelectorAll("[data-tab]"));
let deck = null;
let snapshot = null;
let index = 0;
let busy = false;
const recentDecks = [];
get("close-history").onclick = () => get("history").close();
get("recent").onclick = () => {
  const list = get("recent-list");
  list.replaceChildren();
  if (!recentDecks.length) list.append(el("p", "Вы ещё не создали презентаций."));
  for (const [i,entry] of recentDecks.entries()) {
    const button = el("button", entry.deck.slides[0].title);
    button.append(el("small", (entry.deck.federal ? "Краткая версия" : "Полная версия") +
      " · Слайдов " + entry.deck.slides.length + (entry.deck.edited ? " · Правка слайда " + entry.deck.edited : " · Сборка") +
      " · Спорных фактов " + entry.deck.audit.unconfirmed.length + (entry.deck===deck ? " · Открыта" : i===0 ? " · Последняя" : " · Версий назад " + i)));
    button.onclick = () => {
      if ((!isCurrent() || !get("pending").hidden) &&
          !confirm("Открыть презентацию из истории и заменить текущие правки?")) return;
      deck = entry.deck;
      snapshot = entry.snapshot;
      source.value = snapshot.source;
      limit.value = snapshot.limit;
      model.checked = snapshot.model;
      federal.checked = snapshot.federal;
      get("standard").checked = !snapshot.federal;
      if (snapshot.federal) slideLimit.value = snapshot.slideLimit;
      setFormat();
      showResult();
      if(deck.edited) showTab("preview");
      showSlide((deck.edited || 1)-1);
      get("history").close();
    };
    list.append(button);
  }
  get("history").showModal();
};

function el(tag, value) {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  return element;
}

function plural(n, forms) {
  const last = n % 10, lastTwo = n % 100;
  return forms[lastTwo >= 11 && lastTwo <= 14 ? 2 : last === 1 ? 0 : last >= 2 && last <= 4 ? 1 : 2];
}

function message(text, error = false) {
  const item = get("message");
  item.textContent = text;
  item.classList.toggle("error", error);
  item.hidden = !text;
}

function currentInput() {
  return {source: source.value.replace(/^\uFEFF/, ""), federal: federal.checked, slideLimit: federal.checked ? Number(slideLimit.value) : null, limit: Number(limit.value), model: model.checked};
}

function isCurrent() {
  const now = currentInput();
  return snapshot && Object.keys(now).every(key => now[key] === snapshot[key]);
}

function updateAvailability() {
  get("counter").textContent = source.value.length.toLocaleString("ru-RU") + " / 60 000";
  get("generate").disabled = busy || !source.value.trim();
  get("demo").disabled = busy;
  get("recent").disabled = busy;
  get("facts-demo").disabled = get("data-demo").disabled = busy;
  federal.disabled = busy;
  slideLimit.disabled = busy;
  get("standard").disabled = busy;
  const enabled = !busy && deck && isCurrent();
  get("result").hidden = !deck || !isCurrent();
  get("examples").hidden = !!source.value.trim();
  const checked = Array.from(get("candidate-list").querySelectorAll("input:checked"),
    input => Number(input.value));
  const pending = deck && checked.join(",") !== deck.selected.join(",");
  get("download").disabled = !enabled || pending;
  for (const id of ["pdf","contrast","send-edit"]) get(id).disabled = !enabled || pending;
  get("command").disabled = busy;
  source.readOnly = busy;
  get("file").disabled = busy;
  model.disabled = busy;
  limit.disabled = busy;
  get("facts-txt").disabled = get("download-audit").disabled = !enabled || pending;
  get("pending").hidden = !pending;
  for (const input of get("candidate-list").querySelectorAll("input")) input.disabled = busy;
  get("apply").disabled = !enabled || get("apply").dataset.over === "true" || !get("candidate-list").querySelector("input:checked");
}

function changed() {
  updateAvailability();
  if (deck && !isCurrent()) message("Параметры изменились. Соберите презентацию заново.");
  else if (!busy) message(deck?.warning || "");
}

function showTab(name) {
  for (const tab of tabs) {
    const active = name === tab.dataset.tab;
    tab.setAttribute("aria-pressed", active);
    get(tab.dataset.tab).hidden = !active;
  }
}
tabs.forEach(tab => tab.addEventListener("click", () => showTab(tab.dataset.tab)));

function showSlide(position) {
  index = position;
  const data = deck.slides[index];
  get("note-title").textContent = "Тезисы выступления · " + duration(data.seconds);
  get("speaker").hidden = !data.notes;
  get("speech").replaceChildren(...(data.notes || []).map(line => el("p", line)));
  const alert = get("fact-alert");
  alert.hidden = !data.flags.length;
  alert.textContent = "Не подтверждено · " + data.flags.map(f => f.value).join(", ");
  const slide = get("slide");
  slide.className = "slide " + data.type + (data.full ? " full" : "");
  slide.replaceChildren(el("h3", data.title));
  if (data.visual) {
    const {rows, kind} = data.visual;
    const table = el("table");
    table.className = "metrics " + kind;
    const max = Math.max(...rows.map(row => row.value));
    if (kind === "table") {
      const header = el("tr");
      header.append(el("th", "Показатель"), el("th", "Значение"));
      table.append(header);
    }
    for (const [i,row] of rows.entries()) {
      const tr = el("tr");
      if(data.flags.some(f=>f.row===i+1)) tr.className="flagged";
      tr.append(el("td", row.label));
      if (kind === "chart") {
        const cell = el("td");
        const bar = el("progress");
        bar.max = max;
        bar.value = row.value;
        bar.setAttribute("aria-label", row.label);
        cell.append(bar);
        tr.append(cell);
      }
      tr.append(el("td", row.display));
      table.append(tr);
    }
    slide.append(table);
  } else if (data.bullets.length) {
    const list = el("ul");
    for (const bullet of data.bullets) {
      const row = el("li");
      const icon = el("img");
      icon.src = "/check.svg";
      icon.alt = "";
      const phrase = el("span");
      const numbers = /[+−-]?\d+(?:[ \u00a0\u202f]\d{3}(?!\d))*(?:[.,:/–—-]\d+)*(?:[ \u00a0\u202f]*[%‰])?/gu;
      const points = Array.from(bullet);
      const spans = data.flags.filter(f=>f.field===list.childElementCount+1);
      const appendNormal = part => {
        let start = 0;
        for (const match of part.matchAll(numbers)) {
          phrase.append(part.slice(start, match.index), el("span",match[0]));
          start=match.index+match[0].length;
        }
        phrase.append(part.slice(start));
      };
      let at = 0;
      for(const f of spans) {
        appendNormal(points.slice(at,f.span[0]).join(""));
        const mark=el("mark",f.value);
        mark.title="Не подтверждено по докладу";
        phrase.append(mark);
        at=f.span[1];
      }
      appendNormal(points.slice(at).join(""));
      row.append(icon, phrase);
      list.append(row);
    }
    slide.append(list);
  }
  get("position").textContent = "Слайд " + (index + 1) + " из " + deck.slides.length;
  get("previous").disabled = index === 0;
  get("next").disabled = index === deck.slides.length - 1;

}

function selectionCount() {
  const count = get("candidate-list").querySelectorAll("input:checked").length;
  let label = "Выбрано " + count + " из " + deck.candidates.length;
  let over = false;
  if (deck.federal) {
    const checked = Array.from(get("candidate-list").querySelectorAll("input:checked"),
      input => deck.candidates[Number(input.value) - 1]);
    let bodyCount = 0;
    let previous = null;
    let slots = 0;
    for (const item of checked) {
      if (item.section !== previous || !slots || item.full) {
        bodyCount++;
        slots = item.full ? 0 : 1;
      } else {
        slots--;
      }
      previous = item.section;
    }
    label += " · Слайдов " + (bodyCount + 2) + " из " + deck.slideLimit;
    over = bodyCount + 2 > deck.slideLimit;
    if (over) label += ". Снимите часть отметок.";
  }
  get("apply").dataset.over = String(over || count>140);
  if(count>140) label+=" · Максимум 140 тезисов";
  get("selection-count").textContent = label;
  updateAvailability();
}

function sourceLink(row, label) {
  const audit = deck.audit;
  const locate = el("button", label);
  locate.className = "link";
  locate.type = "button";
  locate.addEventListener("click", () => {
    if (!isCurrent()) return message("Сначала пересоберите презентацию после изменения текста.");
    const text = Array.from(audit.normalizedSource);
    const start = text.slice(0, row.start).join("").length + Number(source.value.startsWith("\uFEFF"));
    source.focus();
    source.scrollIntoView({block:"center"});
    source.setSelectionRange(start, start + row.number.length);
    const mirror = source.cloneNode(false);
    mirror.removeAttribute("id");
    mirror.value = source.value.slice(0, start);
    mirror.className = "scroll-meter";
    source.after(mirror);
    const lineHeight = parseFloat(getComputedStyle(source).lineHeight);
    source.scrollTop = Math.max(0, mirror.scrollHeight - 4 * lineHeight);
    mirror.remove();
  });
  return locate;
}

function renderConflicts(list, groups) {
  for (const group of groups) {
    const card = el("section");
    card.className = "conflict";
    card.append(el("b", group.label));
    const links = el("div");
    for (const row of group.entries) {
      const link = sourceLink(row, row.number + " · строка " + row.line);
      link.title = row.quote;
      links.append(link);
    }
    card.append(links);
    list.append(card);
  }
}

function showResult() {
  get("examples").hidden = true;
  get("result").hidden = false;
  const {slides, audit} = deck;
  get("timing").textContent = "Выступление ≈ " + duration(deck.seconds) + " при темпе 115 слов/мин";
  get("edit-status").textContent = "";
  get("command").value = "";
  get("result-title").textContent = slides[0].title;
  const n = audit.facts.length, bad = audit.unconfirmed.length;
  const s = slides.length;
  const count = audit.conflicts.length;
  get("review-status").classList.toggle("conflicted", bad + count > 0);
  get("conflict-hint").hidden = !count;
  get("verified-text").textContent = bad ? "Не подтверждено · " + bad + " из " + n : count
    ? count + " " + plural(count, ["расхождение", "расхождения", "расхождений"]) + " в докладе"
    : n ? "Подтверждено фактов · " + n : "Нет фактов для сверки";
  get("summary").replaceChildren(
    el("span", s + " " + plural(s, ["слайд", "слайда", "слайдов"])),
    el("span", deck.elapsed.toLocaleString("ru-RU") + " с"),
    el("span", "Шаблон Минобра")
  );

  showSlide(0);

  const auditList = get("audit-list");
  auditList.replaceChildren();
  auditList.scrollTop = 0;
  renderConflicts(auditList, audit.conflicts);
  auditList.append(el("h3", "Подтверждено · " + (n-bad) + " из " + n));
  auditList.append(el("p","Числа, даты и распознанные фамилии сверяются с исходным фрагментом доклада. Каждое повторение проверяется отдельно."));
  for (const row of [...audit.unconfirmed,...audit.facts.filter(f => f.confirmed)]) {
    const outer = el("details");
    outer.className = "audit-row" + (row.confirmed ? "" : " problem");
    outer.open = !row.confirmed;
    const label = el("summary", row.kind + " · " + row.value + " · слайд " + row.slide + " · " + row.status);
    outer.append(label,el("p","На слайде — " + row.slideText),el("p","В докладе — " + row.quote));
    const locate = sourceLink({...row,number:row.expected || row.quote},"Строка " + row.line + " в докладе");
    const go = el("button","К слайду " + row.slide);
    go.className = "link";
    go.type = "button";
    go.onclick = () => {showTab("preview"); showSlide(row.slide-1); get("command").focus();};
    outer.append(locate,document.createTextNode(" · "),go);
    auditList.append(outer);
  }
  const candidates = get("candidate-list");
  candidates.replaceChildren();
  const picks = new Set(deck.selected);
  for (const item of deck.candidates) {
    const label = el("label");
    label.className = "candidate";
    const input = el("input");
    input.type = "checkbox";
    input.value = item.id;
    input.checked = picks.has(item.id);
    input.addEventListener("change", selectionCount);
    const text = el("span");
    text.append(el("small", item.heading + " · строка " + item.line), document.createTextNode(item.text));
    label.append(input, text);
    candidates.append(label);
  }
  selectionCount();
  showTab(count || bad ? "audit" : "preview");
}

async function generate(selected) {
  if (busy) return;
  if (deck?.edited && isCurrent() && !confirm("Собрать заново из доклада? Точечные правки останутся в предыдущей версии в истории.")) return;
  const values = currentInput();
  busy = true;
  get("generate").firstChild.textContent = "Сборка презентации… ";
  message("Формирую слайды и проверяю факты по исходному тексту.");
  updateAvailability();
  try {
    const response = await fetch("/api/generate", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({...values, selected})
    });
    if (response.status === 401) return location.reload();
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    snapshot = values;
    deck = data;
    recentDecks.unshift({deck, snapshot});
    recentDecks.length = Math.min(5, recentDecks.length);
    showResult();
    const warnings = [];
    if (!isCurrent()) warnings.push("Исходник изменился во время сборки. Соберите презентацию заново.");
    if (deck.warning) warnings.push(deck.warning);
    if (deck.omittedLongLines.length) {
      const lines = deck.omittedLongLines.slice(0, 15).join(", ");
      const more = deck.omittedLongLines.length > 15 ? " и др." : ".";
      warnings.push("Слишком длинные фрагменты пропущены в строках " + lines + more);
    }
    message(warnings.join(" "));
  } catch (error) {
    message(error.message || "Не удалось связаться с локальным приложением.", true);
  } finally {
    busy = false;
    get("generate").firstChild.textContent = deck ? "Обновить слайды " : "Создать презентацию ";
    updateAvailability();
  }
}

function download(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = el("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}

get("download").addEventListener("click", () => {
  const data = Uint8Array.from(atob(deck.pptx), c => c.charCodeAt(0));
  download(new Blob([data], {type: "application/vnd.openxmlformats-officedocument.presentationml.presentation"}),
    deck.federal ? "Минобр — краткая презентация.pptx" : "Презентация Минобр.pptx");
});
get("download-audit").addEventListener("click", () => {
  download(new Blob([JSON.stringify(deck.audit, null, 2)], {type:"application/json"}), "Сверка фактов.json");
});
get("apply").addEventListener("click", () => {
  const selected = Array.from(get("candidate-list").querySelectorAll("input:checked"), el => Number(el.value));
  generate(selected);
});
get("previous").addEventListener("click", () => showSlide(index - 1));
get("next").addEventListener("click", () => showSlide(index + 1));
get("form").addEventListener("submit", event => {
  event.preventDefault();
  generate();
});
get("demo").addEventListener("click", () => loadExample("/demo.txt"));
get("facts-demo").addEventListener("click", () => loadExample("/facts.txt"));
get("data-demo").addEventListener("click", () => loadExample("/data.txt"));
async function loadExample(path) {
  try {
    const response = await fetch(path);
    if (!response.ok) throw new Error();
    source.value = await response.text();
    changed();
    await generate();
  } catch {
    message("Учебный пример недоступен.", true);
  }
}
get("file").addEventListener("change", async event => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 240004) throw new Error("Файл слишком большой.");
    const value = new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
    if (value.length > 60000) throw new Error("Файл превышает 60 000 символов.");
    source.value = value;
    changed();
  } catch (error) {
    message(error instanceof TypeError ? "Сохраните файл TXT в кодировке UTF-8." : error.message, true);
  } finally {
    event.target.value = "";
  }
});
source.addEventListener("input", changed);
limit.addEventListener("change", changed);
model.addEventListener("change", changed);
const channel = new BroadcastChannel("minobr-accounts");
function leaveWorkspace() {
  recentDecks.length = 0;
  deck = snapshot = null;
  source.value = "";
  document.body.replaceChildren();
  location.replace("/");
}
channel.onmessage = leaveWorkspace;
get("logout").addEventListener("click", async () => {
  try {
    const response = await fetch("/api/logout", {
      method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"
    });
    if (!response.ok) throw new Error();
    channel.postMessage("logout");
    leaveWorkspace();
  } catch {
    message("Не удалось выйти. Проверьте запуск приложения и повторите попытку.", true);
  }
});
async function checkAccount() {
  const response = await fetch("/api/config");
  if (response.status === 401) return leaveWorkspace();
  if (!response.ok) throw new Error();
  const config = await response.json();
  const username = get("username");
  if (username.textContent && username.textContent !== config.login) return leaveWorkspace();
  username.textContent = config.login;
  get("avatar").textContent = config.login.slice(0, 2).toUpperCase();
  get("model-option").hidden = !config.model;
  get("model-option").lastChild.textContent = " " + config.model;
}
function refreshAccount() {
  checkAccount().catch(() => message("Не удалось связаться с приложением.", true));
}
window.addEventListener("pageshow", refreshAccount);
window.addEventListener("focus", refreshAccount);
setInterval(refreshAccount, 30000);
updateAvailability();

function duration(seconds) {
  return Math.floor(seconds/60) + " мин " + String(seconds%60).padStart(2,"0") + " с";
}

get("contrast").onclick = () => {
  const list = get("contrast-items");
  list.replaceChildren();
  for (const row of deck.audit.accessibility) {
    const item = el("details");
    item.append(el("summary", "Слайд " + row.slide + " · " + row.minPt + " пт · " +
      row.minRatio + ":1 · " + (row.ok ? "AA" : "Проверить")));
    for (const [fg,bg,size,value] of row.pairs) {
      item.append(el("p", "#" + fg + " / #" + bg + " · " + size + " пт · " + value + ":1"));
    }
    list.append(item);
  }
  get("contrast-dialog").showModal();
};

async function runAction(action, params) {
  if (busy || !isCurrent()) return;
  busy = true;
  updateAvailability();
  const status = get("edit-status");
  status.textContent = action === "export" ? "Готовим два PDF…" : "Проверяем правку…";
  try {
    const res = await fetch("/api/" + action, {
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({deck, ...params})
    });
    if (res.status === 401) return leaveWorkspace();
    if (!res.ok) throw new Error((await res.json()).error);
    if (action === "export") {
      download(await res.blob(), "Материалы.zip");
      status.textContent = "Презентация и одностраничные тезисы готовы.";
      return;
    }
    deck = await res.json();
    source.value = deck.audit.normalizedSource;
    snapshot = currentInput();
    recentDecks.unshift({deck,snapshot});
    recentDecks.length = Math.min(5,recentDecks.length);
    showResult();
    showSlide(deck.edited - 1);
    showTab("preview");
    message(deck.warning);
    status.textContent = "Обновлён слайд " + deck.edited + ". Предыдущая версия доступна в истории.";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    busy = false;
    updateAvailability();
  }
}
get("command-form").onsubmit = event => {
  event.preventDefault();
  const command = get("command").value;
  if (!get("send-edit").disabled) runAction("edit",{command});
};
get("pdf").onclick = () => runAction("export",{});
document.addEventListener("keydown",event => {
  if (event.target.id==="command") return;
  if (event.altKey && event.key === "Enter" && !document.querySelector("dialog[open]")) {
    event.preventDefault();
    get("generate").click();
  }
  if (get("result").hidden || get("preview").hidden || document.querySelector("dialog[open]")) return;
  if (event.target.matches("input,textarea,select") || event.ctrlKey || event.altKey || event.metaKey) return;
  if (event.key === "ArrowRight") get("next").click();
  if (event.key === "ArrowLeft") get("previous").click();
});

get("facts-txt").onclick = () => {
  const a = deck.audit;
  const lines = ["Сверка с исходным докладом",deck.slides[0].title,
    "Всего фактов — " + a.facts.length + ". Не подтверждено — " + a.unconfirmed.length,
    "SHA-256 PPTX  " + a.pptxSha256,"SHA-256 доклада  " + a.sourceSha256];
  for (const f of [...a.unconfirmed,...a.facts.filter(x=>x.confirmed)]) {
    lines.push("",f.status+" · слайд "+f.slide+" · "+f.kind+" — "+f.value,
      "На слайде — "+f.slideText,"Строка "+f.line+" доклада — "+f.quote);
  }
  for(const g of a.conflicts) lines.push("","Возможное расхождение в докладе",...g.entries.map(e=>e.line+" — "+e.quote));
  download(new Blob(["\uFEFF"+lines.join("\r\n")],{type:"text/plain;charset=utf-8"}),"Сверка фактов.txt");
};
