from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

Entry = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\r\n]+$"
    ),
]


class Column(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: Literal[
        "id",
        "name",
        "email",
        "phone",
        "city",
        "integer",
        "date",
        "category",
        "text",
        "catalog",
    ]
    action: Literal["replace", "mask", "hash", "keep"] = "replace"
    low: int = Field(0, ge=-(10**12), le=10**12)
    high: int = Field(100, ge=-(10**12), le=10**12)
    choices: str = Field("A, B, C", max_length=4096)
    examples: list[Entry] = Field(default_factory=list, max_length=256)


class Plan(BaseModel):
    rows: int = Field(100, ge=1, le=100000)
    seed: int = 42
    columns: list[Column] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def check(self):
        names = [c.name.strip() for c in self.columns]
        if len(set(names)) != len(names) or not all(names):
            raise ValueError()
        if self.rows * len(names) > 1500000:
            raise ValueError()
        for c in self.columns:
            if c.low > c.high or not any(x.strip() for x in c.choices.split(",")):
                raise ValueError()
        sizes = {len(c.examples) for c in self.columns if c.type == "catalog"}
        if 0 in sizes or len(sizes) > 1:
            raise ValueError("Справочники должны быть непустыми и одинаковой длины")
        return self
