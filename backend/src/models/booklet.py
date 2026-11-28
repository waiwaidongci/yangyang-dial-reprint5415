from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.config.database import Base


class Booklet(Base):
    __tablename__ = 'booklets'

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(unique=True)
    run_id: Mapped[int] = mapped_column(ForeignKey('analysis_runs.id'), unique=True)
    created_by: Mapped[int] = mapped_column(ForeignKey('accounts.id'))
    created_at: Mapped[str] = mapped_column(String(32))
    result: Mapped[dict] = mapped_column(JSON)


class BookletReview(Base):
    __tablename__ = 'booklet_reviews'

    booklet_id: Mapped[int] = mapped_column(ForeignKey('booklets.id'), primary_key=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey('accounts.id'))
    decision: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(32))


class BookletClaim(Base):
    __tablename__ = 'booklet_claims'
    __table_args__ = (UniqueConstraint('booklet_id', 'account_id'),)

    id: Mapped[int] = mapped_column(primary_key=True)
    booklet_id: Mapped[int] = mapped_column(ForeignKey('booklets.id'), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('accounts.id'), index=True)
    created_at: Mapped[str] = mapped_column(String(32))
