"""供 QML 使用的设备列表模型（第一阶段）。"""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Signal, Property


class DeviceListModel(QAbstractListModel):
    SerialRole = Qt.UserRole + 1
    StateRole = Qt.UserRole + 2
    ModelRole = Qt.UserRole + 3
    ProductRole = Qt.UserRole + 4
    ConnectionRole = Qt.UserRole + 5
    IsTargetRole = Qt.UserRole + 6
    OnlineRole = Qt.UserRole + 7
    TitleRole = Qt.UserRole + 8
    MetaRole = Qt.UserRole + 9

    countChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[dict] = []

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._rows)

    def data(self, index, role=Qt.DisplayRole):  # noqa: N802
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        if role == self.SerialRole:
            return row.get("serial", "")
        if role == self.StateRole:
            return row.get("state", "")
        if role == self.ModelRole:
            return row.get("model", "")
        if role == self.ProductRole:
            return row.get("product", "")
        if role == self.ConnectionRole:
            return row.get("connection", "")
        if role == self.IsTargetRole:
            return bool(row.get("isTarget", False))
        if role == self.OnlineRole:
            return bool(row.get("online", False))
        if role == self.TitleRole:
            return row.get("title", "") or row.get("serial", "")
        if role == self.MetaRole:
            return row.get("meta", "")
        if role == Qt.DisplayRole:
            return row.get("serial", "")
        return None

    def roleNames(self):  # noqa: N802
        return {
            self.SerialRole: b"serial",
            self.StateRole: b"state",
            self.ModelRole: b"deviceModel",
            self.ProductRole: b"product",
            self.ConnectionRole: b"connection",
            self.IsTargetRole: b"isTarget",
            self.OnlineRole: b"online",
            self.TitleRole: b"title",
            self.MetaRole: b"meta",
        }

    def getCount(self) -> int:
        return len(self._rows)

    count = Property(int, getCount, notify=countChanged)

    def reset_devices(self, devices: list[dict]) -> None:
        rows = list(devices or [])
        if rows == self._rows:
            return
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()
        self.countChanged.emit()
