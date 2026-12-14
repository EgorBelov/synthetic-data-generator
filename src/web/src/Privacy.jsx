import React from "react";
import { Button, Checkbox, MultiSelect, NumberInput } from "@mantine/core";
import {
  ShieldCheck,
  ScanSearch,
  ChartNoAxesCombined,
  Download,
} from "lucide-react";
import { Grid, number, rowCount } from "./common";
import { saveBlob } from "./Report";
import { types, actions } from "./Fields";

export function Findings({ source, cols, restore }) {
  const hits = source.findings.filter((f) => f.sensitive).length;
  const risky = cols.filter(
    (c, i) =>
      source.findings[i].direct &&
      ["keep", "shuffle", "partial"].includes(c.action),
  );
  return (
    <section className="card assessment">
      <div className="bar">
        <h2>
          <ScanSearch />
          Проверка данных
        </h2>
        <strong>
          Требуют проверки — {hits} из {cols.length}
        </strong>
        {restore && <Button onClick={restore}>Вернуть рекомендации</Button>}
      </div>
      <details open={!restore}>
        <summary>Основания и рекомендации по столбцам</summary>
        <Grid
          headers={["Поле", "Тип", "Основание", "Правило", "Почему"]}
          rows={source.columns.map((c, i) => {
            const f = source.findings[i];
            const evidence = [
              f.header ? "Заголовок" : "",
              f.matches
                ? number(f.matches) +
                  " из " +
                  number(f.nonempty) +
                  " по формату"
                : "",
              ...Object.entries(f.signals)
                .filter(([t]) => t !== c.type)
                .map(([t, n]) => types[t][0] + " · " + n),
            ].filter(Boolean);
            return [
              c.name,
              <span className={f.sensitive ? "flag" : ""}>
                {types[c.type][0]}
              </span>,
              evidence.join(" · ") || "Структура значений",
              actions.find((x) => x.value === f.action).label,
              f.reason,
            ];
          })}
        />
      </details>
      {risky.length > 0 && (
        <p className="caution">
          Правила могут оставить исходные данные в полях{" "}
          {risky.map((c) => c.name).join(", ")}.
        </p>
      )}
      <small>
        Проверены все строки. ИНН, СНИЛС и карты проверяются по контрольным
        цифрам. Для паспорта учитываются формат и заголовок. Проверьте
        неоднозначные поля вручную.
      </small>
    </section>
  );
}

export function DistributionChoice({
  source,
  file,
  selected,
  set,
  detach,
  busy,
}) {
  const options = source.columns
    .filter((_, i) => source.findings[i].eligible)
    .map((c) => c.name);
  return (
    <section className="card assessment">
      <div className="bar">
        <h2>
          <ChartNoAxesCombined />
          Генерация по файлу
        </h2>
        <span>
          {file.name} · {rowCount(source.count)}
        </span>
        <button className="link" disabled={busy} onClick={detach}>
          Оставить только схему
        </button>
      </div>
      {options.length > 0 ? (
        <div className="selectBlock">
          <MultiSelect
            label="Сохранить распределения"
            placeholder={selected.length ? "" : "Выберите поля"}
            searchable
            clearable
            data={options}
            disabled={busy}
            value={selected}
            onChange={set}
          />
          <small>
            {selected.length
              ? "Частоты и пропуски воспроизводятся по каждому полю отдельно. Связи между столбцами могут измениться."
              : "Пока поля не выбраны, работает обычная генерация по схеме."}{" "}
            Распознанные прямые идентификаторы исключены из выбора.
          </small>
          <p className="caution">
            В выбранных полях используются значения из файла, включая редкие.
            Выбирайте только проверенные данные.
          </p>
        </div>
      ) : (
        <p className="selectBlock">
          Подходящих полей для повторного использования нет. Доступна генерация
          по схеме.
        </p>
      )}
    </section>
  );
}

export function PrivacyOptions({ names, rule, set }) {
  return (
    <div className="privacyOptions">
      <h2>
        <ShieldCheck />
        k-анонимность
      </h2>
      <MultiSelect
        label="Поля для сравнения"
        description="Выберите сочетание признаков, по которым можно узнать человека, например город и возраст."
        data={names}
        searchable
        clearable
        value={rule.fields}
        onChange={(fields) => set({ ...rule, fields })}
        placeholder={rule.fields.length ? "" : "Выберите поля"}
      />
      {rule.fields.length > 0 ? (
        <>
          <NumberInput
            label="Минимум строк в группе (k)"
            value={rule.k}
            allowDecimal={false}
            min={2}
            max={100000}
            onChange={(k) => set({ ...rule, k })}
          />
          <Checkbox
            label="Исключить группы меньше k"
            checked={rule.enforce}
            onChange={(e) => set({ ...rule, enforce: e.currentTarget.checked })}
          />
          <small>
            {rule.enforce
              ? "Строки малых групп будут удалены из результата. Исходный файл останется без изменений."
              : "Только оценка. Все строки останутся в результате."}
          </small>
        </>
      ) : (
        <small>Выберите хотя бы одно поле для оценки риска.</small>
      )}
    </div>
  );
}

export function PrivacyReport({ data }) {
  if (!data) return null;
  const { fields, k, before, after, initial, dropped } = data;
  const groups = [
    ["Исходные данные", before],
    ...(dropped ? [["После правил", initial]] : []),
    ["Результат", after],
  ].filter(([, g]) => g);
  return (
    <section className="card assessment">
      <div className="bar">
        <h2>
          <ShieldCheck />
          Оценка риска
        </h2>
        <span className={after.satisfied ? "success" : "flag"}>
          k = {k} ·{" "}
          {after.satisfied ? "условие выполнено" : "условие не выполнено"}
        </span>
        <Button
          leftSection={<Download size={15} />}
          onClick={() =>
            saveBlob(
              new Blob([JSON.stringify(data, null, 2)], {
                type: "application/json",
              }),
              "privacy.json",
            )
          }
        >
          Риск JSON
        </Button>
      </div>
      <p className="selectBlock">
        Поля сравнения — {fields.join(", ")}.{" "}
        {dropped > 0 && "Исключено строк — " + number(dropped) + "."}
      </p>
      <Grid
        headers={[
          "Этап",
          "Строки",
          "Мин. группа",
          "Одиночные группы",
          "В группах меньше k",
          "Макс. риск",
          "Средний риск",
        ]}
        rows={groups.map(([label, g]) => [
          label,
          number(g.rows),
          number(g.minimum),
          number(g.singletons),
          number(g.below) + " (" + number(g.below_percent) + "%)",
          number(g.max_risk) + "%",
          number(g.mean_risk) + "%",
        ])}
      />
      <small>
        Одинаковые сочетания выбранных полей образуют группу. Условный риск для
        строки равен 1 / размер группы. Оценка предполагает равновероятный выбор
        внутри группы и не учитывает внешние данные. Проверьте также прямые
        идентификаторы.
      </small>
    </section>
  );
}
