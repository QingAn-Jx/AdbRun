"""供 QML 使用的自检项列表模型。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Property, Signal


class SelfCheckListModel(QAbstractListModel):
    ItemIdRole = Qt.UserRole + 1
    NameRole = Qt.UserRole + 2
    CommandRole = Qt.UserRole + 3
    EnabledRole = Qt.UserRole + 4
    StatusRole = Qt.UserRole + 5
    SummaryRole = Qt.UserRole + 6
    MessageRole = Qt.UserRole + 7
    DescriptionRole = Qt.UserRole + 8
    StepCountRole = Qt.UserRole + 9
    StepsSummaryRole = Qt.UserRole + 10

    countChanged = Signal()
    enabledCountChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []
        self._enabled_count = 0

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._rows)

    def data(self, index, role=Qt.DisplayRole):  # noqa: N802
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        # QML 角色名用 "itemEnabled"，不用 "enabled"，避免和 Item.enabled 冲突
        if role == self.EnabledRole:
            return row.get("enabled")
        mapping = {
            self.ItemIdRole: "itemId",
            self.NameRole: "name",
            self.CommandRole: "command",
            self.StatusRole: "status",
            self.SummaryRole: "summary",
            self.MessageRole: "message",
            self.DescriptionRole: "description",
            self.StepCountRole: "stepCount",
            self.StepsSummaryRole: "stepsSummary",
            Qt.DisplayRole: "name",
        }
        key = mapping.get(role)
        return row.get(key) if key else None

    def roleNames(self):  # noqa: N802
        return {
            self.ItemIdRole: b"itemId",
            self.NameRole: b"name",
            self.CommandRole: b"command",
            self.EnabledRole: b"itemEnabled",
            self.StatusRole: b"status",
            self.SummaryRole: b"summary",
            self.MessageRole: b"message",
            self.DescriptionRole: b"description",
            self.StepCountRole: b"stepCount",
            self.StepsSummaryRole: b"stepsSummary",
        }

    def getCount(self) -> int:
        return len(self._rows)

    count = Property(int, getCount, notify=countChanged)

    def getEnabledCount(self) -> int:
        return self._enabled_count

    enabledCount = Property(int, getEnabledCount, notify=enabledCountChanged)

    def reset_items(self, rows: list[dict[str, Any]]) -> None:
        next_rows = list(rows or [])
        previous_count = len(self._rows)
        previous_enabled_count = self._enabled_count

        if self._can_update_in_place(next_rows):
            self._move_and_update_rows(next_rows)
        else:
            self.beginResetModel()
            self._rows = next_rows
            self.endResetModel()

        self._enabled_count = sum(1 for row in self._rows if row.get("enabled"))
        if len(self._rows) != previous_count:
            self.countChanged.emit()
        if self._enabled_count != previous_enabled_count:
            self.enabledCountChanged.emit()

    def _can_update_in_place(self, rows: list[dict[str, Any]]) -> bool:
        current_ids = [str(row.get("itemId") or "") for row in self._rows]
        next_ids = [str(row.get("itemId") or "") for row in rows]
        return (
            len(current_ids) == len(next_ids)
            and all(current_ids)
            and len(set(current_ids)) == len(current_ids)
            and set(current_ids) == set(next_ids)
        )

    def _move_and_update_rows(self, rows: list[dict[str, Any]]) -> None:
        current_ids = [str(row.get("itemId") or "") for row in self._rows]
        next_ids = [str(row.get("itemId") or "") for row in rows]
        single_move = self._find_single_move(current_ids, next_ids)
        if single_move is not None:
            self._move_row(*single_move)
        else:
            self._reconcile_row_order(rows)

        self._rows = rows
        if self._rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._rows) - 1, 0))

    @staticmethod
    def _find_single_move(
        current_ids: list[str], next_ids: list[str]
    ) -> tuple[int, int] | None:
        if current_ids == next_ids:
            return None
        for source_index, item_id in enumerate(current_ids):
            target_index = next_ids.index(item_id)
            if source_index == target_index:
                continue
            candidate = list(current_ids)
            candidate.insert(target_index, candidate.pop(source_index))
            if candidate == next_ids:
                return source_index, target_index
        return None

    def _move_row(self, source_index: int, target_index: int) -> None:
        destination_child = target_index if target_index < source_index else target_index + 1
        self.beginMoveRows(
            QModelIndex(),
            source_index,
            source_index,
            QModelIndex(),
            destination_child,
        )
        self._rows.insert(target_index, self._rows.pop(source_index))
        self.endMoveRows()

    def _reconcile_row_order(self, rows: list[dict[str, Any]]) -> None:
        for target_index, next_row in enumerate(rows):
            target_id = str(next_row.get("itemId") or "")
            current_index = next(
                index
                for index in range(target_index, len(self._rows))
                if str(self._rows[index].get("itemId") or "") == target_id
            )
            if current_index == target_index:
                continue
            self.beginMoveRows(
                QModelIndex(), current_index, current_index, QModelIndex(), target_index
            )
            self._rows.insert(target_index, self._rows.pop(current_index))
            self.endMoveRows()

    def update_result(self, item_id: str, **fields: Any) -> None:
        needle = str(item_id or "").strip()
        if not needle:
            return
        for index, row in enumerate(self._rows):
            if str(row.get("itemId") or "") != needle:
                continue
            changed = False
            for key, value in fields.items():
                if row.get(key) != value:
                    row[key] = value
                    changed = True
            if changed:
                model_index = self.index(index, 0)
                self.dataChanged.emit(model_index, model_index)
            return

    def set_enabled(self, item_id: str, enabled: bool) -> bool:
        needle = str(item_id or "").strip()
        for index, row in enumerate(self._rows):
            if str(row.get("itemId") or "") != needle:
                continue
            if bool(row.get("enabled")) == bool(enabled):
                return True
            row["enabled"] = bool(enabled)
            model_index = self.index(index, 0)
            self.dataChanged.emit(model_index, model_index)
            self._enabled_count = sum(1 for r in self._rows if r.get("enabled"))
            self.enabledCountChanged.emit()
            return True
        return False
