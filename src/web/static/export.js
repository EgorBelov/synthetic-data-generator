function sqliteScript(names, data) {
  if (new Set(names.map((n) => n.toLowerCase())).size !== names.length)
    throw Error("Для SQLite нужны разные имена без учёта регистра");
  const identifier = (n) => '"' + n.replaceAll('"', '""') + '"';
  const literal = (x) =>
    typeof x === "number" ? String(x) : "'" + x.replaceAll("'", "''") + "'";
  const lines = [
    "BEGIN;",
    "CREATE TABLE dataset (" + names.map(identifier).join(", ") + ");",
  ];
  for (const row of data)
    lines.push(
      "INSERT INTO dataset VALUES (" + row.map(literal).join(", ") + ");",
    );
  lines.push("COMMIT;");
  const script = lines.join("\n");
  if (script.includes("\0"))
    throw Error("SQLite не поддерживает нулевые байты в скрипте");
  return script;
}

export async function exportData(fmt, names, data, api) {
  let blob;
  if (fmt === "sql") blob = new Blob([sqliteScript(names, data)]);
  if (fmt === "xlsx")
    blob = await api("/api/xlsx", JSON.stringify([names, ...data]), true);
  if (fmt === "json")
    blob = new Blob([
      JSON.stringify(
        data.map((r) => Object.fromEntries(names.map((n, i) => [n, r[i]]))),
      ),
    ]);
  if (fmt === "csv") {
    const quote = (x) =>
      '"' +
      (typeof x === "string" && /^\s*[=+@-]/.test(x) ? "'" : "") +
      String(x).replaceAll('"', '""') +
      '"';
    blob = new Blob([
      "\uFEFF",
      [names, ...data].map((r) => r.map(quote).join(";")).join("\r\n"),
    ]);
  }
  return blob;
}
