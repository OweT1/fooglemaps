from dataclasses import dataclass
from uuid import UUID


@dataclass
class DealDedupeResult:
    duplicate: bool
    matched_deal_id: UUID | None = None
    reason: str = ""
    confidence: str | None = None
    candidates_checked: int = 0
    llm_called: bool = False
