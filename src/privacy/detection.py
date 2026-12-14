"""Russian identifiers. Evidence is aggregate, with no samples in metadata."""

import re
from collections import Counter

from src.anonymization.engine import year
from src.core.schema import Column

HEADERS = [
    (r"снилс|snils", "snils"),
    (r"паспорт|passport", "passport"),
    (r"\bинн|(?:^|\W)(?:inn|tin|tax ?id)(?:$|\W)", "inn"),
    (r"номер карты|карт[аы]|card|\bpan\b", "card"),
    (r"почт|email|e-mail", "email"),
    (r"телефон|\bтел\b|phone|mobile", "phone"),
    (r"город|\bcity\b", "city"),
    (
        r"фио|\bимя\b|фамил|отчеств|\b(?:full ?name|name|surname|first ?name|last ?name)\b",
        "name",
    ),
    (r"дата|\bdate\b|birth|\bdob\b", "date"),
    (r"\bid\b|идентификатор", "id"),
]
DIRECT = {"card", "inn", "snils", "passport", "name", "phone", "email", "id"}
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
NUMBER = re.compile(r"[+]?[0-9][0-9 ()-]{8,27}")
DATE = re.compile(
    r"(?:\d{4}[./-]\d{1,2}[./-]\d{1,2}|\d{1,2}[./-]\d{1,2}[./-]\d{4})(?:[T ].*)?"
)
PERSON = re.compile(r"[А-ЯЁ][а-яё-]+ [А-ЯЁ][а-яё-]+ [А-ЯЁ][а-яё-]+(?:ич|на)")
INTEGER = re.compile(r"-?\d{1,12}")
PASSPORT = re.compile(r"\d{2}[ -]?\d{2}[ -]\d{6}")
QUASI = re.compile(
    r"возраст|\bage\b|регион|region|пол$|gender|sex$|индекс|postal|zip|страна|country|должность|отдел|district|район|профессия",
    re.IGNORECASE,
)
SENSITIVE = re.compile(
    r"адрес|address|улица|street|парол|password|секрет|secret|токен|token|диагноз|diagnos|логин|login",
    re.IGNORECASE,
)


def inn(d):
    def control(weights):
        return sum(x * w for x, w in zip(d, weights)) % 11 % 10

    if len(d) == 10:
        return control([2, 4, 10, 3, 5, 9, 4, 6, 8]) == d[9]
    return (
        len(d) == 12
        and control([7, 2, 4, 10, 3, 5, 9, 4, 6, 8]) == d[10]
        and control([3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8]) == d[11]
    )


def snils(d):
    score = sum(a * b for a, b in zip(d, range(9, 0, -1))) % 101
    return score % 100 == 10 * d[9] + d[10]


def luhn(d):
    return (
        sum(
            (x * 2 - 9 if x > 4 else x * 2) if i % 2 else x
            for i, x in enumerate(reversed(d))
        )
        % 10
        == 0
    )


EMBEDDED = re.compile(r"(?<![0-9])(?:[0-9][ -]?){9,18}[0-9](?![0-9])")


def identify(value):
    if not value:
        return None

    if "@" in value and EMAIL.fullmatch(value):
        return "email"
    if not value[0].isdigit() and not value.startswith("+"):
        return "name" if PERSON.fullmatch(value) else None
    if DATE.fullmatch(value):
        return "date"
    if not NUMBER.fullmatch(value):
        return None
    digits = re.sub("[^0-9]", "", value)
    if len(digits) == 11 and digits[0] in "78" and ("(" in value or "+" in value):
        return "phone"
    if len(set(digits)) < 2:
        return None
    d = list(map(int, digits))
    if 13 <= len(d) <= 19 and luhn(d):
        return "card"
    if len(d) == 10 and PASSPORT.fullmatch(value):
        return "passport"
    if inn(d):
        return "inn"
    if len(d) == 11:
        if snils(d):
            return "snils"
        if digits[0] in "78":
            return "phone"
    return None


REASONS = {
    "inn": ("token", "ИНН связывает записи. Токен сохранит связь в пределах столбца."),
    "snils": ("token", "СНИЛС заменяется случайным токеном в пределах запуска."),
    "passport": (
        "suppress",
        "Серия и номер документа могут прямо указывать на человека.",
    ),
    "card": ("suppress", "Полный номер карты не нужен в тестовом наборе."),
    "id": ("token", "Токен сохраняет повторы идентификатора без исходного номера."),
    "name": ("replace", "ФИО можно заменить вымышленным именем."),
    "phone": ("replace", "Замена использует тестовый телефонный префикс."),
    "email": ("replace", "Адрес заменяется тестовым на example.org."),
    "city": ("replace", "Город в сочетании с другими полями может выделить человека."),
    "date": ("year", "Год снижает точность даты и сохраняет хронологию."),
    "integer": ("bucket", "Группировка скрывает точное число и сохраняет диапазон."),
    "text": ("hash", "Хеширование скрывает содержание и сохраняет повторы."),
}


def inspect_column(name, values):
    header = name.casefold().replace("_", " ")
    hint = next((k for pattern, k in HEADERS if re.search(pattern, header)), None)
    nonempty = [v.strip() for v in values if v.strip()]
    signals = Counter()
    ambiguous = False
    for v in nonempty:
        kind = identify(v)
        if kind:
            signals[kind] += 1
        elif len(v) >= 10:
            # Treat unlabelled long numbers and identifiers embedded in prose
            # conservatively, even if a checksum is wrong.
            candidate = EMBEDDED.search(v)
            if candidate or "@" in v:
                ambiguous = True
                if candidate:
                    detected = identify(candidate.group())
                    if detected:
                        signals[detected] += 1

    n = len(nonempty)
    # A single accidental checksum among many numbers should not retype the column.
    detected = signals.most_common(1)[0][0] if signals else None
    strong = detected if detected and signals[detected] >= n * 0.6 else None
    if hint in DIRECT - {"id"}:
        kind = hint
    elif strong and (strong in DIRECT or not hint):
        kind = strong
    elif hint:
        kind = hint
    elif n and all(INTEGER.fullmatch(v) for v in nonempty):
        kind = "integer"
    else:
        kind = "text"
    action, reason = REASONS[kind]
    suspect = bool(SENSITIVE.search(header)) or (ambiguous and kind not in DIRECT)
    mixed = bool(set(signals) & DIRECT) and kind not in DIRECT
    if suspect or mixed:
        action, reason = (
            "suppress",
            "Возможно чувствительное содержимое. Проверьте столбец перед выгрузкой.",
        )
    if kind == "date" and action == "year":
        try:
            for v in set(nonempty):
                year(v)
        except ValueError:
            action, reason = (
                "hash",
                "Встречаются нестандартные даты. Хеширование скроет исходные строки.",
            )
    if kind == "integer" and (suspect or mixed):
        kind = "text"
    column = Column(name=name, type=kind, action=action)
    if kind == "integer" and n and not (suspect or mixed):
        nums = list(map(int, nonempty))
        column.low, column.high = min(nums), max(nums)
    direct = kind in DIRECT or suspect or mixed
    sensitive = direct or kind in ("date", "city") or bool(QUASI.search(header))
    categorical = (
        kind == "text"
        and len(set(nonempty)) <= 50
        and max(map(len, nonempty), default=0) <= 80
    )
    eligible = bool(
        n and not direct and (kind in ("city", "integer", "date") or categorical)
    )
    return column, {
        "sensitive": sensitive,
        "direct": direct,
        "header": hint == kind,
        "matches": signals.get(kind, 0),
        "signals": dict(signals),
        "nonempty": n,
        "action": action,
        "reason": reason,
        "eligible": eligible,
        "quasi": sensitive and not direct,
    }
