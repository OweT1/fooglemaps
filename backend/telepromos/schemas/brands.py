from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from telepromos.models import DealBrand


@dataclass
class BrandResolution:
    brand: DealBrand
    matched: bool
    similarity: float | None = None
    reason: str = ""
    used_llm: bool = False
