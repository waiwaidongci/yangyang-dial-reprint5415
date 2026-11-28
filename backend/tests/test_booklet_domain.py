import pytest
from helpers import alignable_rows, make_rows

from src.domain.booklet import MAX_PENDING_BATCHES, issue_booklet
from src.domain.encoding import fit_history
from src.domain.fixtures import demo_rows
from src.domain.records import normalize_rows
from src.domain.reports import frozen_codebook


def table_of(result, key):
    return next(table for table in result['tables'] if table['key'] == key)


def test_alignable_booklet_weights_scaled_counts_and_encodings():
    result = issue_booklet(alignable_rows(), {})
    metrics = result['metrics']
    assert metrics['留用件数'] == 12
    assert metrics['留用批次数'] == 2
    assert metrics['舍去批次数'] == 1
    assert metrics['历史总件数'] == 24
    assert metrics['单件最大占比'] == 0.083333
    assert metrics['回退值（历史返印率）'] == 0.25

    roster = table_of(result, 'booklet_roster')['rows']
    assert [row['id'] for row in roster] == sorted(row['id'] for row in roster)
    assert all(row['share'] == 0.083333 for row in roster)
    assert all(row['scaled'] == 2.0 for row in roster)
    assert all(row['fallback_rate'] == 0.25 for row in roster)

    codebook = table_of(result, 'booklet_codebook')['rows']
    rates = {(row['feature'], row['code']): row for row in codebook}
    assert rates[('印版编号', 'DP-A')]['support'] == 12.0
    assert rates[('印版编号', 'DP-A')]['reprints'] == 3.0
    assert rates[('印版编号', 'DP-A')]['encoded_rate'] == 0.25
    assert rates[('油墨编号', 'INK-X')]['encoded_rate'] == 0.2
    assert rates[('油墨编号', 'INK-Y')]['encoded_rate'] == 0.3
    assert rates[('印版编号', '历史未见类别')]['encoded_rate'] == 0.25
    assert rates[('油墨编号', '历史未见类别')]['encoded_rate'] == 0.25

    batches = table_of(result, 'booklet_batches')['rows']
    decisions = {row['batch_id']: row for row in batches}
    assert decisions['DP-P01']['decision'] == '留用'
    assert decisions['DP-P02']['decision'] == '留用'
    assert decisions['DP-P03']['decision'] == '舍去'
    assert '历史未见类别' in decisions['DP-P03']['reason']


def test_codebook_matches_frozen_codebook_when_all_categories_retained():
    rows = alignable_rows()
    result = issue_booklet(rows, {})
    train = [row for row in normalize_rows(rows) if row['split'] == 'train']
    frozen = frozen_codebook(fit_history(train), 8.0)
    frozen_rates = {(row['feature'], row['code']): row['encoded_rate'] for row in frozen['rows']}
    for row in table_of(result, 'booklet_codebook')['rows']:
        assert row['encoded_rate'] == frozen_rates[(row['feature'], row['code'])]


def tied_history():
    # 印版 DP-A/DP-B 各 12 件，油墨 INK-X 16 件、INK-Y 8 件。
    train = [
        ("DP-T01", [("DP-A", "INK-X", 1), ("DP-A", "INK-X", 0), ("DP-B", "INK-X", 0), ("DP-B", "INK-Y", 0)]),
        ("DP-T02", [("DP-A", "INK-X", 0), ("DP-A", "INK-X", 1), ("DP-B", "INK-X", 0), ("DP-B", "INK-Y", 0)]),
        ("DP-T03", [("DP-A", "INK-X", 0), ("DP-A", "INK-X", 0), ("DP-B", "INK-X", 1), ("DP-B", "INK-Y", 0)]),
        ("DP-T04", [("DP-A", "INK-X", 0), ("DP-A", "INK-X", 0), ("DP-B", "INK-X", 0), ("DP-B", "INK-Y", 1)]),
        ("DP-T05", [("DP-A", "INK-Y", 0), ("DP-A", "INK-Y", 0), ("DP-B", "INK-X", 0), ("DP-B", "INK-X", 0)]),
        ("DP-T06", [("DP-A", "INK-Y", 0), ("DP-A", "INK-Y", 1), ("DP-B", "INK-X", 0), ("DP-B", "INK-X", 0)]),
    ]
    holdout = [("DP-V01", [("DP-A", "INK-X", 0), ("DP-B", "INK-Y", 1)])]
    return train, holdout


def kept_batches(result):
    return [row['batch_id'] for row in table_of(result, 'booklet_batches')['rows'] if row['decision'] == '留用']


def test_equal_count_takes_earliest_batch_order():
    train, holdout = tied_history()
    # 单批均可对齐（占比 1.0，单件恰一成）；任意组合因印版集与油墨集目标冲突而不可行。
    pending = [("DP-P01", [("DP-A", "INK-X", None)] * 10), ("DP-P02", [("DP-B", "INK-Y", None)] * 10)]
    result = issue_booklet(make_rows(train, holdout, pending), {})
    assert kept_batches(result) == ['DP-P01']
    roster = table_of(result, 'booklet_roster')['rows']
    assert all(row['share'] == 0.1 for row in roster)

    swapped = [("DP-P01", [("DP-B", "INK-Y", None)] * 10), ("DP-P02", [("DP-A", "INK-X", None)] * 10)]
    result = issue_booklet(make_rows(train, holdout, swapped), {})
    assert kept_batches(result) == ['DP-P01']


def test_three_way_tie_and_more_pieces_win():
    # 印版 DP-A/DP-B/DP-C 各 8 件（两两组合目标 0.5/0.5），油墨 INK-X 12、INK-Y 8、INK-Z 4，
    # 任意两个油墨类别的目标都不是 0.5/0.5，单细胞批次两两合并必然矛盾。
    layout = [
        ("DP-A", "INK-X"), ("DP-A", "INK-X"), ("DP-A", "INK-X"), ("DP-A", "INK-Y"),
        ("DP-A", "INK-X"), ("DP-A", "INK-X"), ("DP-A", "INK-Y"), ("DP-A", "INK-Y"),
        ("DP-B", "INK-X"), ("DP-B", "INK-X"), ("DP-B", "INK-X"), ("DP-B", "INK-Y"),
        ("DP-B", "INK-X"), ("DP-B", "INK-Y"), ("DP-B", "INK-Y"), ("DP-B", "INK-Z"),
        ("DP-C", "INK-X"), ("DP-C", "INK-X"), ("DP-C", "INK-Y"), ("DP-C", "INK-Y"),
        ("DP-C", "INK-Z"), ("DP-C", "INK-Z"), ("DP-C", "INK-X"), ("DP-C", "INK-Z"),
    ]
    train = []
    for batch in range(6):
        pieces = [(plate, ink, int(index % 8 == 0)) for index, (plate, ink) in enumerate(layout[batch * 4:batch * 4 + 4])]
        train.append((f"DP-T{batch + 1:02d}", pieces))
    holdout = [("DP-V01", [("DP-A", "INK-X", 0), ("DP-B", "INK-Y", 1)])]
    # 三批各自可行且两两、三批合并均冲突，三方并列取批号序最前。
    pending = [
        ("DP-P01", [("DP-A", "INK-X", None)] * 10),
        ("DP-P02", [("DP-B", "INK-Y", None)] * 10),
        ("DP-P03", [("DP-C", "INK-Z", None)] * 10),
    ]
    result = issue_booklet(make_rows(train, holdout, pending), {})
    assert kept_batches(result) == ['DP-P01']

    # 两批同类可合并为 20 件，件数多者优先于批号序。
    train_rows, holdout_rows = tied_history()
    pending = [
        ("DP-P01", [("DP-A", "INK-X", None)] * 10),
        ("DP-P02", [("DP-A", "INK-X", None)] * 10),
        ("DP-P03", [("DP-B", "INK-Y", None)] * 10),
    ]
    result = issue_booklet(make_rows(train_rows, holdout_rows, pending), {})
    assert kept_batches(result) == ['DP-P01', 'DP-P02']
    assert result['metrics']['留用件数'] == 20


def test_min_norm_weights_spread_within_category():
    train = [
        ("DP-T01", [("DP-A", "INK-X", 1)] * 3 + [("DP-A", "INK-X", 0)]),
        ("DP-T02", [("DP-A", "INK-X", 1)] * 3 + [("DP-A", "INK-X", 0)]),
        ("DP-T03", [("DP-A", "INK-X", 1)] * 3 + [("DP-A", "INK-X", 0)]),
        ("DP-T04", [("DP-A", "INK-X", 0)] * 2 + [("DP-B", "INK-X", 0)] * 2),
        ("DP-T05", [("DP-A", "INK-X", 0)] * 2 + [("DP-B", "INK-X", 0)] * 2),
        ("DP-T06", [("DP-A", "INK-X", 0)] * 2 + [("DP-B", "INK-X", 0)] * 2),
    ]
    holdout = [("DP-V01", [("DP-A", "INK-X", 0), ("DP-A", "INK-X", 1)])]
    pending = [("DP-P01", [("DP-A", "INK-X", None)] * 8 + [("DP-B", "INK-X", None)] * 4)]
    result = issue_booklet(make_rows(train, holdout, pending), {})
    roster = table_of(result, 'booklet_roster')['rows']
    shares = {row['plate_code']: row['share'] for row in roster}
    assert shares == {'DP-A': 0.09375, 'DP-B': 0.0625}
    scaled = {row['plate_code']: row['scaled'] for row in roster}
    assert scaled == {'DP-A': 2.25, 'DP-B': 1.5}
    codebook = table_of(result, 'booklet_codebook')['rows']
    rates = {row['code']: row for row in codebook if row['feature'] == '印版编号'}
    assert rates['DP-A']['support'] == 18.0
    assert rates['DP-A']['encoded_rate'] == 0.461538
    assert rates['DP-B']['support'] == 6.0
    assert rates['DP-B']['encoded_rate'] == 0.214286


def test_demo_dataset_is_not_alignable_after_material_change():
    with pytest.raises(ValueError, match='一批也对不齐，本次不出册'):
        issue_booklet(demo_rows(), {})


def test_no_pending_means_no_booklet():
    train, holdout = tied_history()
    with pytest.raises(ValueError, match='未导入待检首件'):
        issue_booklet(make_rows(train, holdout, []), {})


def test_all_unseen_batches_mean_no_booklet():
    train, holdout = tied_history()
    pending = [("DP-P01", [("DP-NEW", "INK-X", None)] * 6)]
    with pytest.raises(ValueError, match='均含历史未见类别，一批也对不齐'):
        issue_booklet(make_rows(train, holdout, pending), {})


def test_too_few_pieces_cannot_reach_full_share():
    train, holdout = tied_history()
    pending = [("DP-P01", [("DP-A", "INK-X", None)] * 9)]
    with pytest.raises(ValueError, match='一批也对不齐，本次不出册'):
        issue_booklet(make_rows(train, holdout, pending), {})


def test_batch_limit_is_enforced():
    train, holdout = tied_history()
    pending = [(f"DP-P{index:02d}", [("DP-A", "INK-X", None)]) for index in range(1, MAX_PENDING_BATCHES + 2)]
    with pytest.raises(ValueError, match='请分批出册'):
        issue_booklet(make_rows(train, holdout, pending), {})
