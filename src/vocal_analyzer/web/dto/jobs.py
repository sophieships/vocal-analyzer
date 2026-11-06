"""Active analyses available for a page to follow."""

from pydantic import Field

from vocal_analyzer.web.dto._base import BaseDTO


class ActiveJobView(BaseDTO):
    id: str
    name: str
    phase: str
    fraction: float = Field(ge=0, le=1)
    session_id: str


class ActiveJobList(BaseDTO):
    items: tuple[ActiveJobView, ...]
