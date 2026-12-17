"""供 QML 使用的快捷指令列表模型（第二阶段）。

给 ListView 用的扁平列表，带分组标题。支持指令、历史、收藏视图，以及简单文本筛选。
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Property, Signal, Slot


class QuickCommandListModel(QAbstractListModel):
    ItemIdRole = Qt.UserRole + 1
    NameRole = Qt.UserRole + 2
    CommandRole = Qt.UserRole + 3
    GroupRole = Qt.UserRole + 4
    IsGroupRole = Qt.UserRole + 5
    DescriptionRole = Qt.UserRole + 6
    GroupCountRole = Qt.UserRole + 7
    ExpandedRole = Qt.UserRole + 8
    ParameterizedRole = Qt.UserRole + 9
    IntervalMsRole = Qt.UserRole + 10
    FavoriteRole = Qt.UserRole + 11
    SelectedRole = Qt.UserRole + 12
    IsHistoryRole = Qt.UserRole + 13
    SelectionOrderRole = Qt.UserRole + 14

    countChanged = Signal()
    commandCountChanged = Signal()
    selectedCountChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []
        self._command_count = 0
        self._expanded: dict[str, bool] = {}
        self._hidden_children: dict[str, list[dict[str, Any]]] = {}
        self._selected_ids: set[str] = set()
        self._selected_order: list[str] = []
        self._selected_count = 0

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._rows)

    def data(self, index, role=Qt.DisplayRole):  # noqa: N802
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        if role == self.SelectedRole:
            item_id = str(row.get("itemId") or "")
            return (not row.get("isGroup")) and item_id in self._selected_ids
        if role == self.SelectionOrderRole:
            item_id = str(row.get("itemId") or "")
            return self._selection_order_of(item_id)
        mapping = {
            self.ItemIdRole: "itemId",
            self.NameRole: "name",
            self.CommandRole: "command",
            self.GroupRole: "group",
            self.IsGroupRole: "isGroup",
            self.DescriptionRole: "description",
            self.GroupCountRole: "groupCount",
            self.ExpandedRole: "expanded",
            self.ParameterizedRole: "parameterized",
            self.IntervalMsRole: "intervalMs",
            self.FavoriteRole: "favorite",
            self.IsHistoryRole: "isHistory",
            Qt.DisplayRole: "name",
        }
        key = mapping.get(role)
        return row.get(key) if key else None

    def roleNames(self):  # noqa: N802
        return {
            self.ItemIdRole: b"itemId",
            self.NameRole: b"name",
            self.CommandRole: b"command",
            self.GroupRole: b"group",
            self.IsGroupRole: b"isGroup",
            self.DescriptionRole: b"description",
            self.GroupCountRole: b"groupCount",
            self.ExpandedRole: b"expanded",
            self.ParameterizedRole: b"parameterized",
            self.IntervalMsRole: b"intervalMs",
            self.FavoriteRole: b"favorite",
            self.SelectedRole: b"selected",
            self.IsHistoryRole: b"isHistory",
            self.SelectionOrderRole: b"selectionOrder",
        }

    def getCount(self) -> int:
        return len(self._rows)

    count = Property(int, getCount, notify=countChanged)

    def getCommandCount(self) -> int:
        return self._command_count

    commandCount = Property(int, getCommandCount, notify=commandCountChanged)

    def getSelectedCount(self) -> int:
        return self._selected_count

    selectedCount = Property(int, getSelectedCount, notify=selectedCountChanged)

    def is_group_expanded(self, group_name: str, *, default: bool = True) -> bool:
        name = str(group_name or "").strip()
        if not name:
            return default
        return bool(self._expanded.get(name, default))

    def ensure_group_expanded(self, group_name: str, *, default: bool = True) -> bool:
        """返回已保存的展开状态；第一次用时写入初值，让开关和界面一致。"""
        name = str(group_name or "").strip()
        if not name:
            return default
        if name not in self._expanded:
            self._expanded[name] = bool(default)
        return bool(self._expanded[name])

    def visible_group_expanded(self, group_name: str, *, default: bool = True) -> bool:
        name = str(group_name or "").strip()
        for row in self._rows:
            if row.get("isGroup") and str(row.get("name") or "").strip() == name:
                return bool(row.get("expanded", default))
        return self.ensure_group_expanded(name, default=default)

    def set_group_expanded(self, group_name: str, expanded: bool) -> None:
        name = str(group_name or "").strip()
        if not name:
            return
        value = bool(expanded)
        self._expanded[name] = value
        header = self._group_header_index(name)
        if header < 0:
            return
        current = bool(self._rows[header].get("expanded", True))
        if current == value:
            return
        if value:
            children = list(self._hidden_children.pop(name, []))
            for child in children:
                child["expanded"] = True
            self._set_header_expanded(header, True)
            if children:
                first = header + 1
                last = header + len(children)
                self.beginInsertRows(QModelIndex(), first, last)
                self._rows[first:first] = children
                self.endInsertRows()
                self.countChanged.emit()
            return
        span = self._group_child_span(header)
        self._set_header_expanded(header, False)
        if span is None:
            return
        first, last = span
        self._hidden_children[name] = self._rows[first : last + 1]
        self.beginRemoveRows(QModelIndex(), first, last)
        del self._rows[first : last + 1]
        self.endRemoveRows()
        self.countChanged.emit()

    def set_all_groups_expanded(self, expanded: bool) -> None:
        names = [
            str(row.get("name") or "").strip()
            for row in self._rows
            if row.get("isGroup") and str(row.get("name") or "").strip()
        ]
        for name in names:
            self.set_group_expanded(name, bool(expanded))

    def _group_header_index(self, group_name: str) -> int:
        name = str(group_name or "").strip()
        if not name:
            return -1
        for index, row in enumerate(self._rows):
            if row.get("isGroup") and str(row.get("name") or "").strip() == name:
                return index
        return -1

    def _group_child_span(self, header_index: int) -> tuple[int, int] | None:
        if not (0 <= header_index < len(self._rows)):
            return None
        group = str(self._rows[header_index].get("name") or "").strip()
        first = header_index + 1
        index = first
        while index < len(self._rows) and not self._rows[index].get("isGroup"):
            if str(self._rows[index].get("group") or "").strip() != group:
                break
            index += 1
        if index == first:
            return None
        return first, index - 1

    def _set_header_expanded(self, header_index: int, expanded: bool) -> None:
        row = self._rows[header_index]
        if bool(row.get("expanded")) == bool(expanded):
            return
        row["expanded"] = bool(expanded)
        model_index = self.index(header_index, 0)
        self.dataChanged.emit(model_index, model_index, [self.ExpandedRole])

    _MUTABLE_FIELDS: tuple[tuple[str, int], ...] = (
        ("name", NameRole),
        ("command", CommandRole),
        ("group", GroupRole),
        ("description", DescriptionRole),
        ("groupCount", GroupCountRole),
        ("expanded", ExpandedRole),
        ("parameterized", ParameterizedRole),
        ("intervalMs", IntervalMsRole),
        ("favorite", FavoriteRole),
        ("isHistory", IsHistoryRole),
    )

    def reset_rows(
        self,
        rows: list[dict[str, Any]],
        *,
        command_count: int | None = None,
        preserve_selection: bool = True,
    ) -> None:
        incoming = list(rows or [])
        all_ids = {
            str(row.get("itemId") or "").strip()
            for row in incoming
            if not row.get("isGroup") and str(row.get("itemId") or "").strip()
        }
        if preserve_selection:
            self._selected_ids = {item_id for item_id in self._selected_ids if item_id in all_ids}
            self._selected_order = [
                item_id for item_id in self._selected_order if item_id in self._selected_ids
            ]
            ordered_ids = set(self._selected_order)
            self._selected_order.extend(sorted(self._selected_ids - ordered_ids))
        else:
            self._selected_ids = set()
            self._selected_order = []
        visible, hidden = self._partition_visible_rows(incoming)
        if command_count is None:
            command_count = len(all_ids)
        command_count = max(0, int(command_count))
        # 发送库里的指令只写使用记录和历史。可见的
        # 指令列表不变；整表重置会让 ListView
        # 跳回顶部。布局没变时就地更新字段。
        if self._same_layout(visible, hidden):
            self._apply_inplace_rows(visible, hidden)
            if self._command_count != command_count:
                self._command_count = command_count
                self.commandCountChanged.emit()
            self._emit_selected_count()
            return
        self.beginResetModel()
        self._rows = visible
        self._hidden_children = hidden
        self._command_count = command_count
        self.endResetModel()
        self.countChanged.emit()
        self.commandCountChanged.emit()
        self._emit_selected_count()

    @staticmethod
    def _row_layout_key(row: dict[str, Any]) -> tuple[Any, ...]:
        is_group = bool(row.get("isGroup"))
        return (
            is_group,
            str(row.get("itemId") or "").strip(),
            str(row.get("name") or "").strip() if is_group else "",
            str(row.get("group") or "").strip(),
        )

    def _same_layout(
        self,
        visible: list[dict[str, Any]],
        hidden: dict[str, list[dict[str, Any]]],
    ) -> bool:
        if len(visible) != len(self._rows):
            return False
        if set(hidden) != set(self._hidden_children):
            return False
        for current, incoming in zip(self._rows, visible):
            if self._row_layout_key(current) != self._row_layout_key(incoming):
                return False
        for name, incoming_children in hidden.items():
            current_children = self._hidden_children.get(name, [])
            if len(current_children) != len(incoming_children):
                return False
            for current, incoming in zip(current_children, incoming_children):
                if self._row_layout_key(current) != self._row_layout_key(incoming):
                    return False
        return True

    def _apply_inplace_rows(
        self,
        visible: list[dict[str, Any]],
        hidden: dict[str, list[dict[str, Any]]],
    ) -> None:
        for index, incoming in enumerate(visible):
            current = self._rows[index]
            changed_roles = self._copy_mutable_fields(current, incoming)
            if changed_roles:
                model_index = self.index(index, 0)
                self.dataChanged.emit(model_index, model_index, changed_roles)
        self._hidden_children = hidden

    def _copy_mutable_fields(
        self, dest: dict[str, Any], src: dict[str, Any]
    ) -> list[int]:
        changed: list[int] = []
        for key, role in self._MUTABLE_FIELDS:
            if dest.get(key) != src.get(key):
                dest[key] = src.get(key)
                changed.append(role)
        return changed

    def _partition_visible_rows(
        self, rows: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
        visible: list[dict[str, Any]] = []
        hidden: dict[str, list[dict[str, Any]]] = {}
        current_group = ""
        current_expanded = True
        pending: list[dict[str, Any]] = []
        for row in rows:
            if row.get("isGroup"):
                if current_group and pending:
                    hidden[current_group] = pending
                current_group = str(row.get("name") or "").strip()
                current_expanded = bool(row.get("expanded", True))
                pending = []
                visible.append(row)
                continue
            if current_expanded:
                visible.append(row)
            else:
                pending.append(row)
        if current_group and pending:
            hidden[current_group] = pending
        return visible, hidden

    def row_at(self, index: int) -> dict[str, Any] | None:
        if 0 <= index < len(self._rows):
            return dict(self._rows[index])
        return None

    @Slot(result="QVariantList")
    def selected_ids(self) -> list[str]:
        # 按勾选顺序，不按界面或库里的顺序。这样不用拖行，
        # 依次勾 1、2、3 就能排一个临时执行队列。
        return list(self._selected_order)

    @Slot(str, result=bool)
    def is_selected(self, item_id: str) -> bool:
        needle = str(item_id or "").strip()
        return bool(needle) and needle in self._selected_ids

    def set_selected(self, item_id: str, selected: bool) -> None:
        needle = str(item_id or "").strip()
        if not needle:
            return
        if selected:
            if needle in self._selected_ids:
                return
            self._selected_ids.add(needle)
            self._selected_order.append(needle)
        else:
            if needle not in self._selected_ids:
                return
            self._selected_ids.discard(needle)
            self._selected_order = [item_id for item_id in self._selected_order if item_id != needle]
        self._emit_selection_changed()
        self._emit_selected_count()

    def toggle_selected(self, item_id: str) -> bool:
        needle = str(item_id or "").strip()
        if not needle:
            return False
        if needle in self._selected_ids:
            self._selected_ids.discard(needle)
            self._selected_order = [item_id for item_id in self._selected_order if item_id != needle]
            selected = False
        else:
            self._selected_ids.add(needle)
            self._selected_order.append(needle)
            selected = True
        self._emit_selection_changed()
        self._emit_selected_count()
        return selected

    def clear_selection(self) -> None:
        if not self._selected_ids:
            return
        changed = list(self._selected_ids)
        self._selected_ids.clear()
        self._selected_order = []
        if changed:
            self._emit_selection_changed()
        self._emit_selected_count()

    def select_all_visible(self) -> None:
        ids = [
            str(row.get("itemId") or "").strip()
            for row in self._rows
            if not row.get("isGroup") and str(row.get("itemId") or "").strip()
        ]
        if not ids:
            return
        self._selected_ids = set(ids)
        self._selected_order = ids
        self._emit_selection_changed()
        self._emit_selected_count()

    def select_group(self, group_name: str, selected: bool = True) -> None:
        name = str(group_name or "").strip()
        if not name:
            return
        changed: list[str] = []
        candidates = [
            row
            for row in self._rows
            if (not row.get("isGroup")) and str(row.get("group") or "").strip() == name
        ]
        candidates.extend(self._hidden_children.get(name, []))
        for row in candidates:
            item_id = str(row.get("itemId") or "").strip()
            if not item_id:
                continue
            if selected and item_id not in self._selected_ids:
                self._selected_ids.add(item_id)
                self._selected_order.append(item_id)
                changed.append(item_id)
            elif not selected and item_id in self._selected_ids:
                self._selected_ids.discard(item_id)
                self._selected_order = [
                    selected_id for selected_id in self._selected_order if selected_id != item_id
                ]
                changed.append(item_id)
        if changed:
            self._emit_selection_changed()
            self._emit_selected_count()

    def _selection_order_of(self, item_id: str) -> int:
        needle = str(item_id or "").strip()
        if not needle or needle not in self._selected_ids:
            return 0
        try:
            return self._selected_order.index(needle) + 1
        except ValueError:
            return 0

    def _emit_selection_changed(self) -> None:
        if not self._rows:
            return
        first = self.index(0, 0)
        last = self.index(len(self._rows) - 1, 0)
        self.dataChanged.emit(first, last, [self.SelectedRole, self.SelectionOrderRole])

    def _emit_selected_count(self) -> None:
        count = len(self._selected_ids)
        if self._selected_count == count:
            return
        self._selected_count = count
        self.selectedCountChanged.emit()
