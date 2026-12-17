"""首次启动时写入的通用 ADB 常用指令。

只包含公开、通用的 Android Debug Bridge 指令，不包含任何内部业务指令或设备数据。
用户清空或导入自己的指令库后，不会再被默认数据覆盖。
"""

from __future__ import annotations

QUICK_COMMAND_DEFAULTS_VERSION = 1

DEFAULT_QUICK_COMMAND_GROUPS: tuple[str, ...] = (
    "设备连接",
    "设备信息",
    "应用管理",
    "文件互传",
    "日志排查",
    "截图录屏",
    "网络调试",
    "ADB 服务",
)

DEFAULT_QUICK_COMMANDS: tuple[dict[str, object], ...] = (
    # ── 设备连接 ──────────────────────────────────────────────
    {
        "id": "default_device_list",
        "label": "查看设备列表",
        "description": "列出已连接设备及型号、传输方式",
        "command": "adb devices -l",
        "group": "设备连接",
        "interval_ms": 0,
    },
    {
        "id": "default_device_shell",
        "label": "打开 Shell",
        "description": "进入当前设备的交互式 adb shell",
        "command": "adb shell",
        "group": "设备连接",
        "interval_ms": 0,
    },
    {
        "id": "default_device_reboot",
        "label": "重启设备",
        "description": "重启当前连接的设备",
        "command": "adb reboot",
        "group": "设备连接",
        "interval_ms": 0,
    },
    {
        "id": "default_device_reboot_recovery",
        "label": "重启到 Recovery",
        "description": "将设备重启到 Recovery 模式",
        "command": "adb reboot recovery",
        "group": "设备连接",
        "interval_ms": 0,
    },
    {
        "id": "default_device_usb",
        "label": "切回 USB",
        "description": "从无线调试切回 USB 调试",
        "command": "adb usb",
        "group": "设备连接",
        "interval_ms": 0,
    },
    # ── 设备信息 ──────────────────────────────────────────────
    {
        "id": "default_info_basic",
        "label": "查看设备信息",
        "description": "查看厂商、型号与 Android 版本",
        "command": (
            "adb shell getprop ro.product.manufacturer\n"
            "adb shell getprop ro.product.model\n"
            "adb shell getprop ro.build.version.release"
        ),
        "group": "设备信息",
        "interval_ms": 0,
    },
    {
        "id": "default_info_battery",
        "label": "查看电池信息",
        "description": "查看电量、温度与充电状态",
        "command": "adb shell dumpsys battery",
        "group": "设备信息",
        "interval_ms": 0,
    },
    {
        "id": "default_info_screen",
        "label": "查看屏幕信息",
        "description": "查看屏幕分辨率和密度",
        "command": "adb shell wm size\nadb shell wm density",
        "group": "设备信息",
        "interval_ms": 0,
    },
    {
        "id": "default_info_storage",
        "label": "查看存储空间",
        "description": "查看共享存储占用情况",
        "command": "adb shell df -h /sdcard",
        "group": "设备信息",
        "interval_ms": 0,
    },
    {
        "id": "default_info_android_id",
        "label": "查看 Android ID",
        "description": "读取当前设备的 Android ID",
        "command": "adb shell settings get secure android_id",
        "group": "设备信息",
        "interval_ms": 0,
    },
    # ── 应用管理 ──────────────────────────────────────────────
    {
        "id": "default_app_install",
        "label": "安装 APK",
        "description": "覆盖安装指定 APK",
        "command": 'adb install -r "{{apk_path|APK 路径|C:\\path\\app.apk}}"',
        "group": "应用管理",
        "interval_ms": 0,
    },
    {
        "id": "default_app_uninstall",
        "label": "卸载应用",
        "description": "按包名卸载应用",
        "command": 'adb uninstall "{{package|包名|com.example.app}}"',
        "group": "应用管理",
        "interval_ms": 0,
    },
    {
        "id": "default_app_list_third_party",
        "label": "查看第三方应用",
        "description": "列出用户安装的第三方应用包名",
        "command": "adb shell pm list packages -3",
        "group": "应用管理",
        "interval_ms": 0,
    },
    {
        "id": "default_app_clear_data",
        "label": "清空应用数据",
        "description": "按包名清理应用数据",
        "command": 'adb shell pm clear "{{package|包名|com.example.app}}"',
        "group": "应用管理",
        "interval_ms": 0,
    },
    {
        "id": "default_app_launch",
        "label": "启动应用",
        "description": "通过包名启动应用入口",
        "command": (
            'adb shell monkey -p "{{package|包名|com.example.app}}" '
            "-c android.intent.category.LAUNCHER 1"
        ),
        "group": "应用管理",
        "interval_ms": 0,
    },
    {
        "id": "default_app_current",
        "label": "查看前台页面",
        "description": "查看当前前台 Activity 或窗口焦点",
        "command": "adb shell dumpsys window | findstr mCurrentFocus",
        "group": "应用管理",
        "interval_ms": 0,
    },
    # ── 文件互传 ──────────────────────────────────────────────
    {
        "id": "default_file_list_download",
        "label": "查看下载目录",
        "description": "列出设备 Download 目录",
        "command": "adb shell ls -l /sdcard/Download",
        "group": "文件互传",
        "interval_ms": 0,
    },
    {
        "id": "default_file_share_dir",
        "label": "创建互传目录",
        "description": "在设备上创建临时互传目录",
        "command": (
            "adb shell mkdir -p /sdcard/Download/adb-share\n"
            "adb shell ls -l /sdcard/Download/adb-share"
        ),
        "group": "文件互传",
        "interval_ms": 0,
    },
    {
        "id": "default_file_push",
        "label": "推送文件",
        "description": "选择本地文件并推送到设备目录",
        "command": (
            'adb push "{{local_file|本地文件|C:\\path\\file.txt}}" '
            '"{{remote_dir|设备目录|/sdcard/Download/}}"'
        ),
        "group": "文件互传",
        "interval_ms": 0,
    },
    {
        "id": "default_file_pull",
        "label": "拉取文件",
        "description": "从设备拉取指定文件到本地目录",
        "command": (
            'adb pull "{{remote_file|设备文件|/sdcard/Download/example.txt}}" '
            '"{{local_dir|本地目录|.\\\\}}"'
        ),
        "group": "文件互传",
        "interval_ms": 0,
    },
    # ── 日志排查 ──────────────────────────────────────────────
    {
        "id": "default_log_live",
        "label": "查看实时日志",
        "description": "启动实时 logcat",
        "command": "adb logcat",
        "group": "日志排查",
        "interval_ms": 0,
    },
    {
        "id": "default_log_dump",
        "label": "导出日志到本地",
        "description": "使用 adb logcat -d 导出当前日志快照",
        "command": "adb logcat -d > .\\adb_logcat.txt",
        "group": "日志排查",
        "interval_ms": 0,
    },
    {
        "id": "default_log_crash",
        "label": "查看崩溃关键字",
        "description": "从日志快照中过滤常见崩溃关键字",
        "command": 'adb logcat -d | findstr /i "FATAL EXCEPTION AndroidRuntime"',
        "group": "日志排查",
        "interval_ms": 0,
    },
    {
        "id": "default_log_clear",
        "label": "清理日志缓存",
        "description": "清空设备 logcat 缓存",
        "command": "adb logcat -c",
        "group": "日志排查",
        "interval_ms": 0,
    },
    # ── 截图录屏 ──────────────────────────────────────────────
    {
        "id": "default_media_screenshot",
        "label": "截图到电脑",
        "description": "在设备截图并拉取到当前目录",
        "command": (
            "adb shell screencap -p /sdcard/Download/adb_screen.png\n"
            "adb pull /sdcard/Download/adb_screen.png .\\"
        ),
        "group": "截图录屏",
        "interval_ms": 0,
    },
    {
        "id": "default_media_record_10s",
        "label": "录屏 10 秒到电脑",
        "description": "录制 10 秒屏幕并拉取到当前目录",
        "command": (
            "adb shell screenrecord /sdcard/Download/adb_record.mp4 --time-limit 10\n"
            "adb pull /sdcard/Download/adb_record.mp4 .\\"
        ),
        "group": "截图录屏",
        "interval_ms": 0,
    },
    # ── 网络调试 ──────────────────────────────────────────────
    {
        "id": "default_network_ip",
        "label": "查看 Wi-Fi 地址",
        "description": "查看 wlan0 网络地址",
        "command": "adb shell ip addr show wlan0",
        "group": "网络调试",
        "interval_ms": 0,
    },
    {
        "id": "default_network_ping",
        "label": "Ping 公网",
        "description": "在设备侧测试公网连通性",
        "command": "adb shell ping -c 4 8.8.8.8",
        "group": "网络调试",
        "interval_ms": 0,
    },
    {
        "id": "default_network_route",
        "label": "查看路由表",
        "description": "查看设备当前路由信息",
        "command": "adb shell ip route",
        "group": "网络调试",
        "interval_ms": 0,
    },
    {
        "id": "default_network_ports",
        "label": "查看端口监听",
        "description": "查看设备端口监听情况",
        "command": "adb shell netstat -tunlp",
        "group": "网络调试",
        "interval_ms": 0,
    },
    # ── ADB 服务 ──────────────────────────────────────────────
    {
        "id": "default_adb_start",
        "label": "启动 ADB 服务",
        "description": "启动本机 ADB server",
        "command": "adb start-server",
        "group": "ADB 服务",
        "interval_ms": 0,
    },
    {
        "id": "default_adb_restart",
        "label": "重启 ADB 服务",
        "description": "重启本机 ADB server 并重新列出设备",
        "command": "adb kill-server\nadb start-server\nadb devices -l",
        "group": "ADB 服务",
        "interval_ms": 0,
    },
    {
        "id": "default_adb_tcpip",
        "label": "开启无线调试 5555",
        "description": "让设备切到 TCP 5555 端口并显示 Wi-Fi 地址",
        "command": "adb tcpip 5555\nadb shell ip addr show wlan0",
        "group": "ADB 服务",
        "interval_ms": 0,
    },
    {
        "id": "default_adb_connect",
        "label": "连接无线设备",
        "description": "按 IP 和端口连接无线 ADB 设备",
        "command": 'adb connect "{{device_addr|设备地址|192.168.1.100:5555}}"',
        "group": "ADB 服务",
        "interval_ms": 0,
    },
    {
        "id": "default_adb_disconnect",
        "label": "断开无线连接",
        "description": "断开所有无线 ADB 连接",
        "command": "adb disconnect",
        "group": "ADB 服务",
        "interval_ms": 0,
    },
)
