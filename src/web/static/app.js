import { exportData } from "./export.js";
const $ = (id) => document.getElementById(id);
const types = {
  id: "ID",
  name: "ФИО",
  email: "Email",
  phone: "Телефон",
  city: "Город",
  integer: "Целое число",
  category: "Категория",
  date: "Дата",
  text: "Текст (шаблон)",
  catalog: "Справочник",
};
const actions = {
  hash: "Хеширование",
  mask: "Скрыть",
  replace: "Замена",
  keep: "Оставить",
};
const defaults = () =>
  ["id", "name", "email", "city", "integer"].map((type, i) => ({
    type,
    name: ["id", "full_name", "email", "city", "age"][i],
    low: 18,
    high: 65,
  }));
let aiPrompt = "",
  cols = defaults(),
  mask = false,
  file = null,
  result = null,
  timer,
  version = 0,
  config = {};
function node(tag, text) {
  let e = document.createElement(tag);
  if (text != null) e.textContent = text;
  return e;
}
function notify(text) {
  $("notice").textContent = text;
  $("notice").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($("notice").hidden = true), 5000);
}
async function api(url, data, blob = false) {
  let r = await fetch(url, {
    headers: {
      "X-App": "synth",
      ...(typeof data === "string"
        ? { "Content-Type": "application/json" }
        : {}),
    },
    method: data ? "POST" : "GET",
    body: data,
  });
  if (!r.ok) {
    let msg = await r.json().catch(() => ({}));
    throw Error(
      typeof msg.detail === "string"
        ? msg.detail
        : "Проверьте данные и доступ к серверу",
    );
  }
  return blob ? r.blob() : r.json();
}
function payload(values) {
  let d = new FormData();
  for (let k in values) d.append(k, values[k]);
  return d;
}
function ask(title, hint, field, action, lock = false) {
  $("question").textContent = title;
  $("hint").textContent = hint;
  $("error").textContent = "";
  $("answer").replaceChildren(field);
  $("cancel").hidden = lock;
  field.style.margin = "16px 0";
  $("modal").oncancel = (e) => {
    if (lock || $("ok").disabled) e.preventDefault();
  };
  $("form").onsubmit = async (e) => {
    e.preventDefault();
    $("cancel").disabled = $("ok").disabled = true;
    $("ok").textContent = "Обработка…";
    try {
      await action(field.value);
      $("modal").close();
    } catch (err) {
      $("error").textContent = err.message;
    } finally {
      $("cancel").disabled = $("ok").disabled = false;
      $("ok").textContent = "Продолжить";
    }
  };
  $("modal").showModal();
}
$("cancel").onclick = () => $("modal").close();
function select(values, value, fn) {
  let el = node("select");
  for (let k in values) el.add(new Option(values[k], k));
  el.value = value;
  el.onchange = () => fn(el.value);
  return el;
}
function showReport(report) {
  const rows = report.map(({ name, before, after }) => {
    const metric = (key, suffix = "") => {
      const label = (v) => (v == null ? "—" : v + suffix);
      return (before ? label(before[key]) + " → " : "") + label(after[key]);
    };
    return [
      name,
      metric("missing"),
      metric("distinct"),
      metric("top_percent", "%"),
    ];
  });
  table(
    "metrics",
    ["Столбец", "Пропуски", "Уникальные значения", "Самое частое"],
    rows,
    rows.length,
  );
  $("quality").hidden = false;
}

function table(target, names, data, limit = 20) {
  let t = node("table");
  for (let [i, row] of [names, ...data.slice(0, limit)].entries()) {
    let tr = t.insertRow();
    for (let x of row) tr.append(node(i ? "td" : "th", x));
  }
  $(target).replaceChildren(t);
}
function clear() {
  version++;
  result = null;
  $("downloads").hidden = true;
  $("summary").textContent = "";
  $("quality").hidden = true;
  $("metrics").replaceChildren();
  showCoverage();
  $("stats").textContent = "";
  $("table").replaceChildren();
  $("preview").textContent = "Предпросмотр";
}
function input(c, key, def, number = false) {
  let el = node("input");
  el.value = c[key] ?? def;
  el.type = number ? "number" : "text";
  el.title = {
    low: "Минимум",
    high: "Максимум",
    choices: "Значения через запятую",
    name: "Название",
  }[key];
  el.oninput = () => {
    c[key] = number ? el.valueAsNumber : el.value;
    clear();
  };
  return el;
}
function catalogs() {
  return cols.filter((c) => c.type === "catalog");
}

function showCoverage() {
  const fields = catalogs();
  $("catalogBox").hidden = mask || !fields.length;
  if (mask || !fields.length) return;
  const count = fields[0].examples?.length || 0;
  const valid = count && fields.every((c) => c.examples?.length === count);
  $("extend").hidden = !valid || count >= 256 || !config.ai;
  $("coverage").textContent = !valid
    ? "Заполните все справочники. Количество значений должно совпадать."
    : "Записей в справочнике — " +
      count +
      ". " +
      ($("rows").valueAsNumber > count
        ? "После перемешивания записи будут повторяться. "
        : "") +
      (aiPrompt ? "Проверьте факты, предложенные моделью." : "");
}

function editCatalog(c) {
  const field = node("textarea");
  field.rows = 10;
  field.value = (c.examples || []).join("\n");
  ask(
    c.name || "Справочник",
    "По одному значению в строке, до 256 строк. Порядок задаёт связь с другими справочниками.",
    field,
    (value) => {
      const items = value
        .trim()
        .split("\n")
        .map((x) => x.trim());
      if (items.length > 256 || items.some((x) => !x || x.length > 200))
        throw Error("Допустимо от 1 до 256 непустых строк по 200 символов.");
      c.examples = items;
      render();
    },
  );
}

$("extend").onclick = () => {
  const fields = catalogs();
  const records = fields[0].examples.map((_, i) =>
    fields.map((c) => c.examples[i]),
  );
  const field = node("textarea");
  field.rows = 4;
  field.value = aiPrompt;
  field.placeholder = "Опишите, какие записи добавить";
  field.minLength = 3;
  field.maxLength = 1500;
  field.required = true;
  ask(
    "Дополнить справочник",
    "В Cloud.ru уйдут описание, названия и все значения связанных справочников. Не отправляйте персональные данные.",
    field,
    async (prompt) => {
      const added = await api(
        "/api/ai/extend",
        JSON.stringify({
          prompt,
          fields: fields.map((c) => c.name),
          records,
        }),
      );
      fields.forEach((c, i) => c.examples.push(...added.map((row) => row[i])));
      aiPrompt = prompt;
      render();
      notify("Добавлено записей — " + added.length);
      await run(true);
    },
  );
};

function render() {
  clear();
  $("fields").replaceChildren();
  $("count").textContent = cols.length;
  cols.forEach((c, i) => {
    let r = node("div");
    r.className = "row";
    let name = input(c, "name", "");
    name.disabled = mask;
    let param = node("span", "—");
    param.className = "muted";
    if (mask)
      param = select(actions, c.action, (v) => {
        c.action = v;
        clear();
      });
    else if (c.type === "catalog") {
      param = node(
        "button",
        c.examples?.length
          ? c.examples.length + " · " + c.examples[0]
          : "Заполнить",
      );
      param.className = "catalog";
      param.title = "Изменить значения";
      param.onclick = () => editCatalog(c);
    } else if (c.type === "integer") {
      param = node("div");
      param.className = "line";
      param.append(input(c, "low", 0, true), "–", input(c, "high", 100, true));
    } else if (c.type === "category") param = input(c, "choices", "A, B, C");
    else
      param.textContent =
        {
          name: "Россия",
          city: "Россия",
          id: "С 1",
          email: "example.org",
          date: "1970–2024",
          phone: "+7 000",
        }[c.type] || "—";
    let del = node("button", "×");
    del.className = "del";
    del.title = "Удалить";
    del.disabled = cols.length === 1;
    del.style.visibility = mask ? "hidden" : "visible";
    del.onclick = () => {
      cols.splice(i, 1);
      render();
    };
    r.append(
      node("small", String(i + 1).padStart(2, "0")),
      name,
      select(
        mask
          ? Object.fromEntries(
              Object.entries(types).filter(([k]) => k !== "catalog"),
            )
          : types,
        c.type,
        (v) => {
          c.type = v;
          render();
        },
      ),
      param,
      del,
    );
    $("fields").append(r);
  });
}
function mode(m) {
  $("original").replaceChildren();
  aiPrompt = "";
  mask = m;
  cols = m ? [] : defaults();
  file = null;
  $("upload").value = "";
  $("before").hidden = true;
  $("info").textContent = "CSV или XLSX до 10 МБ";
  for (let id of ["settings", "add", "ai", "import"]) $(id).hidden = m;
  $("filebox").hidden = $("warning").hidden = !m;
  $("anon").classList.toggle("on", m);
  $("gen").classList.toggle("on", !m);
  $("title").textContent = m ? "Обезличивание" : "Генератор данных";
  $("subtitle").textContent = m
    ? "Загрузите файл и выберите способ обработки каждого столбца."
    : "Настройте столбцы и создайте набор тестовых данных.";
  $("option").textContent = m ? "Правило" : "Параметры";
  $("run").textContent = m ? "Обработать →" : "Сгенерировать →";
  render();
}
$("gen").onclick = () => mode(false);
$("anon").onclick = () => mode(true);
$("add").onclick = () => {
  cols.push({ name: "field_" + (cols.length + 1), type: "text" });
  render();
};
$("rows").oninput = $("seed").oninput = clear;
$("import").onclick = () => {
  $("filebox").hidden = false;
  $("upload").click();
};
$("upload").onchange = async () => {
  $("original").replaceChildren();
  let f = $("upload").files[0];
  if (!f) return;
  file = null;
  clear();
  $("before").hidden = true;
  $("info").textContent = "Чтение…";
  let v = version;
  try {
    if (f.size > 1e7) throw Error("Файл больше 10 МБ");
    let data = await api("/api/analyze", payload({ file: f }));
    if (v !== version) return;
    file = f;
    aiPrompt = "";
    cols = data.columns;
    $("info").textContent = data.count + " строк";
    $("before").hidden = false;
    table(
      "original",
      cols.map((c) => c.name),
      data.sample,
    );
    render();
  } catch (e) {
    $("info").textContent = e.message;
  }
};
function plan() {
  return {
    columns: cols,
    rows: mask ? 1 : $("rows").valueAsNumber,
    seed: mask ? 0 : $("seed").valueAsNumber,
  };
}
async function run(sample = false) {
  if (mask && !file) return notify("Загрузите файл");
  const fields = catalogs();
  if (
    fields.some(
      (c) =>
        !c.examples?.length || c.examples.length !== fields[0].examples?.length,
    )
  )
    return notify("Заполните все справочники одинаковым числом значений");
  clear();
  let v = version,
    p = plan();
  if (sample) p.rows = Math.min(5, p.rows);
  let d = payload({ plan: JSON.stringify(p), with_report: !sample });
  if (mask) d.append("file", file);
  $("run").disabled = true;
  $("stats").textContent = "Обработка…";
  try {
    const response = await api("/api/run", d);
    const data = sample ? response : response.rows;
    if (v !== version) return;
    let names = cols.map((c) => c.name);
    table("table", names, data);
    $("stats").textContent = "";
    if (sample) {
      $("summary").textContent = "Пример · " + data.length;
      return;
    }
    showReport(response.report);
    result = { names, data };
    $("downloads").hidden = false;
    $("preview").textContent = "Результат";
    $("summary").textContent =
      "Первые " + Math.min(20, data.length) + " из " + data.length;
    $("stats").textContent =
      "Строк: " +
      data.length +
      " · Пропусков: " +
      data.reduce((n, r) => n + r.filter((x) => x === "").length, 0);
    $("history").prepend(
      node(
        "li",
        new Date().toLocaleTimeString() +
          " · " +
          $("title").textContent +
          " · " +
          data.length +
          " строк · Готово",
      ),
    );
    $("preview").scrollIntoView({ behavior: "smooth", block: "center" });
  } catch (e) {
    $("stats").textContent = e.message;
  } finally {
    $("run").disabled = false;
  }
}
$("run").onclick = () => run();
$("download").onclick = async () => {
  let { names, data } = result,
    fmt = $("format").value.toLowerCase(),
    blob;
  $("download").disabled = true;
  try {
    blob = await exportData(fmt, names, data, api);
    let a = node("a");
    a.href = URL.createObjectURL(blob);
    a.download = "dataset." + fmt;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  } catch (e) {
    notify(e.message);
  } finally {
    $("download").disabled = false;
  }
};
const templates = () => JSON.parse(localStorage.getItem("schemas-v1") || "[]");
$("save").onclick = () =>
  ask(
    "Сохранить шаблон",
    "Схема, справочники и параметры останутся в этом браузере. Строки файла не сохраняются.",
    node("input"),
    (name) => {
      if (!name.trim() || !cols.length)
        throw Error("Введите имя и задайте столбцы");
      localStorage.setItem(
        "schemas-v1",
        JSON.stringify([
          ...templates().filter((t) => t.name !== name),
          { name, mask, ...plan() },
        ]),
      );
    },
  );
$("load").onclick = () => {
  let list = templates().filter((t) => t.mask === mask);
  if (!list.length) return notify("Нет шаблонов для этого режима");
  ask(
    "Шаблоны",
    "Выберите сохранённую схему",
    select(
      list.map((t) => t.name),
      0,
      () => {},
    ),
    (i) => {
      let t = list[i];
      if (
        mask &&
        JSON.stringify(cols.map((c) => c.name)) !==
          JSON.stringify(t.columns.map((c) => c.name))
      )
        throw Error("Нужен файл с такими же столбцами");
      aiPrompt = "";
      cols = t.columns;
      if (!mask) {
        $("rows").value = t.rows;
        $("seed").value = t.seed;
      }
      render();
    },
  );
};
$("ai").onclick = () => {
  if (!config.ai)
    return notify("Для ИИ задайте GIGACHAT_API_KEY и перезапустите сервер");
  let field = node("textarea");
  field.minLength = 3;
  field.maxLength = 1500;
  field.required = true;
  field.placeholder = "10 героев Dota 2 с именем и основным атрибутом";
  ask(
    "Схема и примеры с GigaChat",
    "В GigaChat отправится только описание. Не вводите персональные данные.",
    field,
    async (prompt) => {
      let p = await api("/api/ai", payload({ prompt }));
      aiPrompt = prompt;
      cols = p.columns;
      $("filebox").hidden = true;
      $("original").replaceChildren();
      $("upload").value = "";
      file = null;
      $("rows").value = p.rows;
      render();
      await run(true);
    },
  );
};
async function start() {
  config = await api("/api/config");
  render();
  await run(true);
}
start().catch(() => {
  let field = node("input");
  field.type = "password";
  ask(
    "Вход",
    "Введите пароль приложения",
    field,
    async (password) => {
      await api("/login", payload({ password }));
      await start();
    },
    true,
  );
});
