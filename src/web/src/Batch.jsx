import React, { useState, useRef } from "react";
import {
  Modal,
  Textarea,
  NativeSelect,
  NumberInput,
  Button,
  Progress,
} from "@mantine/core";
import { api, ErrorBox } from "./common";

export default function Batch({ fields, max, rows, initial, commit, close }) {
  const start = useRef(fields[0].examples.length).current;
  const [target, setTarget] = useState(
      Math.min(max, Math.max(start + 1, rows || start + 20)),
    ),
    [cap, setCap] = useState(1),
    [key, setKey] = useState(""),
    [prompt, setPrompt] = useState(initial),
    [count, setCount] = useState(start),
    [busy, setBusy] = useState(false),
    [error, fail] = useState(""),
    [message, setMessage] = useState("");
  const stop = useRef(false);
  async function run(e) {
    e.preventDefault();
    if (
      !(
        target > count &&
        target <= max &&
        Number.isInteger(target) &&
        cap >= 1 &&
        cap <= 20 &&
        Number.isInteger(cap)
      )
    )
      return fail("Проверьте цель и лимит запросов.");
    const records = fields[0].examples.map((_, i) =>
      fields.map((c) => c.examples[i]),
    );
    stop.current = false;
    setBusy(true);
    fail("");
    let calls = 0;
    try {
      while (records.length < target && calls < cap && !stop.current) {
        setMessage("Запрос " + ++calls + " из " + cap);
        const added = await api("/api/ai/extend", {
          prompt,
          fields: fields.map((c) => c.name),
          records,
          limit: Math.min(20, target - records.length),
          unique_by: key === "" ? null : Number(key),
        });
        records.push(...added);
        commit(records, prompt);
        setCount(records.length);
      }
      setMessage(
        records.length >= target
          ? "Цель достигнута"
          : stop.current
            ? "Остановлено. Полученные записи сохранены в схеме."
            : "Лимит запросов исчерпан. Можно продолжить.",
      );
    } catch (e) {
      fail(e.message);
      setMessage("Полученные партии остались в схеме. Можно продолжить.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      opened
      onClose={close}
      title="Дополнить справочник с GigaChat"
      withCloseButton={!busy}
      closeOnEscape={!busy}
      closeOnClickOutside={!busy}
    >
      <form onSubmit={run}>
        <p>
          В Cloud.ru уйдут описание, имена полей и до 100 последних примеров. Не
          отправляйте персональные данные.
        </p>
        <Textarea
          label="Какие записи добавить?"
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          minLength={3}
          maxLength={1500}
          minRows={3}
          required
          disabled={busy}
        />
        <NativeSelect
          label="Проверять уникальность"
          disabled={busy}
          value={key}
          onChange={(e) => setKey(e.target.value)}
          data={[
            { value: "", label: "По всей записи" },
            ...fields.map((c, i) => ({
              value: String(i),
              label: "По полю «" + c.name + "»",
            })),
          ]}
        />
        <div className="pair">
          <NumberInput
            label="Всего записей"
            value={target}
            onChange={setTarget}
            min={start + 1}
            max={max}
            allowDecimal={false}
            disabled={busy}
          />
          <NumberInput
            label="Лимит запросов"
            value={cap}
            onChange={setCap}
            min={1}
            max={20}
            disabled={busy}
            allowDecimal={false}
          />
        </div>
        <small>
          До 20 записей за запрос. Минимум запросов до цели —{" "}
          {Math.max(0, Math.ceil((target - count) / 20))}. Каждый расходует
          квоту API.
        </small>
        <Progress value={(100 * count) / (target || 1)} />
        <p aria-live="polite">
          {count} из {target} · {message || "Готово к запуску"}
        </p>
        <ErrorBox message={error} />
        {busy ? (
          <Button
            key="stop"
            type="button"
            onClick={() => {
              stop.current = true;
              setMessage("Остановка после текущей партии");
            }}
          >
            Остановить после партии
          </Button>
        ) : (
          <div className="line">
            <Button
              className="primary"
              type="submit"
              disabled={count >= target}
            >
              {count === start ? "Начать" : "Продолжить"}
            </Button>
            <Button onClick={close}>К схеме</Button>
          </div>
        )}
      </form>
    </Modal>
  );
}
