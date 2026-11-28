"""Shared row builders for booklet tests."""


def make_rows(train, holdout, pending):
    rows = []
    for split, spec in (("train", train), ("holdout", holdout), ("pending", pending)):
        for batch_id, pieces in spec:
            for index, (plate, ink, reprint) in enumerate(pieces, start=1):
                rows.append({
                    "id": f"{batch_id}-{index:02d}",
                    "batch_id": batch_id,
                    "split": split,
                    "plate_code": plate,
                    "ink_code": ink,
                    "reprint": reprint,
                })
    return rows


def csv_text(rows):
    columns = ("id", "batch_id", "split", "plate_code", "ink_code", "reprint")
    lines = [",".join(columns)]
    for row in rows:
        lines.append(",".join("" if row[key] is None else str(row[key]) for key in columns))
    return "\n".join(lines) + "\n"


# 历史 24 件：印版 DP-A/DP-B 各 12 件（各返印 3 件），油墨 INK-X 12 件返印 2 件、INK-Y 12 件返印 4 件。
ALIGNABLE_TRAIN = [
    ("DP-T01", [("DP-A", "INK-X", 0), ("DP-A", "INK-Y", 0), ("DP-B", "INK-X", 0), ("DP-B", "INK-Y", 1)]),
    ("DP-T02", [("DP-A", "INK-X", 0), ("DP-A", "INK-Y", 1), ("DP-B", "INK-X", 0), ("DP-B", "INK-Y", 0)]),
    ("DP-T03", [("DP-A", "INK-X", 0), ("DP-A", "INK-Y", 0), ("DP-B", "INK-X", 1), ("DP-B", "INK-Y", 0)]),
    ("DP-T04", [("DP-A", "INK-X", 1), ("DP-A", "INK-Y", 0), ("DP-B", "INK-X", 0), ("DP-B", "INK-Y", 0)]),
    ("DP-T05", [("DP-A", "INK-X", 0), ("DP-A", "INK-Y", 0), ("DP-B", "INK-X", 0), ("DP-B", "INK-Y", 1)]),
    ("DP-T06", [("DP-A", "INK-X", 0), ("DP-A", "INK-Y", 1), ("DP-B", "INK-X", 0), ("DP-B", "INK-Y", 0)]),
]

ALIGNABLE_HOLDOUT = [("DP-V01", [("DP-A", "INK-X", 0), ("DP-B", "INK-Y", 1)])]

# DP-P01 与 DP-P02 可对齐（各 6 件，印版油墨各半）；DP-P03 含历史未见类别。
ALIGNABLE_PENDING = [
    ("DP-P01", [("DP-A", "INK-X", None), ("DP-A", "INK-Y", None), ("DP-B", "INK-X", None),
                ("DP-B", "INK-Y", None), ("DP-A", "INK-X", None), ("DP-B", "INK-Y", None)]),
    ("DP-P02", [("DP-A", "INK-Y", None), ("DP-B", "INK-X", None), ("DP-A", "INK-X", None),
                ("DP-B", "INK-Y", None), ("DP-A", "INK-Y", None), ("DP-B", "INK-X", None)]),
    ("DP-P03", [("DP-NEW", "INK-X", None), ("DP-NEW", "INK-X", None),
                ("DP-A", "INK-NEW", None), ("DP-A", "INK-NEW", None)]),
]


def alignable_rows():
    return make_rows(ALIGNABLE_TRAIN, ALIGNABLE_HOLDOUT, ALIGNABLE_PENDING)
