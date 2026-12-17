# ADBRUN 产品 QML

ADBRUN 的 Qt Quick 界面树。ADBRUN 的 Qt Quick 界面树。控件在 `Controls/` / `Components/`，业务页在 `panels/` / `pages`。，业务页在 `panels/` / `pages/`。

## 运行

```bat
# 推荐：项目 venv
.venv\Scripts\python.exe run_qml.py
```

**产品入口是仓库根 `run_qml.py`。** 打包 `adbrun.spec` 的 `ENTRY_SCRIPT` 同样指向它，并把 `qml/` 打进 datas。

## 目录

| 路径 | 说明 |
|------|------|
| `Controls/` | 原子控件（AppButton 等），只绑 Theme |
| `Components/` | TitleBar、NavItem、SoftShadow… |
| `Icons/` | SVG |
| `shell/` | 状态栏、工作区导航 |
| `panels/` | 设备 / 终端区 / 快捷指令 |
| `pages/` | 外观、自动化、配置、自检… |
| `dialogs/` | Confirm / Prompt / SelfCheckItem / Form / MultiSelect / UpdateProgress… |
| `MIGRATION.md` | 迁移方案与阶段 |

## 对话框

业务侧经 `App.dialogs`（`DialogBridge`）同步 `ask_*`；QML 监听 `*Requested` 后 `resolve*`。文件选择仍用 `QFileDialog`。

## 控件演进

- 本目录只放产品控件；试验性控件先在仓库外的沙箱里试，稳定后复制进来。
- 不要用 junction / 符号链接把本目录外链到沙箱，git 会误报未提交修改。

## 注释语言

| 范围 | 规则 |
|------|------|
| `qml/`、`backend/`、`terminal_app/` | 注释和 docstring 一律写中文 |

- 技术标识保持原样，不要翻译：命令、字段名、键名、日志原文、设备序列号、路径。
- 注释写“为什么”和边界条件，不复述代码。列表代理、状态机、拖拽这类逻辑要点出触发条件。
- 纯注释改动必须单独成批，并且代码零变动：Python 用 AST 剥掉 docstring 后与 HEAD 比对；
  QML 先剥 `//` 和 `/* */` 再逐行比对，只允许原有英文注释行变成中文。

## Theme

由 Python `qml_theme.Theme` 注入：`Theme.primary`、`Theme.onSurfaceColor`、`Theme.space4` 等。
