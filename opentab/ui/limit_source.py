"""Shared limit source picker for graph creation and editing."""
from PyQt6.QtWidgets import QComboBox


def limit_source(ws, grouped, selected=None, ordered=False):
    box = QComboBox()
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(10)
    box.addItem('Manual', (None, False))
    box.setToolTip('Manual: type a value or list. Group rows: match limits to worksheet groups. '
                   'Display order: one shared value or one per displayed group, left to right.')
    for i, col in enumerate(ws.cols):
        if not col.numeric:
            continue
        label = f'C{i+1} · {ws.col_label(i)}'
        for by_order in ([False, True] if grouped else [False]):
            suffix = (' · display order' if by_order else ' · group rows') if grouped else ''
            box.addItem(label + suffix, (i, by_order))
            if selected == i and (not grouped or by_order == ordered):
                box.setCurrentIndex(box.count() - 1)
    if selected is not None and box.currentIndex() == 0:
        box.addItem('Column unavailable', (-1, False))
        box.setCurrentIndex(box.count() - 1)
    return box
