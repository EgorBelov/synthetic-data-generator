import React, { useState, useEffect } from "react";
import { Button, Progress, NativeSelect } from "@mantine/core";
import { api, Grid, ErrorBox, rowCount } from "./common";
import { PrivacyReport } from "./Privacy";
import Report, { saveBlob } from "./Report";
import { exportData } from "./export";

const label = {
  queued: "В очереди",
  running: "Выполняется",
  cancelling: "Отмена…",
  done: "Выполнено",
  cancelled: "Отменено",
  failed: "Ошибка",
};
const active = (job) =>
  ["queued", "running", "cancelling"].includes(job.status);
const path = (job) => "/api/jobs/" + job.id;
export async function processJob(data, update) {
  let job = await api("/api/jobs", data);
  while (active(job)) {
    update(job);
    await new Promise((resolve) => setTimeout(resolve, 300));
    job = await api(path(job));
  }
  if (job.status !== "done") throw Error(job.error || "Задание отменено.");
  return api(path(job) + "/result");
}
export function JobProgress({ job }) {
  const [error, fail] = useState("");
  return (
    <section className="card pad task" aria-live="polite">
      <div className="line">
        <strong>
          {label[job.status]} · {job.progress}%
        </strong>
        <button
          className="link"
          disabled={job.status === "cancelling"}
          onClick={() =>
            api(path(job) + "/cancel", {}).catch((e) => fail(e.message))
          }
        >
          Отменить задание
        </button>
      </div>
      <Progress value={job.progress} />
      <small>
        Можно перейти на другую вкладку приложения. Статус доступен в истории.
      </small>
      <ErrorBox message={error} />
    </section>
  );
}

export function JobHistory() {
  const [history, setHistory] = useState([]),
    [recent, setRecent] = useState([]),
    [error, fail] = useState(""),
    [result, setResult] = useState(null),
    [fmt, format] = useState("CSV");
  useEffect(() => {
    let closed = false,
      timer;
    async function poll() {
      try {
        const jobs = await api("/api/jobs");
        const entries = await api("/api/history");
        if (closed) return;
        setRecent(jobs);
        setHistory(entries);
        timer = setTimeout(poll, jobs.some(active) ? 600 : 5000);
      } catch (e) {
        if (!closed) fail(e.message);
      }
    }
    poll();
    return () => {
      closed = true;
      clearTimeout(timer);
    };
  }, []);
  const names = result?.report.map((c) => c.name);
  async function open(job) {
    fail("");
    try {
      setResult(await api(path(job) + "/result"));
    } catch (e) {
      fail(e.message);
    }
  }
  async function download() {
    try {
      const ext = fmt.toLowerCase();
      saveBlob(
        await exportData(ext, names, result.rows, api),
        "dataset." + ext,
      );
    } catch (e) {
      fail(e.message);
    }
  }
  return (
    <>
      <h1>История заданий</h1>
      <p>
        Результаты этой сессии доступны до 10 минут. В журнале остаются только
        сведения о запуске.
      </p>
      <ErrorBox message={error} />
      {result ? (
        <>
          <div className="bar">
            <Button onClick={() => setResult(null)}>К списку заданий</Button>
            <div className="line">
              <NativeSelect
                aria-label="Формат"
                data={["CSV", "JSON", "XLSX", "SQL"]}
                value={fmt}
                onChange={(e) => format(e.target.value)}
              />
              <Button className="primary" onClick={download}>
                Скачать
              </Button>
            </div>
          </div>
          <section className="card">
            <Grid headers={names} rows={result.rows} limit={20} />
          </section>
          <PrivacyReport data={result.privacy} />
          <Report report={result.report} />
        </>
      ) : (
        <>
          {!!recent.length && (
            <section className="card">
              <h2 className="pad">Текущая сессия</h2>
              <Grid
                headers={["Запуск", "Задание", "Состояние", "Действие"]}
                rows={recent.map((j) => [
                  new Date(j.created * 1000).toLocaleTimeString(),
                  j.action,
                  label[j.status] + (active(j) ? " · " + j.progress + "%" : ""),
                  active(j) ? (
                    <Button
                      disabled={j.status === "cancelling"}
                      onClick={() =>
                        api(path(j) + "/cancel", {}).catch((e) =>
                          fail(e.message),
                        )
                      }
                    >
                      Отменить
                    </Button>
                  ) : j.status === "done" ? (
                    <Button onClick={() => open(j)}>
                      Открыть · {rowCount(j.count)}
                    </Button>
                  ) : (
                    j.error || "—"
                  ),
                ])}
              />
            </section>
          )}
          <section className="card">
            <h2 className="pad">Последние задания</h2>
            {history.length ? (
              <Grid
                headers={["Время", "Задание", "Строки", "Статус"]}
                rows={history.map((j) => [
                  new Date(j.created * 1000).toLocaleString("ru-RU"),
                  j.action,
                  j.row_count?.toLocaleString("ru-RU") ?? "—",
                  j.status === 499
                    ? "Отменено"
                    : j.status < 400
                      ? "Выполнено"
                      : "Ошибка " + j.status,
                ])}
              />
            ) : (
              <p className="pad">Пока нет завершённых заданий.</p>
            )}
          </section>
        </>
      )}
    </>
  );
}
