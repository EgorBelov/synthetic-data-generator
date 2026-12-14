import React, { useEffect, useRef, useState } from "react";
import {
  Button,
  NativeSelect,
  NumberInput,
  Modal,
  TextInput,
  Textarea,
  FileButton,
} from "@mantine/core";
import {
  ArrowRight,
  ArrowUpFromLine,
  Settings2,
  Sparkles,
  Table2,
  Download,
  FileUp,
  Bookmark,
  Save,
  CheckCircle2,
  Shuffle,
  Sheet,
} from "lucide-react";
import { api, form, Grid, ErrorBox, rowCount } from "./common";
import Report, { saveBlob } from "./Report";
import { JobProgress, processJob } from "./Jobs";
import Fields, { types } from "./Fields";
import {
  Findings,
  DistributionChoice,
  PrivacyOptions,
  PrivacyReport,
} from "./Privacy";
import Batch from "./Batch";
import { exportData } from "./export";

const defaults = [
  { name: "id", type: "id" },
  { name: "full_name", type: "name" },
  { name: "email", type: "email" },
  { name: "city", type: "city" },
  { name: "age", type: "integer", low: 18, high: 65 },
];
const names = (cols) => cols.map((c) => c.name);
function Templates({ mask, plan, close, apply, save, user }) {
  const key = user === "local" ? "schemas-v1" : "schemas-v1-" + user;
  const list = JSON.parse(localStorage.getItem(key) || "[]"),
    options = list.filter((t) => t.mask === mask);
  const [value, setValue] = useState(save ? "" : "0"),
    [error, fail] = useState("");
  function submit(e) {
    e.preventDefault();
    try {
      if (save) {
        const name = value.trim();
        if (!name) throw Error("Введите имя шаблона");
        const items = list.filter((t) => t.name !== name || t.mask !== mask);
        if (items.length < list.length && !confirm("Обновить шаблон?")) return;
        localStorage.setItem(
          key,
          JSON.stringify([...items, { ...plan, name, mask }]),
        );
      } else {
        const t = options[value];
        if (
          mask &&
          JSON.stringify(names(t.columns)) !==
            JSON.stringify(names(plan.columns))
        )
          throw Error("Для этого шаблона нужен файл с теми же столбцами.");
        apply(t);
      }
      close();
    } catch (e) {
      fail(e.message);
    }
  }
  return (
    <Modal opened onClose={close} title={save ? "Сохранить шаблон" : "Шаблоны"}>
      <form onSubmit={submit}>
        {save ? (
          <>
            <TextInput
              label="Название"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              required
            />
            <p>
              Параметры и справочники останутся в этом браузере. Строки файла не
              сохраняются.
            </p>
          </>
        ) : options.length ? (
          <NativeSelect
            label="Выберите схему"
            data={options.map((t, i) => ({ label: t.name, value: String(i) }))}
            value={value}
            onChange={(e) => setValue(e.target.value)}
          />
        ) : (
          <p>Для этого режима ещё нет сохранённых шаблонов.</p>
        )}
        <ErrorBox message={error} />
        <Button
          type="submit"
          className="primary"
          disabled={!save && !options.length}
        >
          {save ? "Сохранить" : "Загрузить"}
        </Button>
      </form>
    </Modal>
  );
}
export default function Workspace({ mask, config }) {
  const [cols, setCols] = useState(mask ? [] : defaults),
    [rows, setRows] = useState(1000),
    [seed, setSeed] = useState(42),
    [file, setFile] = useState(null),
    [source, setSource] = useState(null),
    [step, setStep] = useState(0),
    [result, setResult] = useState(null),
    [preview, setPreview] = useState([]),
    [error, fail] = useState(""),
    [job, setJob] = useState(null),
    [busy, setBusy] = useState(false),
    [modal, show] = useState(""),
    [prompt, setPrompt] = useState(""),
    [fmt, setFmt] = useState("CSV"),
    [aiError, setAiError] = useState(""),
    [drag, setDrag] = useState(false);
  const version = useRef(0),
    anchor = useRef();
  const [distributions, setDistributions] = useState([]);
  const [privacy, setPrivacy] = useState({ fields: [], k: 5, enforce: false });
  const usingFile = distributions.length > 0;
  const plan = {
    rows: mask ? 1 : rows,
    seed: mask ? 0 : seed,
    columns: cols,
    ...(mask && privacy.fields.length ? { privacy } : {}),
    ...(usingFile ? { distribution_fields: distributions } : {}),
  };
  function detach() {
    setDistributions([]);
    setFile(null);
    setSource(null);
    reset();
  }

  function reset() {
    version.current++;
    setResult(null);
    setPreview([]);
    fail("");
  }
  function change(next) {
    reset();
    if (
      !mask &&
      source &&
      (source.columns.length !== next.length ||
        !next.every(
          (c, i) =>
            c.name === source.columns[i]?.name &&
            c.type === source.columns[i]?.type,
        ))
    )
      detach();

    setCols(next);
  }
  function sample(p) {
    const stamp = ++version.current;
    const data = { ...p, rows: Math.min(p.rows, 5) };
    const previewFile = p.distribution_fields?.length && file;
    api(
      previewFile ? "/api/run" : "/api/generate?with_report=false",
      previewFile ? form({ plan: JSON.stringify(data), file }) : data,
    )
      .then((data) => {
        if (stamp === version.current) setPreview(data);
      })
      .catch((e) => {
        if (stamp === version.current) fail(e.message);
      });
  }
  useEffect(() => {
    if (!mask) sample(plan);
  }, []);
  function apply(p, text = "") {
    if (mask) setPrivacy(p.privacy || { fields: [], k: 5, enforce: false });
    else detach();
    change(p.columns);
    setPrompt(text);
    if (!mask) {
      setRows(p.rows);
      setSeed(p.seed ?? seed);
      sample(p);
    }
  }
  async function analyze(f) {
    if (!f) return;
    reset();
    setBusy(true);
    detach();
    try {
      if (f.size > 10000000 || !/[.](csv|xlsx)$/i.test(f.name))
        throw Error("Выберите CSV или XLSX до 10 МБ.");
      const data = await api("/api/analyze", form({ file: f }));
      setCols(data.columns);
      setPrompt("");
      setSource(data);
      setFile(f);
      if (mask) {
        setPrivacy({
          fields: data.columns
            .filter((_, i) => data.findings[i].quasi)
            .map((c) => c.name),
          k: 5,
          enforce: false,
        });
      } else {
        setRows(data.count);
        sample({ columns: data.columns, rows: data.count, seed });
      }
    } catch (e) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function generate() {
    reset();
    setBusy(true);
    try {
      const response = await processJob(
        mask || usingFile ? form({ plan: JSON.stringify(plan), file }) : plan,
        setJob,
      );
      setResult(response);
      if (mask) setStep(2);
      requestAnimationFrame(() =>
        anchor.current?.scrollIntoView({ behavior: "smooth", block: "start" }),
      );
    } catch (e) {
      fail(e.message);
    } finally {
      setJob(null);
      setBusy(false);
    }
  }
  async function download() {
    setBusy(true);
    fail("");
    try {
      const blob = await exportData(
        fmt.toLowerCase(),
        names(cols),
        result.rows,
        api,
      );
      saveBlob(blob, "dataset." + fmt.toLowerCase());
    } catch (e) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  }
  const cats = cols.filter((c) => c.type === "catalog");
  const [draft, setDraft] = useState("");
  async function ai(e) {
    e.preventDefault();
    setBusy(true);
    setAiError("");
    try {
      const p = await api("/api/ai", form({ prompt: draft }));
      apply({ ...p, seed }, draft);
      show("");
    } catch (e) {
      setAiError(e.message);
    } finally {
      setBusy(false);
    }
  }
  const upload = (label, primary = false) => (
    <FileButton onChange={analyze} accept=".csv,.xlsx">
      {(props) => (
        <Button
          {...props}
          className={primary ? "primary" : ""}
          disabled={busy}
          leftSection={<FileUp size={17} />}
        >
          {label}
        </Button>
      )}
    </FileButton>
  );
  const original = source && (
    <section className="card">
      <div className="bar">
        <h2>
          <Sheet />
          Исходные данные
        </h2>
        <small>
          {file.name} · {rowCount(source.count)} · {cols.length} полей
        </small>
      </div>
      <Grid headers={names(cols)} rows={source.sample} />
    </section>
  );
  return (
    <>
      <div className="hero">
        <div>
          <h1>{mask ? "Обезличивание" : "Генератор данных"}</h1>
          <p>
            {mask
              ? "Защитите персональные данные в таблице с помощью правил обработки."
              : "Настройте структуру таблицы и создайте набор тестовых данных."}
          </p>
        </div>
        {!mask && (
          <div className="line">
            {upload("Из файла")}
            <Button
              className="dark"
              disabled={busy}
              leftSection={<Sparkles size={17} />}
              onClick={() => {
                setDraft(prompt);
                setAiError("");
                show("ai");
              }}
            >
              Создать с ИИ
            </Button>
          </div>
        )}
      </div>
      {!mask && source && (
        <DistributionChoice
          source={source}
          file={file}
          selected={distributions}
          set={(fields) => {
            reset();
            setDistributions(fields);
          }}
          detach={detach}
          busy={busy}
        />
      )}
      {mask && (
        <div className="steps">
          {["Загрузка", "Правила", "Результат"].map((label, i) => (
            <button
              key={i}
              disabled={i > step || busy}
              className={step === i ? "now" : i < step ? "done" : ""}
              onClick={() => {
                if (i < step) {
                  setStep(i);
                  reset();
                }
              }}
            >
              <b>{i + 1}</b>
              {label}
            </button>
          ))}
        </div>
      )}
      {mask && step === 0 && (
        <>
          <section
            className={"drop card " + (drag ? "over" : "")}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              if (!busy) analyze(e.dataTransfer.files[0]);
            }}
          >
            <ArrowUpFromLine size={30} />
            <h2>
              {busy
                ? "Анализируем…"
                : file
                  ? file.name
                  : "Перетащите файл сюда"}
            </h2>
            <p>CSV или Excel (.xlsx) до 10 МБ · Предпросмотр до 20 строк</p>
            {upload(file ? "Заменить файл" : "Выбрать файл", !file)}
          </section>
          {source && (
            <>
              <div className="bar">
                <p>
                  Распознано полей — {cols.length}. Проверьте типы на следующем
                  шаге.
                </p>
                <Button
                  className="primary"
                  onClick={() => setStep(1)}
                  rightSection={<ArrowRight size={17} />}
                >
                  Настроить правила
                </Button>
              </div>
              <Findings source={source} cols={cols} />
              {original}
            </>
          )}
        </>
      )}
      {mask && step === 1 && (
        <Findings
          source={source}
          cols={cols}
          restore={busy ? null : () => change(source.columns)}
        />
      )}
      {(!mask || step === 1) && (
        <fieldset disabled={busy} className="layout">
          <section className="card schema">
            <div className="bar">
              <h2>
                <Table2 />
                {mask ? "Правила обработки" : "Структура таблицы"}{" "}
                <span className="counter">{cols.length}</span>
              </h2>
              <div className="line">
                <button className="link" onClick={() => show("load")}>
                  <Bookmark size={16} />
                  Шаблоны
                </button>
                <button className="link" onClick={() => show("save")}>
                  <Save size={16} />
                  Сохранить
                </button>
              </div>
            </div>
            {usingFile && (
              <small className="selectBlock">
                Схема закреплена за исходным файлом. Чтобы изменить столбцы,
                очистите выбор распределений. Шаблон сохраняет только схему.
              </small>
            )}
            {usingFile ? (
              <Grid
                headers={["Поле", "Тип", "Источник значений"]}
                rows={cols.map((c) => [
                  c.name,
                  types[c.type][0],
                  distributions.includes(c.name) ? (
                    <strong className="success">Частоты из файла</strong>
                  ) : (
                    "Локальный генератор"
                  ),
                ])}
              />
            ) : (
              <Fields
                cols={cols}
                change={change}
                config={config}
                mask={mask}
                batch={() => show("batch")}
                rows={rows}
              />
            )}
          </section>
          <aside className="card pad">
            <h2>
              <Settings2 />
              {mask ? "Обработка" : "Параметры"}
            </h2>
            {mask ? (
              <>
                <strong>{file.name}</strong>
                <p>
                  {rowCount(source.count)} · {cols.length} полей
                </p>
                <p>
                  Проверьте правила для каждого поля. Автоопределение может
                  ошибаться. Обработка не гарантирует анонимности.
                </p>
                <PrivacyOptions
                  names={names(cols)}
                  rule={privacy}
                  set={(rule) => {
                    reset();
                    setPrivacy(rule);
                  }}
                />
              </>
            ) : (
              <>
                <NumberInput
                  label="Количество строк"
                  min={1}
                  max={100000}
                  allowDecimal={false}
                  value={rows}
                  onChange={(n) => {
                    reset();
                    setRows(n);
                  }}
                  thousandSeparator=" "
                />
                <small>От 1 до 100 000</small>
                <NumberInput
                  label="Seed"
                  allowDecimal={false}
                  value={seed}
                  onChange={(n) => {
                    reset();
                    setSeed(n);
                  }}
                  rightSection={
                    <button
                      title="Случайный seed"
                      onClick={() => {
                        reset();
                        setSeed(Math.floor(Math.random() * 1e6));
                      }}
                    >
                      <Shuffle size={16} />
                    </button>
                  }
                  rightSectionPointerEvents="all"
                />
                <small>
                  {usingFile
                    ? "Для повторения результата используйте тот же файл, выбор полей и seed."
                    : "Одинаковые seed и схема дают одинаковый результат."}
                </small>
              </>
            )}
            <Button
              className="primary"
              fullWidth
              size="md"
              rightSection={<ArrowRight size={18} />}
              loading={busy}
              onClick={generate}
            >
              {mask ? "Запустить" : "Сгенерировать"}
            </Button>
          </aside>
        </fieldset>
      )}
      <ErrorBox message={error} />
      {job && <JobProgress job={job} />}
      {mask && step === 1 && original}
      {(!mask || step === 2) && (
        <div ref={anchor} className="results">
          <section className="card">
            <div className="bar">
              <h2>
                {result ? <CheckCircle2 className="success" /> : <Sheet />}
                {result ? "Результат" : "Предпросмотр"}
              </h2>
              {result ? (
                <div className="line">
                  <span className="success">
                    Выполнено · {rowCount(result.rows.length)}
                  </span>
                  <NativeSelect
                    aria-label="Формат"
                    value={fmt}
                    data={["CSV", "JSON", "XLSX", "SQL"]}
                    onChange={(e) => setFmt(e.target.value)}
                  />
                  <Button
                    className="primary"
                    leftSection={<Download size={16} />}
                    disabled={busy}
                    onClick={download}
                  >
                    Скачать
                  </Button>
                </div>
              ) : preview.length ? (
                <small>Первые {preview.length} строк</small>
              ) : (
                <Button size="xs" onClick={() => sample(plan)} disabled={busy}>
                  Показать пример
                </Button>
              )}
            </div>
            {result || preview.length ? (
              <Grid
                headers={names(cols)}
                rows={result?.rows || preview}
                limit={20}
              />
            ) : (
              <p className="pad">
                {busy
                  ? "Обработка…"
                  : "Проверьте пример или запустите генерацию."}
              </p>
            )}
          </section>
          {result && <PrivacyReport data={result.privacy} />}
          {result && <Report report={result.report} />}
          {mask && result && original}
        </div>
      )}
      {["load", "save"].includes(modal) && (
        <Templates
          mask={mask}
          user={config.user.login}
          save={modal === "save"}
          plan={{ ...plan, distribution_fields: undefined }}
          apply={apply}
          close={() => show("")}
        />
      )}
      {modal === "batch" && (
        <Batch
          fields={cats}
          max={config.max_records}
          rows={rows}
          initial={prompt}
          commit={(records, text) => {
            setPrompt(text);
            change(
              cols.map((c) =>
                c.type === "catalog"
                  ? {
                      ...c,
                      examples: records.map((row) => row[cats.indexOf(c)]),
                    }
                  : c,
              ),
            );
          }}
          close={() => {
            show("");
            sample(plan);
          }}
        />
      )}
      <Modal
        opened={modal === "ai"}
        title="Создать с GigaChat"
        onClose={() => {
          if (!busy) show("");
        }}
        withCloseButton={!busy}
      >
        {config.ai ? (
          <form onSubmit={ai}>
            <Textarea
              label="Опишите таблицу"
              minRows={5}
              placeholder="10 героев Dota 2 с именем и основным атрибутом"
              value={draft}
              minLength={3}
              maxLength={1500}
              required
              disabled={busy}
              onChange={(e) => setDraft(e.target.value)}
            />
            <button
              className="link"
              type="button"
              disabled={busy}
              onClick={() =>
                setDraft("10 героев Dota 2 с именем и основным атрибутом")
              }
            >
              Вставить пример с героями Dota 2
            </button>
            <p>
              В Cloud.ru отправится только описание. Не вводите персональные
              данные. Проверьте факты в ответе модели.
            </p>
            <ErrorBox message={aiError} />
            <Button className="primary" type="submit" loading={busy}>
              Создать схему и примеры
            </Button>
          </form>
        ) : (
          <p>Задайте GIGACHAT_API_KEY в .env и перезапустите сервер.</p>
        )}
      </Modal>
    </>
  );
}
