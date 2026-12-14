from datetime import datetime

from pydantic import BaseModel


class BookmarkState(BaseModel):
    deal_id: str
    bookmarked: bool
    bookmarked_at: datetime | None = None
