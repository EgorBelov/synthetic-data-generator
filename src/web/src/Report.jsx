import React, { useState } from "react";
import { NativeSelect, Button } from "@mantine/core";
import { ChartColumn, Download } from "lucide-react";
import { Grid, number } from "./common";

export function saveBlob(blob, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}

function Histogram({ data }) {
  const [unit, setUnit] = useState("percent");
  const { labels, before, after, kind, distance } = data;
  const groups = before ? [before, after] : [after];
  const total = (counts) => counts.reduce((s, n) => s + n, 0);
  const values = groups.map((arr) =>
    arr.map((n) => (unit === "count" ? n : (100 * n) / (total(arr) || 1))),
  );
  const max = Math.max(1, ...values.flat());
  const pretty = (n) =>
    unit === "count"
      ? number(n)
      : n.toLocaleString("ru-RU", {
          maximumFractionDigits: n < 0.01 || n > 99.99 ? 3 : 2,
        }) + "%";
  return (
    <div className="plot">
      <div className="bar">
        <strong>
          {kind === "integer"
            ? "Распределение по интервалам"
            : "Частоты по убыванию"}
        </strong>
        <div className="line">
          {before && <span className="legend previous">До</span>}
          <span className="legend">{before ? "После" : "Результат"}</span>
          <NativeSelect
            aria-label="Единицы графика"
            data={[
              { value: "percent", label: "Доля, %" },
              { value: "count", label: "Количество" },
            ]}
            value={unit}
            onChange={(e) => setUnit(e.target.value)}
          />
        </div>
      </div>
      {labels.length ? (
        labels.map((label, i) => (
          <div className="bin" key={i}>
            <span>{label}</span>
            <div>
              {values.map((bars, j) => (
                <div
                  className={"measure " + (before && j === 0 ? "previous" : "")}
                  key={j}
                  title={
                    number(groups[j][i]) + " из " + number(total(groups[j]))
                  }
                >
                  <div className="track">
                    <div style={{ width: (100 * bars[i]) / max + "%" }} />
                  </div>
                  <span>{total(groups[j]) ? pretty(bars[i]) : "—"}</span>
                </div>
              ))}
            </div>
          </div>
        ))
      ) : (
        <p>Все ячейки пустые.</p>
      )}
      <div className="footnote">
        {distance != null && (
          <strong>Различие распределений — {number(distance)}% </strong>
        )}
        <small>
          Пропуски исключены.{" "}
          {kind === "rank"
            ? "№ 1 — самое частое значение, № 2 — следующее. Ранги вычисляются отдельно, совпадение частот не означает совпадения значений. "
            : "Интервалы общие для всех серий. "}
          {distance != null &&
            "Различие — половина суммы абсолютных разностей долей по показанным группам."}
        </small>
      </div>
    </div>
  );
}

export default function Report({ report }) {
  const [index, select] = useState(
    Math.max(
      0,
      report.findIndex(
        (r) => r.distribution.kind === "integer" || r.distribution.distance > 0,
      ),
    ),
  );
  return (
    <section className="card">
      <div className="bar">
        <h2>
          <ChartColumn />
          Качество данных
        </h2>
        <div className="line">
          <NativeSelect
            aria-label="Столбец графика"
            value={String(index)}
            onChange={(e) => select(Number(e.target.value))}
            data={report.map((r, i) => ({ label: r.name, value: String(i) }))}
          />
          <Button
            leftSection={<Download size={15} />}
            onClick={() =>
              saveBlob(
                new Blob([JSON.stringify(report, null, 2)], {
                  type: "application/json",
                }),
                "quality.json",
              )
            }
          >
            Отчёт JSON
          </Button>
        </div>
      </div>
      <Histogram data={report[index].distribution} />
      {report[0].before && <div className="comparison">До → после</div>}
      <Grid
        headers={["Поле", "Пропуски", "Уникальные значения", "Самое частое"]}
        rows={report.map(({ name, before, after }, i) => {
          const fmt = (k, s = "") =>
            [before, after]
              .filter(Boolean)
              .map((m) => (m[k] == null ? "—" : number(m[k]) + s))
              .join(" → ");
          return [
            <button
              className={index === i ? "add" : "link"}
              onClick={() => select(i)}
            >
              {name}
            </button>,
            fmt("missing"),
            fmt("distinct"),
            fmt("top_percent", "%"),
          ];
        })}
      />
    </section>
  );
}
