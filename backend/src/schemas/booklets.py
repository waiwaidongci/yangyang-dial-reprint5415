from pydantic import BaseModel, ConfigDict, Field

from src.constants.workflow import Decision


class BookletInfo(BaseModel):
    id: int
    version: int
    run_id: int
    created_at: str
    decision: str | None


class BookletReviewCreate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    decision: Decision
    note: str = Field(min_length=4, max_length=1000)


class BookletReviewInfo(BookletReviewCreate):
    booklet_id: int
    created_at: str


class ClaimInfo(BaseModel):
    booklet_id: int
    version: int
    account_id: int
    created_at: str
