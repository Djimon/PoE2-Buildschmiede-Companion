"""Checklist-backed instructions shared by the campaign focus routes."""
from dataclasses import dataclass


@dataclass(frozen=True)
class FocusStep:
    text: tuple[str, str, str]
    check: str | None = None
    destination: str | None = None
    blocks_exit: bool = False
    leaves_area: bool = False


def step(de, hybrid, en, *, check=None, to=None, blocks_exit=False, leaves_area=False):
    return FocusStep((de, hybrid, en), check, to, blocks_exit, leaves_area or bool(to))
