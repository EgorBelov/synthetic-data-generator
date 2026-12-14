import React, { useEffect, useState } from "react";
import {
  Button,
  TextInput,
  PasswordInput,
  NativeSelect,
  FileInput,
  Modal,
} from "@mantine/core";
import { UserPlus, Upload } from "lucide-react";
import { api, Grid, ErrorBox, kinds, roles } from "./common";
export default function Admin({ user }) {
  const [tab, setTab] = useState("Пользователи"),
    [users, setUsers] = useState([]),
    [error, fail] = useState(""),
    [query, search] = useState(""),
    [open, toggle] = useState(false),
    [entries, setEntries] = useState([]),
    [dicts, setDicts] = useState([]),
    [file, choose] = useState(null);
  async function act(fn) {
    fail("");
    try {
      await fn();
    } catch (e) {
      fail(e.message);
    }
  }
  const load = () => api("/api/admin/users").then(setUsers);
  const dictionaries = () => api("/api/dictionaries").then(setDicts);
  async function audit(filters = new FormData()) {
    const params = new URLSearchParams(filters);
    for (const name of ["start", "end"]) {
      if (!params.get(name)) params.delete(name);
      else
        params.set(
          name,
          Math.floor(
            new Date(
              params.get(name) + (name === "start" ? "T00:00:00" : "T23:59:59"),
            ).getTime() / 1000,
          ),
        );
    }
    setEntries(await api("/api/admin/audit?" + params));
  }
  useEffect(() => {
    act(async () => {
      await load();
      if (tab === "Журнал аудита") await audit();
      if (tab === "Справочники") await dictionaries();
    });
  }, [tab]);
  return (
    <>
      <h1>Управление</h1>
      <div className="tabs admin">
        {["Пользователи", "Журнал аудита", "Справочники"].map((k) => (
          <button
            key={k}
            className={k === tab ? "active" : ""}
            onClick={() => setTab(k)}
          >
            {k}
          </button>
        ))}
      </div>
      <section className="card">
        <ErrorBox message={!open && error} />
        {tab === "Пользователи" ? (
          <>
            <div className="bar">
              <TextInput
                placeholder="Поиск по логину"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
              <Button
                className="primary"
                leftSection={<UserPlus size={16} />}
                onClick={() => {
                  fail("");
                  toggle(true);
                }}
              >
                Добавить пользователя
              </Button>
            </div>
            <Grid
              headers={["Логин", "Роль", "Статус", "Доступ"]}
              rows={users
                .filter((u) => u.login.includes(query.toLowerCase()))
                .map((u) => [
                  u.login,
                  roles[u.role],
                  u.blocked ? "Заблокирован" : "Активен",
                  u.login === "admin" || u.login === user.login ? (
                    "—"
                  ) : (
                    <Button
                      size="xs"
                      onClick={() =>
                        act(async () => {
                          await api("/api/admin/block", {
                            login: u.login,
                            blocked: !u.blocked,
                          });
                          await load();
                        })
                      }
                    >
                      {u.blocked ? "Разблокировать" : "Заблокировать"}
                    </Button>
                  ),
                ])}
            />
            <Modal
              opened={open}
              onClose={() => {
                fail("");
                toggle(false);
              }}
              title="Новый пользователь"
            >
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const data = Object.fromEntries(new FormData(e.target));
                  act(async () => {
                    await api("/api/admin/users", data);
                    await load();
                    toggle(false);
                  });
                }}
              >
                <TextInput
                  name="login"
                  label="Логин"
                  minLength={2}
                  maxLength={80}
                  required
                />
                <PasswordInput
                  name="password"
                  label="Пароль"
                  minLength={8}
                  maxLength={256}
                  description="От 8 символов"
                  required
                />
                <NativeSelect
                  name="role"
                  label="Роль"
                  data={[
                    { value: "analyst", label: "Аналитик" },
                    { value: "admin", label: "Администратор" },
                  ]}
                />
                <ErrorBox message={error} />
                <Button type="submit" className="primary">
                  Добавить
                </Button>
              </form>
            </Modal>
          </>
        ) : tab === "Журнал аудита" ? (
          <>
            <form
              className="bar"
              onSubmit={(e) => {
                e.preventDefault();
                const data = new FormData(e.target);
                act(() => audit(data));
              }}
            >
              <NativeSelect
                name="login"
                label="Пользователь"
                data={[
                  { label: "Все", value: "" },
                  ...users.map((u) => u.login),
                  "local",
                  "—",
                ]}
              />
              <NativeSelect
                name="action"
                label="Действие"
                data={[
                  { label: "Все", value: "" },
                  "Вход",
                  "Выход",
                  "Анализ файла",
                  "Генерация",
                  "Обезличивание",
                  "Предпросмотр",
                  "Создание схемы",
                  "Дополнение справочника",
                  "Создание пользователя",
                  "Изменение доступа",
                  "Загрузка справочника",
                  "Экспорт XLSX",
                ]}
              />
              <TextInput type="date" name="start" label="С" />
              <TextInput type="date" name="end" label="По" />
              <Button type="submit">Применить</Button>
            </form>
            <Grid
              headers={["Время", "Пользователь", "Действие", "Результат"]}
              rows={entries.map((r) => [
                new Date(r.created * 1000).toLocaleString("ru-RU"),
                r.login,
                r.action,
                r.status === 499
                  ? "Отменено"
                  : r.status < 400
                    ? "Успешно"
                    : "Ошибка " + r.status,
              ])}
            />
            <p className="pad">
              Последние 500 событий по фильтру. Только чтение.
            </p>
          </>
        ) : (
          <>
            <p className="pad">
              TXT в UTF-8, одно значение в строке. Загрузка заменит список для
              выбранного языка и типа. Используйте только тестовые данные.
            </p>
            <form
              className="bar"
              onSubmit={(e) => {
                e.preventDefault();
                const data = Object.fromEntries(new FormData(e.target));
                act(async () => {
                  if (!file || file.size > 4000000)
                    throw Error("Нужен файл до 4 МБ");
                  const values = (await file.text())
                    .split(/\r?\n/)
                    .map((x) => x.trim())
                    .filter(Boolean);
                  if (
                    !values.length ||
                    values.length > 5000 ||
                    values.some((x) => x.length > 200)
                  )
                    throw Error("Введите до 5000 строк по 200 символов");
                  if (
                    dicts.some(
                      (d) => d.kind === data.kind && d.locale === data.locale,
                    ) &&
                    !confirm("Заменить существующий справочник?")
                  )
                    return;
                  await api("/api/admin/dictionaries", { ...data, values });
                  choose(null);
                  await dictionaries();
                });
              }}
            >
              <NativeSelect name="locale" label="Язык" data={["RU", "EN"]} />
              <NativeSelect
                label="Тип"
                name="kind"
                data={Object.entries(kinds).map(([value, label]) => ({
                  value,
                  label,
                }))}
              />
              <FileInput
                label="Файл"
                placeholder="Выберите TXT"
                accept=".txt"
                value={file}
                onChange={choose}
              />
              <Button
                className="primary"
                type="submit"
                leftSection={<Upload size={15} />}
              >
                Загрузить справочник
              </Button>
            </form>
            <Grid
              headers={["Язык", "Тип", "Записей", "Пример"]}
              rows={dicts.map((d) => [
                d.locale,
                kinds[d.kind],
                d.values.length,
                d.values.slice(0, 3).join(", "),
              ])}
            />
          </>
        )}
      </section>
    </>
  );
}
