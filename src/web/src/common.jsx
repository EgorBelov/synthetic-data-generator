import React from "react";
import { Table } from "@mantine/core";
export const form = (obj) => {
  const data = new FormData();
  for (const [key, value] of Object.entries(obj)) data.append(key, value);
  return data;
};
export async function api(url, data, blob = false) {
  const json = data !== undefined && !(data instanceof FormData);
  const r = await fetch(url, {
    headers: {
      "X-App": "synth",
      ...(json ? { "Content-Type": "application/json" } : {}),
    },
    method: data === undefined ? "GET" : "POST",
    body: json
      ? typeof data === "string"
        ? data
        : JSON.stringify(data)
      : data,
  });
  if (!r.ok) {
    if (r.status === 401 && url !== "/login")
      window.dispatchEvent(new Event("session-ended"));
    const msg = (await r.json().catch(() => ({}))).detail;
    throw Error(
      typeof msg === "string"
        ? msg
        : r.status === 403
          ? "Недостаточно прав"
          : "Проверьте значения полей и доступ к серверу",
    );
  }
  return blob ? r.blob() : r.json();
}
export function Grid({ headers, rows, limit = 500 }) {
  return (
    <div className="scroll">
      <Table verticalSpacing="sm" horizontalSpacing="lg" highlightOnHover>
        <Table.Thead>
          <Table.Tr>
            {headers.map((v, i) => (
              <Table.Th key={i}>{v}</Table.Th>
            ))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.slice(0, limit).map((r, i) => (
            <Table.Tr key={i}>
              {r.map((v, k) => (
                <Table.Td title={typeof v === "string" ? v : undefined} key={k}>
                  {v}
                </Table.Td>
              ))}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </div>
  );
}
export const number = (n) => n.toLocaleString("ru-RU");
export const kinds = { name: "Имена", city: "Города", street: "Улицы" };
export const roles = { admin: "Администратор", analyst: "Аналитик" };
export function ErrorBox({ message }) {
  return message ? (
    <p role="alert" className="error">
      {message}
    </p>
  ) : null;
}

const plural = new Intl.PluralRules("ru-RU");
export function rowCount(n) {
  const unit = { one: "строка", few: "строки", many: "строк" }[
    plural.select(n)
  ];
  return number(n) + " " + unit;
}
