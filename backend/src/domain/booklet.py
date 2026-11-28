"""按待检件用料比例出册：整批取舍、同一套历史权重对齐与折算编码。"""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from .encoding import TargetCount, fit_history, smoothed_rate
from .records import normalize_rows
from .reports import table
from .settings import FEATURES, FIELDS, parse_settings

MAX_SHARE = 0.1  # 单件最多占一成
MAX_PENDING_BATCHES = 20  # 整批取舍的组合搜索上限
TOLERANCE = 1e-9

ROSTER_LABELS = {
    "position": "出册顺序",
    "id": FIELDS["id"],
    "batch_id": FIELDS["batch_id"],
    "plate_code": FIELDS["plate_code"],
    "ink_code": FIELDS["ink_code"],
    "share": "用料占比",
    "scaled": "折算件数",
    "plate_code_rate": "印版编码",
    "ink_code_rate": "油墨编码",
    "fallback_rate": "回退值",
}

CODEBOOK_LABELS = {
    "feature": "类别字段",
    "code": "类别编号",
    "pieces": "留用件数",
    "support": "折算件数",
    "reprints": "折算返印件数",
    "reference_rate": "回退值",
    "encoded_rate": "平滑编码",
}

BATCH_LABELS = {
    "batch_id": FIELDS["batch_id"],
    "pieces": "首件数",
    "decision": "整批取舍",
    "reason": "判定依据",
}


@dataclass(frozen=True)
class PendingBatch:
    batch_id: str
    rows: tuple

    @property
    def size(self) -> int:
        return len(self.rows)


def alignment_matrix(pieces: list[dict], history) -> tuple:
    """等式约束：总权重为 1，且每个留用类别的权重和等于其历史用料占比。"""
    rows = [np.ones(len(pieces))]
    targets = [1.0]
    for field in FEATURES:
        codes = sorted({row[field] for row in pieces})
        retained = sum(history.categories[(field, code)].rows for code in codes)
        for code in codes:
            share = history.categories[(field, code)].rows / retained
            rows.append(np.array([row[field] == code for row in pieces], dtype=float))
            targets.append(share)
    return np.array(rows), np.array(targets)


def solve_weights(pieces: list[dict], history):
    """返回偏离均分平方和最小且单件不超过一成的对齐权重；对不齐返回 None。"""
    count = len(pieces)
    if count * MAX_SHARE < 1.0 - TOLERANCE:
        return None  # 一成上限下至少需要十件
    matrix, targets = alignment_matrix(pieces, history)
    for row, target in zip(matrix[1:], targets[1:]):
        if target > row.sum() * MAX_SHARE + TOLERANCE:
            return None  # 某类别件数不足以在一成上限内承担其历史占比
    uniform = np.full(count, 1.0 / count)
    fixed: dict[int, float] = {}
    for _ in range(10 * count + 50):
        free = [index for index in range(count) if index not in fixed]
        sub = matrix[:, free]
        rhs = targets.copy()
        if fixed:
            bound = sorted(fixed)
            rhs = targets - matrix[:, bound] @ np.array([fixed[index] for index in bound])
        lambdas, *_ = np.linalg.lstsq(sub @ sub.T, rhs - sub @ uniform[free], rcond=None)
        candidate = uniform[free] + sub.T @ lambdas
        if np.linalg.norm(sub @ candidate - rhs, ord=np.inf) > 1e-7:
            return None  # 等式约束不一致，占比无法对齐
        weights = np.empty(count)
        weights[free] = candidate
        for index, value in fixed.items():
            weights[index] = value
        over = [(index, weight) for index, weight in zip(free, candidate) if weight > MAX_SHARE + TOLERANCE]
        under = [(index, weight) for index, weight in zip(free, candidate) if weight < -TOLERANCE]
        if not over and not under:
            gradient = 2 * (weights - uniform - matrix.T @ lambdas)
            release = next((index for index, value in fixed.items()
                            if (value > 0 and gradient[index] > TOLERANCE)
                            or (value == 0 and gradient[index] < -TOLERANCE)), None)
            if release is None:
                return weights
            del fixed[release]
        elif over:
            fixed[max(over, key=lambda pair: pair[1])[0]] = MAX_SHARE
        else:
            fixed[min(under, key=lambda pair: pair[1])[0]] = 0.0
    return None


def select_alignment(batches: list[PendingBatch], history):
    """留用件数最多的整批组合，同数取批号序最前；返回 (组合, 权重) 或 None。"""
    if len(batches) > MAX_PENDING_BATCHES:
        raise ValueError(f"待检批次超过 {MAX_PENDING_BATCHES} 个，请分批出册。")
    sizes = [batch.size for batch in batches]
    suffix = [0] * (len(batches) + 1)
    for index in range(len(batches) - 1, -1, -1):
        suffix[index] = suffix[index + 1] + sizes[index]
    best = None  # (key, 下标组合, 权重)，key = (-留用件数, 批号序下标元组)

    def visit(index: int, count: int, chosen: list[int]):
        nonlocal best
        if best is not None:
            best_count, best_order = -best[0][0], best[0][1]
            if count + suffix[index] < best_count:
                return
            if count + suffix[index] == best_count and tuple(chosen) > best_order[:len(chosen)]:
                return
        if index == len(batches):
            if count == 0:
                return
            key = (-count, tuple(chosen))
            if best is not None and key >= best[0]:
                return
            pieces = [row for i in chosen for row in batches[i].rows]
            weights = solve_weights(pieces, history)
            if weights is not None:
                best = (key, list(chosen), weights)
            return
        visit(index + 1, count + sizes[index], [*chosen, index])
        visit(index + 1, count, chosen)

    visit(0, 0, [])
    if best is None:
        return None
    return [batches[index] for index in best[1]], best[2]


def codebook_rows(pieces: list[dict], history, smoothing: float) -> tuple[list[dict], dict]:
    """按折算件数计算各类别的平滑编码；历史未见类别给出回退值。"""
    rows = []
    encodings = {}
    total = history.total.rows
    for field in FEATURES:
        codes = sorted({row[field] for row in pieces})
        retained = sum(history.categories[(field, code)].rows for code in codes)
        rows.append({
            "feature": FIELDS[field], "code": "历史未见类别", "pieces": 0,
            "support": 0.0, "reprints": 0.0,
            "reference_rate": round(history.prior, 6), "encoded_rate": round(history.prior, 6),
        })
        for code in codes:
            count = history.categories[(field, code)]
            support = count.rows / retained * total
            positives = count.positives / retained * total
            rate = smoothed_rate(TargetCount(support, positives), history.prior, smoothing)
            encodings[(field, code)] = rate
            rows.append({
                "feature": FIELDS[field], "code": code,
                "pieces": sum(row[field] == code for row in pieces),
                "support": round(support, 6), "reprints": round(positives, 6),
                "reference_rate": round(history.prior, 6), "encoded_rate": round(rate, 6),
            })
    return rows, encodings


def issue_booklet(rows: list[dict], settings: dict) -> dict:
    options = parse_settings(settings)
    ordered = sorted(normalize_rows(rows), key=lambda row: row["id"])
    train = [row for row in ordered if row["split"] == "train"]
    pending = [row for row in ordered if row["split"] == "pending"]
    if not pending:
        raise ValueError("本次未导入待检首件，无法出册。")
    history = fit_history(train)
    grouped = defaultdict(list)
    for row in pending:
        grouped[row["batch_id"]].append(row)
    candidates = []
    dropped = []
    for batch_id in sorted(grouped):
        group = tuple(sorted(grouped[batch_id], key=lambda row: row["id"]))
        unseen = sorted({
            f"{FIELDS[field]} {row[field]}"
            for row in group
            for field in FEATURES
            if (field, row[field]) not in history.categories
        })
        if unseen:
            dropped.append({"batch_id": batch_id, "pieces": len(group),
                            "reason": "含历史未见类别：" + "、".join(unseen)})
        else:
            candidates.append(PendingBatch(batch_id, group))
    if not candidates:
        raise ValueError("待检批均含历史未见类别，一批也对不齐，本次不出册。")
    alignment = select_alignment(candidates, history)
    if alignment is None:
        raise ValueError("留用组合在单件一成上限内无法对齐历史用料权重，一批也对不齐，本次不出册。")
    selected, weights = alignment
    pieces = [row for batch in selected for row in batch.rows]
    total = history.total.rows
    scaled = weights * total
    codebook, encodings = codebook_rows(pieces, history, options["smoothing"])
    roster = [
        {
            "position": position,
            "id": row["id"],
            "batch_id": row["batch_id"],
            "plate_code": row["plate_code"],
            "ink_code": row["ink_code"],
            "share": round(float(share), 6),
            "scaled": round(float(folded), 6),
            "plate_code_rate": round(encodings[("plate_code", row["plate_code"])], 6),
            "ink_code_rate": round(encodings[("ink_code", row["ink_code"])], 6),
            "fallback_rate": round(history.prior, 6),
        }
        for position, (row, share, folded) in enumerate(zip(pieces, weights, scaled), start=1)
    ]
    kept = {batch.batch_id for batch in selected}
    batch_rows = [
        {
            "batch_id": batch.batch_id,
            "pieces": batch.size,
            "decision": "留用" if batch.batch_id in kept else "舍去",
            "reason": "整批留用，按历史用料权重对齐" if batch.batch_id in kept else "留用件数最多的对齐组合之外，整批舍去",
        }
        for batch in candidates
    ]
    batch_rows += [{"batch_id": entry["batch_id"], "pieces": entry["pieces"],
                    "decision": "舍去", "reason": entry["reason"]} for entry in dropped]
    batch_rows.sort(key=lambda row: row["batch_id"])
    dropped_count = len(batch_rows) - len(selected)
    metrics = {
        "留用件数": len(pieces),
        "留用批次数": len(selected),
        "舍去批次数": dropped_count,
        "历史总件数": total,
        "单件最大占比": round(float(weights.max()), 6),
        "回退值（历史返印率）": round(history.prior, 6),
    }
    summary = (
        f"留用 {len(selected)} 个待检批共 {len(pieces)} 件，按同一套历史用料权重对齐，"
        f"单件最大占比 {metrics['单件最大占比']:.4f}；折成 {total} 件历史总量计算编码与回退值。"
        f"舍去 {dropped_count} 个待检批。"
    )
    warnings = ["留用件的印版和油墨占比按同一套历史权重对齐，单件最多占一成；折算件数仅用于本次编码与回退值。"]
    if dropped:
        warnings.append("含历史未见类别的待检批整批舍去：" + "、".join(entry["batch_id"] for entry in dropped) + "。")
    if len(selected) < len(candidates):
        warnings.append("未进入留用组合的待检批整批舍去："
                        + "、".join(batch.batch_id for batch in candidates if batch.batch_id not in kept) + "。")
    return {
        "summary": summary,
        "metrics": metrics,
        "tables": [
            table("booklet_roster", "留用首件用料名册", ROSTER_LABELS, roster),
            table("booklet_codebook", "用料比例编码册", CODEBOOK_LABELS, codebook),
            table("booklet_batches", "待检批取舍明细", BATCH_LABELS, batch_rows),
        ],
        "warnings": warnings,
    }
