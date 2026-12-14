"""Resolve conditional generators once, before producing any rows."""

from graphlib import CycleError, TopologicalSorter


class DependencyError(ValueError):
    pass


def resolve(columns):
    positions = {c.name: i for i, c in enumerate(columns)}
    graph = TopologicalSorter()
    for c in columns:
        if c.type == "lookup":
            if c.depends_on not in positions:
                raise DependencyError(
                    f"Для «{c.name}» выберите существующий исходный столбец."
                )
            graph.add(c.name, c.depends_on)
    try:
        order = list(graph.static_order())
    except CycleError as exc:
        raise DependencyError(
            "Циклическая зависимость: " + " → ".join(exc.args[1])
        ) from None

    domains = {}
    rules = []
    for name in order:
        index = positions[name]
        c = columns[index]
        if c.type == "category":
            domains[name] = {x.strip() for x in c.choices.split(",") if x.strip()}
        elif c.type == "catalog":
            domains[name] = set(c.examples)
        elif c.type == "lookup":
            keys = domains[c.depends_on]
            missing = keys.difference(c.mapping)
            if missing:
                raise DependencyError(
                    f"В «{name}» нет правила для «{min(missing)}» из «{c.depends_on}»."
                )
            domains[name] = {value for key in keys for value in c.mapping[key]}
            rules.append((index, positions[c.depends_on], c.mapping))
        else:
            raise DependencyError(
                f"Для «{name}» выберите тип «Категория», «Справочник» или «Зависимое поле»."
            )
    return rules
