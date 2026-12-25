"""Shared reporting-only cleanup of Creo model names."""
import re
from typing import Any


def clean_model_name(value: Any) -> str:
    """Remove complete angle-bracket annotations without changing the model suffix.

    Keep unmatched angle brackets intact rather than guessing what they mean.
    """
    name = "" if value is None else str(value).strip()
    while True:
        cleaned = re.sub(r"<[^<>]*>", "", name)
        if cleaned == name:
            return cleaned.strip()
        name = cleaned
