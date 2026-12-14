import random
from datetime import date, timedelta

from src.core.dependencies import resolve
from src.core.schema import Plan


def generate(c, rng):
    options = [s.strip() for s in c.choices.split(",") if s.strip()]
    pick = rng.choice
    if c.type in {"inn", "snils", "passport", "card"}:
        return lambda i: f"TEST-{c.type.upper()}-{i:07d}"
    if c.type == "catalog":
        return lambda i: c.examples[(i - 1) % len(c.examples)]
    if c.type == "name":

        def person(i):
            female = rng.randrange(2)
            surname = pick(
                [
                    "Иванов",
                    "Смирнов",
                    "Петров",
                    "Кузнецов",
                    "Попов",
                    "Орлов",
                    "Волков",
                    "Белов",
                    "Соколов",
                    "Морозов",
                    "Зайцев",
                ]
            )
            first = pick(
                (
                    "Алексей Иван Олег Антон Пётр Михаил Егор Илья",
                    "Анна Мария Вера Ирина Ольга Елена Дарья Юлия",
                )[female].split()
            )
            middle = (
                pick(["Иван", "Петр", "Олег", "Роман", "Семён", "Антон"])
                + ("ович", "овна")[female]
            )
            return surname + ("а" if female else "") + " " + first + " " + middle

        return person
    return {
        "id": lambda i: i,
        "phone": lambda i: (
            f"+7 000 {rng.randrange(1000):03} {rng.randrange(100):02} {rng.randrange(100):02}"
        ),
        "email": lambda i: f"user{i}.{rng.randrange(10000)}@example.org",
        "city": lambda i: pick(
            (
                "Москва",
                "Казань",
                "Тула",
                "Омск",
                "Самара",
                "Уфа",
                "Санкт-Петербург",
                "Пермь",
                "Воронеж",
            )
        ),
        "integer": lambda i: rng.randint(c.low, c.high),
        "category": lambda i: pick(options),
        "date": lambda i: str(date(1970, 1, 1) + timedelta(days=rng.randrange(20089))),
        "text": lambda i: f"Значение {rng.randrange(10**8):08}",
    }[c.type]


def generate_rows(plan: Plan, progress=None):
    rng = random.Random(plan.seed)
    rules = resolve(plan.columns)
    functions = [generate(c, rng) if c.type != "lookup" else None for c in plan.columns]
    size = next((len(c.examples) for c in plan.columns if c.type == "catalog"), 0)
    order = list(range(1, size + 1))
    rows = []
    for index in range(plan.rows):
        if progress and index % 512 == 0:
            progress(index / plan.rows)
        # One permutation per cycle keeps all linked fields aligned.
        if size and index % size == 0:
            rng.shuffle(order)
        row = [
            make(order[index % size] if col.type == "catalog" else index + 1)
            if make
            else None
            for col, make in zip(plan.columns, functions)
        ]
        for child, parent, mapping in rules:
            row[child] = rng.choice(mapping[row[parent]])
        rows.append(row)
    return rows
