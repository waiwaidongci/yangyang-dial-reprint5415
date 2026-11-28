from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from src.constants.workflow import Decision, Role
from src.domain.project import issue_booklet
from src.models.booklet import Booklet, BookletClaim, BookletReview
from src.models.review import Review
from src.models.run import Run
from src.services.catalog import get_dataset
from src.utils.time import utc_stamp


def booklet_info(booklet, review):
    return {'id': booklet.id, 'version': booklet.version, 'run_id': booklet.run_id,
            'created_at': booklet.created_at, 'decision': review.decision if review else None}


def review_info(review):
    return {'booklet_id': review.booklet_id, 'decision': review.decision,
            'note': review.note, 'created_at': review.created_at}


def claim_info(claim, booklet):
    return {'booklet_id': booklet.id, 'version': booklet.version,
            'account_id': claim.account_id, 'created_at': claim.created_at}


def list_booklets(session, actor):
    statement = (select(Booklet, BookletReview)
                 .outerjoin(BookletReview, Booklet.id == BookletReview.booklet_id)
                 .order_by(Booklet.version.desc()).limit(100))
    if actor.role == Role.VIEWER:
        statement = statement.where(BookletReview.decision == Decision.APPROVED)
    return [booklet_info(booklet, review) for booklet, review in session.execute(statement)]


def get_booklet(session, booklet_id, actor):
    booklet = session.get(Booklet, booklet_id)
    review = session.get(BookletReview, booklet_id) if booklet else None
    if booklet is None or (actor.role == Role.VIEWER and (not review or review.decision != Decision.APPROVED)):
        raise LookupError('找不到可查看的编码册')
    claimed = session.scalar(select(BookletClaim).where(
        BookletClaim.booklet_id == booklet.id, BookletClaim.account_id == actor.id)) is not None
    return booklet, review, claimed


def issue(session, run_id, actor):
    run = session.get(Run, run_id)
    if run is None:
        raise LookupError('找不到运行')
    review = session.get(Review, run_id)
    if review is None or review.decision != Decision.APPROVED:
        raise HTTPException(409, '运行复核通过后才能出册')
    existing = session.scalar(select(Booklet).where(Booklet.run_id == run_id))
    if existing is not None:
        return booklet_info(existing, session.get(BookletReview, existing.id)), False
    result = issue_booklet(get_dataset(session, run.dataset_id).rows, run.settings)
    version = (session.scalar(select(func.max(Booklet.version))) or 0) + 1
    booklet = Booklet(version=version, run_id=run_id, created_by=actor.id,
                      created_at=utc_stamp(), result=result)
    session.add(booklet)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(select(Booklet).where(Booklet.run_id == run_id))
        if existing is None:
            raise HTTPException(409, '出册版本冲突，请重试')
        return booklet_info(existing, session.get(BookletReview, existing.id)), False
    return booklet_info(booklet, None), True


def review(session, booklet_id, payload, actor):
    booklet = session.get(Booklet, booklet_id)
    if booklet is None:
        raise LookupError('找不到编码册')
    if session.get(BookletReview, booklet_id):
        raise HTTPException(409, '仅可复核一次')
    entry = BookletReview(booklet_id=booklet_id, reviewer_id=actor.id, decision=payload.decision,
                          note=payload.note, created_at=utc_stamp())
    session.add(entry)
    session.commit()
    return review_info(entry)


def claim(session, actor):
    booklet = session.scalar(select(Booklet).order_by(Booklet.version.desc()).limit(1))
    if booklet is None:
        raise LookupError('尚未出册，请等待分析员出册')
    review = session.get(BookletReview, booklet.id)
    if review is None or review.decision != Decision.APPROVED:
        raise HTTPException(409, '新版编码册复核通过后才能领册，请稍候')
    existing = session.scalar(select(BookletClaim).where(
        BookletClaim.booklet_id == booklet.id, BookletClaim.account_id == actor.id))
    if existing is not None:
        return claim_info(existing, booklet), False
    entry = BookletClaim(booklet_id=booklet.id, account_id=actor.id, created_at=utc_stamp())
    session.add(entry)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(select(BookletClaim).where(
            BookletClaim.booklet_id == booklet.id, BookletClaim.account_id == actor.id))
        return claim_info(existing, booklet), False
    return claim_info(entry, booklet), True


def export_table(session, booklet_id, key, actor):
    booklet = session.get(Booklet, booklet_id)
    if booklet is None:
        raise LookupError('找不到编码册')
    review = session.get(BookletReview, booklet_id)
    if review is None or review.decision != Decision.APPROVED:
        raise HTTPException(409, '复核通过后可下载正式 CSV')
    claimed = session.scalar(select(BookletClaim).where(
        BookletClaim.booklet_id == booklet.id, BookletClaim.account_id == actor.id))
    if claimed is None:
        raise HTTPException(409, '请先领册，再下载编码册 CSV')
    for table in booklet.result['tables']:
        if table['key'] == key:
            return table
    raise LookupError('找不到结果表')
