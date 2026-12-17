# ADBRUN

ADBRUN 是一个面向 Windows 的 ADB 图形终端工具。它保留命令行的直接性，同时把设备状态、快捷指令、批量执行、循环发送、终端搜索、日志回溯和配置迁移放到一个更顺手的桌面界面里。

如果你经常在 Android 真机、模拟器或测试环境之间切换，反复输入 `adb devices`、`adb shell`、`logcat`、安装 APK、拉取文件或执行固定排查流程，ADBRUN 可以把这些高频动作沉淀成可搜索、可批量、可复用的工作台。

当前版本以 `terminal_app/app_meta.py` 中的 `APP_VERSION` 为准。

![ADBRUN 主界面](docs/images/adbrun-main.png)

## 适合谁

- Android 开发、测试、联调同学，需要频繁执行 ADB 命令。
- 需要管理多组常用命令、批量执行固定流程的人。
- 经常使用 Android 模拟器、真机或无线调试环境的人。
- 希望保留命令行灵活性，但不想反复复制粘贴命令的人。

## 核心能力

| 能力 | 说明 |
| --- | --- |
| 实时终端 | 在桌面界面中直接执行 `adb`、`adb shell`、`logcat`、`scrcpy` 等命令。 |
| 设备面板 | 自动检测 ADB 环境，展示连接设备、模拟器状态和基础上下文。 |
| 快捷指令 | 支持分组、搜索、右键管理、双击发送、拖拽排序和批量勾选执行。 |
| 参数化命令 | 用 <code>{{name&#124;提示&#124;默认值}}</code> 定义参数，也支持 <code>{{path#basename}}</code> 从路径取文件名，适合包名、路径、端口等变量。 |
| 批量与循环 | 支持多条快捷指令顺序执行，也支持按间隔循环发送并随时停止。 |
| 自动化自检 | 配置多步骤检查用例，按规则判定输出，生成 HTML 报告，支持 YAML 导入导出。 |
| 终端搜索 | 支持 `Ctrl+F` 搜索终端输出，并在匹配结果之间跳转。 |
| 输出高亮 | 可配置错误、警告、成功和元信息关键字，让终端输出更容易扫读。 |
| 会话日志 | 自动写入 `logs/`，方便复盘执行过程和排查问题。 |
| 配置迁移 | 导入/导出快捷指令、界面设置、自检方案和在线更新配置，便于备份或团队共享。 |
| 打包发布 | 内置 PyInstaller + Inno Setup 发布流程，可生成 Windows 安装包。 |

## 快速开始

### 从源码运行

环境要求：

- Windows
- Python 3.13 或兼容版本
- ADB，可在命令行中执行 `adb`

安装依赖：

```powershell
pip install -r requirements.txt
```

启动应用：

```powershell
python .\run_qml.py
```

如果使用项目虚拟环境：

```powershell
.\.venv\Scripts\python.exe .\run_qml.py
```

### 确认设备连接

ADBRUN 读取的是本机 ADB 设备列表。先确认命令行里能看到设备：

```powershell
adb devices
```

如果使用模拟器或无线调试，可以先连接目标设备：

```powershell
adb connect 127.0.0.1:端口
```

连接成功后，在 ADBRUN 的设备面板里点击“刷新”。

## 典型工作流

### 1. 连接设备并确认状态

启动后，ADBRUN 会检测 ADB 环境，并展示当前设备状态。设备面板可以折叠，不影响终端和快捷指令使用。

![设备连接与模拟器调试](docs/images/adbrun-scenario-device.png)

### 2. 搜索并发送常用命令

右侧快捷指令栏支持按名称、描述、命令内容和参数关键字搜索。双击指令即可发送，也可以勾选多条后顺序执行。

![快捷指令筛选与日志排查](docs/images/adbrun-scenario-quick-commands.png)

### 3. 批量执行固定流程

适合重启 ADB 服务、刷新设备、导出日志、安装 APK、清理应用数据等固定流程。底部状态栏会显示当前命令、队列进度和耗时。

![批量执行与队列状态](docs/images/adbrun-scenario-batch.png)

### 4. 搜索终端输出并中断命令

终端支持 `Ctrl+F` 搜索输出。长时间运行的命令可以通过界面按钮或 `Ctrl+C` 中断。

![终端搜索与命令中断](docs/images/adbrun-scenario-search.png)

## 快捷指令

首次启动会写入一组通用 ADB 常用指令（设备连接、设备信息、应用管理、文件互传、日志排查、截图录屏、网络调试、ADB 服务）。之后可以在界面中新建、编辑、分组，或导入/导出 JSON；清空指令库后不会自动回填。业务专用指令和内部数据不会随仓库或安装包分发。

每条快捷指令可以配置：

- 指令名称
- 描述说明
- 所属分组
- 发送间隔
- 命令内容

多行命令会按行顺序执行：

```text
adb kill-server
adb start-server
adb devices
```

## 参数化命令

在命令中写入占位符，发送前会弹出参数输入窗口。

支持写法：

```text
{{name}}
{{name|提示}}
{{name|提示|默认值}}
{{path#basename}}
```

示例：

```text
adb install -r "{{apk_path|APK 路径|C:\path\app.apk}}"
adb shell pm clear "{{package|包名|com.example.app}}"
adb pull "{{remote_path|设备文件路径|/sdcard/test.txt}}" "{{local_path|本地保存路径}}"
```

如果一条多行指令里只想输入一次完整路径，后面自动复用文件名，可以给同一个参数加 `#basename`：

```text
adb push "{{local_file|本地文件|C:\path\file.txt}}" /sdcard/Download/
adb shell ls -l /sdcard/Download/{{local_file#basename}}
```

上面运行时只会要求填写一次 `local_file`。如果输入 `C:\path\file.txt`，`{{local_file#basename}}` 会自动替换成 `file.txt`。

参数名、提示词和默认值也会参与快捷指令搜索。

## 配置迁移

通过顶部“配置”菜单可以打开配置管理：

- 导入配置包：从 JSON 配置包恢复快捷指令、界面设置、自检方案或在线更新配置。
- 导出完整配置：将当前配置保存为 JSON 文件，便于备份、迁移到其他电脑或分享给团队。

配置包会包含：

- `quick_commands`
- `settings`
- `update_config`
- `self_check`

## 终端与日志

终端区域适合直接执行临时命令，也适合观察快捷指令输出。

常用能力：

- 终端输出搜索
- 关键词高亮规则
- 字号和配色切换
- 粘贴确认
- 命令中断
- 自动会话日志

日志默认写入：

```text
logs/
```

## 打包发布

项目已经内置发布脚本，优先使用现有流程。

推荐命令：

```bat
build_release.cmd --verify-startup
```

它会完成：

- 清理旧的 `build/` 和 `dist/`
- 使用 PyInstaller 构建 `dist/ADBRUN`
- 裁剪未使用的 Qt 运行库
- 进行离屏启动验证
- 使用 Inno Setup 生成安装包

只生成 `dist/`，不生成安装包：

```bat
build_release.cmd --skip-installer
```

PowerShell 入口：

```powershell
powershell -ExecutionPolicy Bypass -File .\build_installer.ps1 -VerifyStartup
```

当前发布配置位于：

```text
build_release.toml
```

关键输出：

```text
dist/ADBRUN/ADBRUN.exe
installer-dist/ADBRUN-{version}-Setup.exe
```

## 项目结构

```text
run_qml.py
qml/
qml_theme.py
backend/
terminal_app/
  app_meta.py
  app_config.json
  config/
  devices/
  quick_commands/
  self_check/
  session/
  shell/
  updates/
docs/
  images/
build_release.py
build_release.toml
adbrun.spec
adbrun-installer.iss
```

## 常见问题

### 检测不到设备怎么办？

先在命令行确认：

```powershell
adb devices
```

如果命令行也看不到设备，通常需要检查 USB 调试、驱动、模拟器 ADB 端口或无线调试连接。

### 多设备时会发生什么？

设备状态区会显示多设备状态。执行命令时仍然遵循 ADB 自身行为；如果命令需要指定设备，可以在快捷指令中加入 `-s {{serial|设备序列号}}`。

### 配置会覆盖本机内容吗？

导入配置包会应用配置包中的快捷指令、界面设置和在线更新配置。建议导入前先导出一次当前配置作为备份。

### 这个工具替代 Android Studio 吗？

不替代。ADBRUN 更像一个轻量的 ADB 命令工作台，适合高频命令、测试流程和日志排查。

## 维护说明

- 应用名称和版本号定义在 `terminal_app/app_meta.py`；发布新版本只需修改这里的 `APP_VERSION`。
- 默认配置在 `terminal_app/app_config.json`。
- `build_release.toml` 会自动把版本号填入安装包路径，`adbrun-installer.iss` 由发布脚本传入版本号。
- UI 样式和主题集中在 `qml_theme.py` 与 `qml/`。
