import React, { useState, useEffect } from "react";
import {
  TextInput,
  NativeSelect,
  Button,
  Modal,
  Textarea,
  NumberInput,
} from "@mantine/core";
import {
  Hash,
  UserRound,
  AtSign,
  MapPin,
  Binary,
  CalendarDays,
  Tags,
  BookOpen,
  Type,
  Phone,
  Network,
  Trash2,
  Plus,
  ChevronRight,
  Sparkles,
} from "lucide-react";
import { ErrorBox, api, kinds } from "./common";
export const types = {
  inn: ["ИНН", Hash, "Тестовый код"],
  snils: ["СНИЛС", Hash, "Тестовый код"],
  passport: ["Паспорт РФ", BookOpen, "Тестовый код"],
  card: ["Банковская карта", Hash, "Тестовый код"],
  id: ["ID", Hash, "С 1"],
  name: ["ФИО", UserRound, "Россия"],
  email: ["Email", AtSign, "example.org"],
  phone: ["Телефон", Phone, "+7 000"],
  city: ["Город", MapPin, "Россия"],
  integer: ["Целое число", Binary],
  date: ["Дата", CalendarDays, "1970–2024"],
  category: ["Категория", Tags],
  catalog: ["Справочник", BookOpen],
  lookup: ["Зависимое поле", Network],
  text: ["Текст (шаблон)", Type, "Значение …"],
};
export const actions = [
  { value: "replace", label: "Замена" },
  { value: "mask", label: "Маскирование" },
  { value: "hash", label: "Хеширование" },
  { value: "partial", label: "Частичная маска" },
  { value: "token", label: "Токенизация" },
  { value: "suppress", label: "Очистка" },
  { value: "bucket", label: "Интервалы" },
  { value: "year", label: "Только год" },
  { value: "shuffle", label: "Перемешивание" },
  { value: "keep", label: "Оставить" },
];
function Editor({ col, cols, save, max, close }) {
  const lookup = col.type === "lookup";
  const parents = cols.filter(
    (c) => c !== col && ["category", "catalog", "lookup"].includes(c.type),
  );
  const [parent, choose] = useState(col.depends_on || parents[0]?.name || ""),
    [text, setText] = useState(
      lookup
        ? Object.entries(col.mapping || {})
            .map(([k, v]) => [k, ...v].join(" | "))
            .join("\n")
        : (col.examples || []).join("\n"),
    ),
    [error, fail] = useState(""),
    [dicts, setDicts] = useState([]);
  useEffect(() => {
    if (!lookup)
      api("/api/dictionaries")
        .then(setDicts)
        .catch((e) => fail(e.message));
  }, []);
  const source = parents.find((c) => c.name === parent);
  const keys =
    source?.type === "category"
      ? (source.choices ?? "A, B, C")
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean)
      : source?.type === "catalog"
        ? source.examples || []
        : Object.values(source?.mapping || {}).flat();
  function submit(e) {
    e.preventDefault();
    const values = text
      .trim()
      .split("\n")
      .map((x) => x.trim());
    if (
      values.length > max ||
      values.some((x) => !x || (!lookup && x.length > 200))
    )
      return fail("Допустимо до " + max + " непустых строк по 200 символов.");
    if (lookup) {
      const pairs = values.map((line) => line.split("|").map((x) => x.trim()));
      if (
        !parent ||
        pairs.some(
          (row) => row.length < 2 || row.some((x) => !x || x.length > 200),
        ) ||
        new Set(pairs.map((r) => r[0])).size !== pairs.length
      )
        return fail(
          "Укажите источник и по одному правилу с вариантами на каждый ключ.",
        );
      const mapping = Object.fromEntries(pairs.map(([k, ...v]) => [k, v]));
      const missing = keys.find((k) => !Object.hasOwn(mapping, k));
      if (missing) return fail("Добавьте правило для «" + missing + "».");
      save({ depends_on: parent, mapping });
    } else save({ examples: values });
    close();
  }
  return (
    <Modal opened onClose={close} title={col.name || "Настройка столбца"}>
      <form onSubmit={submit}>
        {lookup ? (
          <>
            <NativeSelect
              label="От какого столбца зависит значение?"
              value={parent}
              onChange={(e) => choose(e.target.value)}
              data={parents.map((c) => c.name)}
            />
            <p>
              {source
                ? "Возможные ключи — " +
                  [...new Set(keys)].slice(0, 12).join(", ")
                : "Сначала создайте категорию или справочник."}
            </p>
          </>
        ) : (
          dicts.length > 0 && (
            <NativeSelect
              label="Вставить справочник"
              onChange={(e) => {
                if (e.target.value !== "")
                  setText(dicts[e.target.value].values.join("\n"));
              }}
              data={[
                { value: "", label: "Выберите список" },
                ...dicts.map((d, i) => ({
                  value: String(i),
                  label: kinds[d.kind] + " · " + d.locale,
                })),
              ]}
            />
          )
        )}
        <Textarea
          minRows={8}
          label={
            lookup
              ? "Ключ | вариант 1 | вариант 2"
              : "По одному значению в строке"
          }
          description={
            lookup
              ? "По одному правилу на строку. Пример — Россия | Москва | Казань"
              : "До " +
                max +
                " значений. Одинаковые номера строк связывают столбцы."
          }
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <ErrorBox message={error} />
        <Button type="submit" className="primary">
          Применить
        </Button>
      </form>
    </Modal>
  );
}
export const geo = [
  { name: "Страна", type: "category", choices: "Россия, Беларусь" },
  {
    name: "Город",
    type: "lookup",
    depends_on: "Страна",
    mapping: { Россия: ["Москва", "Казань"], Беларусь: ["Минск", "Брест"] },
  },
  {
    name: "Адрес",
    type: "lookup",
    depends_on: "Город",
    mapping: {
      Москва: ["Арбат, 8", "Тверская, 15"],
      Казань: ["Баумана, 12", "Кремлёвская, 9"],
      Минск: ["проспект Независимости, 18", "Немига, 3"],
      Брест: ["Советская, 12", "Московская, 7"],
    },
  },
];
export default function Fields({ cols, change, mask, config, batch, rows }) {
  const [edit, setEdit] = useState(null);
  function addGeo() {
    const pos = cols.findIndex(
      (c) =>
        c.type === "city" && ["city", "город"].includes(c.name.toLowerCase()),
    );
    if (pos < 0) return change([...cols, ...geo]);
    const city = cols[pos].name;
    change([
      ...cols.slice(0, pos),
      geo[0],
      { ...geo[1], name: city },
      { ...geo[2], depends_on: city },
      ...cols.slice(pos + 1),
    ]);
  }
  function update(i, values) {
    const old = cols[i];
    change(
      cols.map((c, j) =>
        i === j
          ? { ...c, ...values }
          : values.name !== undefined &&
              c.type === "lookup" &&
              c.depends_on === old.name
            ? { ...c, depends_on: values.name }
            : c,
      ),
    );
  }
  const cats = cols.filter((c) => c.type === "catalog"),
    count = cats[0]?.examples?.length || 0,
    valid = count > 0 && cats.every((c) => c.examples?.length === count);
  return (
    <>
      <div className="field labels">
        <span>№</span>
        <span>Название</span>
        <span>Тип данных</span>
        <span>{mask ? "Правило" : "Параметры"}</span>
      </div>
      {cols.map((c, i) => {
        const [, Icon, hint] = types[c.type];
        const set = (values) => update(i, values);
        return (
          <div key={i} className="field">
            <span className="index">{String(i + 1).padStart(2, "0")}</span>
            <TextInput
              aria-label={"Название " + (i + 1)}
              value={c.name}
              readOnly={mask}
              onChange={(e) => set({ name: e.target.value })}
            />
            <NativeSelect
              aria-label={"Тип " + (i + 1)}
              value={c.type}
              leftSection={<Icon size={16} className={"icon " + c.type} />}
              data={Object.entries(types)
                .filter(([k]) => !mask || !["catalog", "lookup"].includes(k))
                .map(([value, [label]]) => ({ value, label }))}
              onChange={(e) =>
                set({
                  type: e.target.value,
                  ...(["bucket", "year"].includes(c.action)
                    ? { action: "hash" }
                    : {}),
                })
              }
            />
            {mask ? (
              <div className="rule">
                <NativeSelect
                  aria-label={"Правило " + (i + 1)}
                  value={c.action}
                  onChange={(e) => set({ action: e.target.value })}
                  data={actions.filter(
                    (a) =>
                      (a.value !== "bucket" || c.type === "integer") &&
                      (a.value !== "year" || c.type === "date"),
                  )}
                />
                {c.action === "bucket" && (
                  <NumberInput
                    label="Ширина интервала"
                    min={2}
                    max={1000000}
                    allowDecimal={false}
                    value={c.width ?? 10}
                    onChange={(width) => set({ width })}
                  />
                )}
                {c.action === "partial" && (
                  <small>
                    Остаются 2 последних символа для строк длиннее 4.
                  </small>
                )}
                {c.action === "shuffle" && (
                  <small>
                    Значения сохраняются, меняется только порядок. Не
                    используйте для идентификаторов.
                  </small>
                )}
                {c.action === "token" && (
                  <small>
                    Одинаковые значения получают общий токен в пределах столбца.
                  </small>
                )}
                {c.action === "keep" && (
                  <small>Исходные значения останутся в файле.</small>
                )}
              </div>
            ) : c.type === "integer" ? (
              <div className="range">
                <NumberInput
                  aria-label="Минимум"
                  value={c.low ?? 0}
                  onChange={(low) => set({ low })}
                  hideControls
                  allowDecimal={false}
                />
                –
                <NumberInput
                  aria-label="Максимум"
                  value={c.high ?? 100}
                  onChange={(high) => set({ high })}
                  hideControls
                  allowDecimal={false}
                />
              </div>
            ) : c.type === "category" ? (
              <TextInput
                aria-label="Значения через запятую"
                value={c.choices ?? "A, B, C"}
                onChange={(e) => set({ choices: e.target.value })}
              />
            ) : ["catalog", "lookup"].includes(c.type) ? (
              <button className="edit" onClick={() => setEdit(i)}>
                <span>
                  {c.type === "lookup"
                    ? c.depends_on
                      ? "От " + c.depends_on
                      : "Задать связь"
                    : c.examples?.length
                      ? c.examples.length + " · " + c.examples[0]
                      : "Заполнить"}
                </span>
                <ChevronRight size={15} />
              </button>
            ) : (
              <span className="muted">{hint}</span>
            )}
            {!mask && (
              <button
                className="remove"
                aria-label={"Удалить " + c.name}
                disabled={cols.length === 1}
                onClick={() => change(cols.filter((_, k) => k !== i))}
              >
                <Trash2 size={16} />
              </button>
            )}
          </div>
        );
      })}
      {!mask && (
        <div className="bottom">
          <button
            className="add"
            disabled={cols.length >= 50}
            onClick={() =>
              change([
                ...cols,
                { type: "text", name: "field_" + (cols.length + 1) },
              ])
            }
          >
            <Plus size={17} />
            Добавить столбец
          </button>
          <button
            className="link"
            disabled={
              cols.length > 47 ||
              cols.some(
                (c) => geo.some((g) => g.name === c.name) && c.type !== "city",
              )
            }
            onClick={addGeo}
          >
            <Network size={16} />
            Страна → город → адрес
          </button>
        </div>
      )}
      {!!cats.length && (
        <div className="catalogBox">
          <div>
            <strong>Связанные значения · {count}</strong>
            <p>
              {!valid
                ? "Заполните справочники одинаковым числом строк."
                : rows > count
                  ? "После " + count + " строк записи будут повторяться."
                  : "Значения связаны по номеру строки."}
            </p>
          </div>
          {config.ai && valid && count < config.max_records && (
            <Button leftSection={<Sparkles size={16} />} onClick={batch}>
              Ещё с ИИ
            </Button>
          )}
        </div>
      )}
      {edit !== null && cols[edit] && (
        <Editor
          col={cols[edit]}
          cols={cols}
          save={(values) => update(edit, values)}
          max={config.max_records}
          close={() => setEdit(null)}
        />
      )}
    </>
  );
}
