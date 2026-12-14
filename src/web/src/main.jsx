import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  MantineProvider,
  createTheme,
  Button,
  TextInput,
  PasswordInput,
  Loader,
} from "@mantine/core";
import {
  Database,
  ShieldCheck,
  History,
  LogOut,
  Layers3,
  Shield,
} from "lucide-react";
import "@mantine/core/styles.css";
import "./style.css";
import { api, Grid, ErrorBox, roles } from "./common";
import Workspace from "./Workspace";
import Admin from "./Admin";

const theme = createTheme({
  fontFamily: "Arial, sans-serif",
  primaryColor: "orange",
  defaultRadius: 8,
  components: {
    Button: Button.extend({
      defaultProps: { color: "dark", variant: "default" },
    }),
  },
});
function Logo() {
  return (
    <div className="logo">
      <Layers3 strokeWidth={2.2} size={31} />
      Синтез
    </div>
  );
}
function App() {
  const [config, setConfig] = useState(),
    [page, go] = useState("gen"),
    [jobs, setJobs] = useState([]),
    [error, setError] = useState("");
  const reset = () => {
    setConfig(null);
    go("gen");
    setJobs([]);
  };
  function refresh() {
    api("/api/config")
      .then(setConfig)
      .catch(() => setConfig(null));
  }
  useEffect(() => {
    window.addEventListener("session-ended", reset);
    refresh();
    return () => window.removeEventListener("session-ended", reset);
  }, []);
  useEffect(() => {
    if (page === "history")
      api("/api/history")
        .then((data) =>
          setJobs(
            data.map((j) => [
              new Date(j.created * 1000).toLocaleString("ru-RU"),
              j.action,
              j.row_count?.toLocaleString("ru-RU") ?? "—",
              j.status < 400 ? "Выполнено" : "Ошибка " + j.status,
            ]),
          ),
        )
        .catch((e) => setError(e.message));
  }, [page]);
  if (config === undefined) return <Loader m="xl" />;
  if (!config)
    return (
      <form
        className="card login"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await api("/login", new FormData(e.target));
            setError("");
            refresh();
          } catch (e) {
            setError(e.message);
          }
        }}
      >
        <Logo />
        <h2>Вход в систему</h2>
        <TextInput label="Логин" name="login" defaultValue="admin" required />
        <PasswordInput label="Пароль" name="password" required />
        <ErrorBox message={error} />
        <Button type="submit" className="primary">
          Войти
        </Button>
      </form>
    );
  const tabs = [
    ["gen", Database, "Генерация"],
    ["mask", ShieldCheck, "Обезличивание"],
    ["history", History, "История"],
  ];
  if (config.user.role === "admin") tabs.push(["admin", Shield, "Управление"]);
  return (
    <>
      <header>
        <nav>
          <Logo />
          <div className="tabs">
            {tabs.map(([k, Icon, label]) => (
              <button
                key={k}
                className={page === k ? "active" : ""}
                onClick={() => go(k)}
              >
                <Icon size={17} />
                {label}
              </button>
            ))}
          </div>
          <div className="identity">
            {config.locked ? (
              <>
                <span>
                  {config.user.login} · {roles[config.user.role]}
                </span>
                <button
                  title="Выйти"
                  onClick={async () => {
                    try {
                      await api("/api/logout", {});
                    } finally {
                      reset();
                    }
                  }}
                >
                  <LogOut size={18} />
                </button>
              </>
            ) : (
              <span className="status">
                <i />
                Локальный режим
              </span>
            )}
          </div>
        </nav>
      </header>
      <main>
        {["gen", "mask"].map((mode) => (
          <div hidden={page !== mode} key={mode}>
            <Workspace mask={mode === "mask"} config={config} />
          </div>
        ))}
        {page === "history" && (
          <>
            <h1>История заданий</h1>
            <ErrorBox message={error} />
            <p>
              Последние 500 заданий. Исходные данные и результаты в журнал не
              записываются.
            </p>
            <section className="card">
              {jobs.length ? (
                <Grid
                  headers={["Время", "Задание", "Строки", "Статус"]}
                  rows={jobs}
                />
              ) : (
                <p className="pad">
                  Заданий пока нет. Создайте таблицу или обработайте файл.
                </p>
              )}
            </section>
          </>
        )}
        {page === "admin" && <Admin user={config.user} />}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")).render(
  <MantineProvider theme={theme}>
    <App />
  </MantineProvider>,
);
