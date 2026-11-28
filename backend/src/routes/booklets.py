from fastapi import APIRouter, Response

from src.controllers.booklet import booklet_csv, booklet_detail
from src.controllers.dependencies import Actor, Admin, Db
from src.schemas.booklets import BookletInfo, BookletReviewCreate, BookletReviewInfo, ClaimInfo
from src.services import booklets

router = APIRouter(prefix='/booklets')


@router.get('', response_model=list[BookletInfo])
def list_all(session: Db, actor: Actor):
    return booklets.list_booklets(session, actor)


@router.post('/claim', response_model=ClaimInfo, status_code=201)
def claim(session: Db, actor: Actor, response: Response):
    info, created = booklets.claim(session, actor)
    if not created:
        response.status_code = 200
    return info


@router.get('/{booklet_id}')
def detail(booklet_id: int, session: Db, actor: Actor):
    return booklet_detail(session, booklet_id, actor)


@router.post('/{booklet_id}/review', response_model=BookletReviewInfo, status_code=201)
def review(booklet_id: int, payload: BookletReviewCreate, session: Db, actor: Admin):
    return booklets.review(session, booklet_id, payload, actor)


@router.get('/{booklet_id}/export/{key}')
def export(booklet_id: int, key: str, session: Db, actor: Actor):
    return booklet_csv(session, booklet_id, key, actor)
