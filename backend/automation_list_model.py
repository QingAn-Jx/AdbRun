"""供 QML 使用的自动化用例列表模型。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Property, Signal


RESULT_PENDING = "pending"
RESULT_RUNNING = "running"
RESULT_PASS = "pass"
RESULT_FAIL = "fail"


class AutomationListModel(QAbstractListModel):
    IndexRole = Qt.UserRole + 1
    DescriptionRole = Qt.UserRole + 2
    CommandRole = Qt.UserRole + 3
    ExpectedRole = Qt.UserRole + 4
    ResultRole = Qt.UserRole + 5
    OutputRole = Qt.UserRole + 6
    RowStatusRole = Qt.UserRole + 7  # 待执行 | 执行中 | 通过 | 失败

    countChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._rows)

    def data(self, index, role=Qt.DisplayRole):  # noqa: N802
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        mapping = {
            self.IndexRole: "index",
            self.DescriptionRole: "description",
            self.CommandRole: "command",
            self.ExpectedRole: "expected",
            self.ResultRole: "result",
            self.OutputRole: "output",
            self.RowStatusRole: "rowStatus",
            Qt.DisplayRole: "description",
        }
        key = mapping.get(role)
        return row.get(key) if key else None

    def roleNames(self):  # noqa: N802
        return {
            self.IndexRole: b"index",
            self.DescriptionRole: b"description",
            self.CommandRole: b"command",
            self.ExpectedRole: b"expected",
            self.ResultRole: b"result",
            self.OutputRole: b"output",
            self.RowStatusRole: b"rowStatus",
        }

    def getCount(self) -> int:
        return len(self._rows)

    count = Property(int, getCount, notify=countChanged)

    def clear(self) -> None:
        self.beginResetModel()
        self._rows = []
        self.endResetModel()
        self.countChanged.emit()

    def reset_cases(self, cases: list[dict[str, Any]]) -> None:
        rows: list[dict[str, Any]] = []
        for i, case in enumerate(cases or []):
            rows.append(
                {
                    "index": i + 1,
                    "description": str(case.get("description") or "").strip() or f"指令 #{i + 1}",
                    "command": str(case.get("command") or "").strip(),
                    "expected": str(case.get("expected") or "").strip(),
                    "result": "",
                    "output": "",
                    "rowStatus": RESULT_PENDING,
                }
            )
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()
        self.countChanged.emit()

    def cases_for_run(self) -> list[dict[str, str]]:
        return [
            {
                "description": str(row.get("description") or ""),
                "command": str(row.get("command") or ""),
                "expected": str(row.get("expected") or ""),
            }
            for row in self._rows
        ]

    def set_field(self, row: int, field: str, value: str) -> bool:
        if not (0 <= int(row) < len(self._rows)):
            return False
        if field not in {"description", "command", "expected"}:
            return False
        text = str(value or "").strip() if field != "description" else str(value or "")
        if field == "description":
            text = text.strip() or f"指令 #{int(row) + 1}"
        current = self._rows[int(row)]
        if current.get(field) == text:
            return True
        current[field] = text
        model_index = self.index(int(row), 0)
        self.dataChanged.emit(model_index, model_index)
        return True

    def prepare_run(self) -> None:
        for i, row in enumerate(self._rows):
            row["result"] = "待执行"
            row["output"] = ""
            row["rowStatus"] = RESULT_PENDING
            model_index = self.index(i, 0)
            self.dataChanged.emit(model_index, model_index)

    def mark_running(self, row: int) -> None:
        if not (0 <= int(row) < len(self._rows)):
            return
        current = self._rows[int(row)]
        current["result"] = "执行中"
        current["rowStatus"] = RESULT_RUNNING
        model_index = self.index(int(row), 0)
        self.dataChanged.emit(model_index, model_index)

    def mark_result(self, row: int, passed: bool, output_text: str) -> None:
        if not (0 <= int(row) < len(self._rows)):
            return
        current = self._rows[int(row)]
        current["result"] = "PASS" if passed else "FAIL"
        current["rowStatus"] = RESULT_PASS if passed else RESULT_FAIL
        current["output"] = str(output_text or "")[:160]
        model_index = self.index(int(row), 0)
        self.dataChanged.emit(model_index, model_index)

    def sample_rows(self, limit: int = 24) -> list[dict[str, str]]:
        if self._rows:
            return self.cases_for_run()[: max(1, int(limit))]
        return [
            {
                "description": "检查设备",
                "command": "adb devices -l",
                "expected": "device",
            },
            {
                "description": "查看设备状态",
                "command": "adb get-state",
                "expected": "device",
            },
            {
                "description": "查看屏幕分辨率",
                "command": "adb shell wm size",
                "expected": "Physical size",
            },
        ]
