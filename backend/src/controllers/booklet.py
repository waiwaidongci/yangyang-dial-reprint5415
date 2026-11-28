from fastapi.responses import Response

from src.services.booklets import booklet_info, export_table, get_booklet, review_info
from src.utils.csv_files import write_rows


def booklet_detail(session, booklet_id, actor):
    booklet, review, claimed = get_booklet(session, booklet_id, actor)
    return {**booklet_info(booklet, review), 'claimed': claimed, 'result': booklet.result,
            'review': review_info(review) if review else None}


def booklet_csv(session, booklet_id, key, actor):
    table = export_table(session, booklet_id, key, actor)
    return Response(write_rows(table['columns'], table['rows']), media_type='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="booklet-{booklet_id}-{table["key"]}.csv"'})
