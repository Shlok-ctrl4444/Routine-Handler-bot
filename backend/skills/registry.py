"""Which skill each of Dynamis's stones holds. To move a skill to another finger, change its line here; to add one, fill an empty line.
How the stones look is in frontend/src/dynamis/gems.ts."""
from pathlib import Path

from backend.skills.framework import Gem, Registry

GEMS = (
    Gem("thumb"),
    Gem("index", "quant", "QUANT", "Market data, statistics, strategies and risk, worked out in Python on this computer.",
        "backend.skills.quant.skill:Quant", where=("laptop",), may=("folder", "passwords", "internet")),
    Gem("middle"),
    Gem("ring"),
    Gem("little"),
)


def for_laptop(data: Path) -> Registry:
    from backend.brain.cloud import PasswordStore
    return Registry(GEMS, "laptop", data, PasswordStore)


def for_phone() -> Registry:
    return Registry(GEMS, "phone")
