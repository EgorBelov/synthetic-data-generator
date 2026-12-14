import hmac
import random
import secrets

from src.core.schema import Plan
from src.generation.engine import generate


def anonymize(plan: Plan, source):
    rng = random.Random(secrets.randbits(128))

    def transform(c):
        make = generate(c, rng)
        key = secrets.token_bytes(32)
        mapping = {}

        def apply(value):
            if not value or c.action == "keep":
                return value
            if c.action == "mask":
                return "***"
            if c.action == "hash":
                return hmac.digest(key, value.encode(), "sha256").hex()
            if value not in mapping:
                mapping[value] = (
                    secrets.token_hex(10) if c.type == "id" else make(len(mapping) + 1)
                )
            return mapping[value]

        return apply

    functions = [transform(c) for c in plan.columns]
    return [[f(x) for f, x in zip(functions, row)] for row in source]
