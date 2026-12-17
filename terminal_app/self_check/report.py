"""自检文本报告和 HTML 报告辅助。"""

from __future__ import annotations

import html
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from ..app_meta import APP_LOGS_DIR_PATH
from ..shell.output import strip_terminal_control_sequences
from .models import SELF_CHECK_RESULT_TEXT, safe_int, safe_text, self_check_item_steps


class SelfCheckReportMixin:
    """自检报告的生成与导出。

    混入 `terminal_app/shell/controller.py` 的控制器使用，依赖宿主提供：
    `_self_check_results`（按用例 id 存结果）、`_status_display_text`、
    `_self_check_result_status_class`、`_self_check_rule_tooltip`、
    `_current_self_check_profile`，以及可选的 `_logs_dir` / `_append_terminal_notice`。
    """

    def _build_self_check_report(self, items: list[dict[str, Any]], *, stopped: bool, total: int, passed: int, failed: int) -> str:
        """拼纯文本报告：一行一条用例，写进终端面板用的那种纯文本。

        `total - passed - failed` 剩下的都算待执行；已手动停止时标题会标注。
        """
        pending = max(0, total - passed - failed)
        title = "自动化测试报告（已停止）" if stopped else "自动化测试报告"
        lines = [
            f"[{title}]",
            f"时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"汇总：共 {total} 条，通过 {passed} 条，失败 {failed} 条，待执行 {pending} 条。",
        ]
        for index, item in enumerate(items, 1):
            result = self._self_check_results.get(item["id"], {})
            status = safe_text(result.get("status")) or "idle"
            status_text = SELF_CHECK_RESULT_TEXT.get(status, "待执行")
            summary = safe_text(result.get("summary")) or safe_text(result.get("display_value"))
            message = safe_text(result.get("message"))
            failed_rule_label = safe_text(result.get("failed_rule_label"))
            failed_rule_value = safe_text(result.get("failed_rule_value"))
            command = self._self_check_command_summary(safe_text(item.get("command")), limit=72)
            attempt = safe_int(result.get("attempt"), 0, minimum=0)
            max_attempts = safe_int(result.get("max_attempts"), attempt or 1, minimum=1)
            execution_index = safe_int(result.get("execution_index"), 0, minimum=0)
            execution_count = safe_int(result.get("execution_count"), 1, minimum=1)
            execution_text = f"；执行 {execution_index}/{execution_count}" if execution_count > 1 and execution_index else ""
            attempt_text = f"；尝试 {attempt}/{max_attempts}" if attempt else ""
            detail = summary or message or "未产生结果"
            lines.append(f"{index}. [{status_text}] {item.get('name', '')}{execution_text}{attempt_text}")
            lines.append(f"   指令：{command or '未配置'}")
            lines.append(f"   结果：{detail}")
            if failed_rule_label:
                lines.append(f"   失败条件：{failed_rule_label}")
            if failed_rule_value:
                lines.append(f"   实际值：{failed_rule_value}")
            if message and message != detail:
                lines.append(f"   说明：{message}")
        return "\n".join(lines)

    def _build_self_check_html_report(self, profile: dict[str, Any]) -> str:
        """把整套自检方案渲染成一个自包含的 HTML 报告（单文件，可直接发人）。

        结构：汇总卡片 + 环形图 + 状态筛选条 + 每条用例一张卡片；
        多步骤用例会展开成步骤卡片。样式和筛选脚本都内联，不联网。
        """
        # 汇总统计：顶部卡片、环形图、筛选条都用这几个数，一次算完复用。
        generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        items = profile.get("items", []) if isinstance(profile.get("items", []), list) else []
        total = len(items)
        enabled = sum(1 for item in items if item.get("enabled"))
        passed = sum(1 for item in items if self._self_check_results.get(item["id"], {}).get("status") == "passed")
        failed = sum(1 for item in items if self._self_check_results.get(item["id"], {}).get("status") == "failed")
        pending = max(0, total - passed - failed)
        pass_rate = round(100.0 * passed / (passed + failed), 1) if (passed + failed) else 0.0
        verdict = "全部通过" if failed == 0 and passed > 0 else ("存在失败" if failed else "暂无结果")
        verdict_class = "is-ok" if failed == 0 and passed > 0 else ("is-bad" if failed else "is-idle")
        verdict_body = (
            f"共 {total} 条用例，通过 {passed}，失败 {failed}，待执行 {pending}。"
            if total
            else "当前方案还没有测试用例。"
        )

        def esc(value: Any) -> str:
            # 命令和实际输出里常带 ANSI 控制序列，先剥掉再转义，否则 HTML 里会显示乱码。
            return html.escape(strip_terminal_control_sequences(str(value or "")), quote=True)

        def pie_slice(start: float, fraction: float, color: str) -> str:
            """画环形图的一段扇形；起点 12 点方向，角度按弧度递增。"""
            if fraction <= 0:
                return ""
            if fraction >= 0.999:
                return f'<circle cx="0" cy="0" r="1" fill="{color}"></circle>'
            end = start + fraction * 2 * math.pi
            large = 1 if fraction > 0.5 else 0
            x1, y1 = math.sin(start), -math.cos(start)
            x2, y2 = math.sin(end), -math.cos(end)
            return (
                f'<path fill="{color}" d="M 0 0 L {x1:.5f} {y1:.5f} '
                f'A 1 1 0 {large} 1 {x2:.5f} {y2:.5f} Z"></path>'
            )

        # 环形图：按 通过 / 失败 / 待执行 切成三段，颜色和下方状态标签一致。
        pie_total = max(1, passed + failed + pending)
        pie_html_parts: list[str] = []
        angle = 0.0
        for count, color in (
            (passed, "#34d399"),
            (failed, "#fb7185"),
            (pending, "#fbbf24"),
        ):
            frac = count / pie_total
            pie_html_parts.append(pie_slice(angle, frac, color))
            angle += frac * 2 * math.pi
        pie_svg = "".join(pie_html_parts)

        # 用例卡片：一条用例一个 article，筛选脚本按 data-status 显示/隐藏。
        cases: list[str] = []
        for index, item in enumerate(items, 1):
            result = self._self_check_results.get(item["id"], {})
            status = safe_text(result.get("status")) or "idle"
            status_class = self._self_check_result_status_class(status)
            # 内部状态有 idle/running/waiting 等多种，筛选条只认 通过 / 失败 / 待执行 三档。
            if status_class == "passed":
                filter_status = "passed"
            elif status_class == "failed":
                filter_status = "failed"
            else:
                filter_status = "pending"
            status_text = self._status_display_text(result)
            display_value = safe_text(result.get("display_value")) or "—"
            summary = safe_text(result.get("summary")) or safe_text(result.get("message")) or "—"
            steps = self_check_item_steps(item)
            step_results = result.get("step_results", [])
            if not isinstance(step_results, list):
                step_results = []
            command = "\n".join(
                safe_text(step.get("command")) for step in steps if safe_text(step.get("command"))
            ) or safe_text(item.get("command")) or "未配置"
            rule_details = (
                f"共 {len(steps)} 步" if len(steps) > 1 else self._self_check_rule_tooltip(item.get("rules", []))
            )
            expected_text = rule_details
            actual_text = safe_text(result.get("actual_text")) or display_value
            if filter_status == "pending":
                actual_text = "等待执行"
            diagnostic = safe_text(result.get("diagnostic")) or safe_text(result.get("message")) or summary
            finished_at = safe_text(result.get("finished_at")) or "—"

            step_cards: list[str] = []
            # 多步骤用例（或已有分步结果）才展开步骤卡片，单步骤仍走下面的整条指令展示。
            if len(steps) > 1 or step_results:
                for step_index, step in enumerate(steps, 1):
                    step_result = next(
                        (
                            candidate
                            for candidate in step_results
                            if safe_int(candidate.get("step_index"), 0, minimum=0) == step_index
                        ),
                        {},
                    )
                    step_status = safe_text(step_result.get("status")) or ("idle" if filter_status == "pending" else "passed")
                    step_status_class = self._self_check_result_status_class(step_status)
                    step_status_text = SELF_CHECK_RESULT_TEXT.get(step_status_class, step_status or "待执行")
                    step_command = safe_text(step.get("command")) or "未配置"
                    step_expected = self._self_check_rule_tooltip(step.get("rules", []))
                    step_actual = safe_text(step_result.get("actual_text")) or safe_text(step_result.get("display_value"))
                    if not step_actual:
                        step_actual = "等待执行" if filter_status == "pending" else "—"
                    step_diagnostic = (
                        safe_text(step_result.get("diagnostic"))
                        or safe_text(step_result.get("message"))
                        or safe_text(step_result.get("summary"))
                        or "—"
                    )
                    step_cards.append(
                        '<section class="step">'
                        '<div class="step-head">'
                        f'<strong>步骤 {step_index}</strong>'
                        f'<span class="status {step_status_class}">{esc(step_status_text)}</span>'
                        '</div>'
                        f'<pre class="cmd" title="{esc(step_command)}">{esc(step_command)}</pre>'
                        '<dl class="facts">'
                        f'<div><dt>预期</dt><dd title="{esc(step_expected)}">{esc(step_expected)}</dd></div>'
                        f'<div><dt>实际</dt><dd title="{esc(step_actual)}">{esc(step_actual)}</dd></div>'
                        f'<div class="diagnostic"><dt>诊断</dt><dd title="{esc(step_diagnostic)}">{esc(step_diagnostic)}</dd></div>'
                        '</dl>'
                        '</section>'
                    )
            steps_html = "".join(step_cards)

            case_body = steps_html or (
                f'<pre class="cmd" title="{esc(command)}">{esc(command)}</pre>'
                '<dl class="facts">'
                f'<div><dt>预期</dt><dd title="{esc(expected_text)}">{esc(expected_text)}</dd></div>'
                f'<div><dt>实际</dt><dd title="{esc(actual_text)}">{esc(actual_text)}</dd></div>'
                f'<div class="diagnostic"><dt>诊断</dt><dd title="{esc(diagnostic)}">{esc(diagnostic)}</dd></div>'
                '</dl>'
            )
            cases.append(
                f'<article class="case is-{filter_status}" data-status="{filter_status}">'
                '<div class="case-head">'
                f'<span class="idx">{index:02d}</span>'
                '<div class="case-title">'
                f"<strong>{esc(item.get('name') or '未命名用例')}</strong>"
                f'<span class="rule">{esc(rule_details)}</span>'
                "</div>"
                f'<span class="status {status_class}">{esc(status_text)}</span>'
                f"<time>{esc(finished_at)}</time>"
                "</div>"
                f"{case_body}"
                "</article>"
            )
        cases_html = "".join(cases) if cases else '<p class="empty">当前方案还没有测试用例。</p>'
        pending_chip = (
            f'<button type="button" class="chip" data-filter="pending" aria-pressed="false">待执行 {pending}</button>'
            if pending
            else ""
        )

        profile_name = esc(profile.get("name") or "自动化方案")
        profile_desc = esc(profile.get("description") or "无")
        # 下面是整份 HTML 模板：内联 CSS（深色主题变量）+ 页面结构 + 状态筛选脚本。
        # 这是一段 f-string，模板里的字面量花括号都要写成 `{{` / `}}`。
        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{profile_name} · 自动化测试报告</title>
  <style>
    :root {{
      --bg0: #070b14;
      --bg1: #0c1220;
      --panel: #111827;
      --panel-2: #161f30;
      --elev: #1a2438;
      --ink: #e8eef9;
      --ink-dim: #9aabc4;
      --ink-faint: #5c6f8c;
      --line: rgba(148, 180, 255, 0.12);
      --line-strong: rgba(148, 180, 255, 0.22);
      --cyan: #38bdf8;
      --cyan-dim: rgba(56, 189, 248, 0.14);
      --violet: #a78bfa;
      --violet-dim: rgba(167, 139, 250, 0.16);
      --mint: #34d399;
      --mint-dim: rgba(52, 211, 153, 0.14);
      --rose: #fb7185;
      --rose-dim: rgba(251, 113, 133, 0.16);
      --amber: #fbbf24;
      --amber-dim: rgba(251, 191, 36, 0.14);
      --radius: 14px;
      --font: "Segoe UI", "PingFang SC", "Microsoft YaHei UI", sans-serif;
      --mono: ui-monospace, "Cascadia Mono", Consolas, monospace;
      --ease: 180ms cubic-bezier(0.16, 1, 0.3, 1);
    }}
    * {{ box-sizing: border-box; }}
    html {{ color-scheme: dark; }}
    body {{
      margin: 0;
      min-height: 100vh;
      font-family: var(--font);
      color: var(--ink);
      background:
        radial-gradient(920px 540px at 8% -10%, rgba(56, 189, 248, 0.18), transparent 56%),
        radial-gradient(720px 440px at 96% 0%, rgba(167, 139, 250, 0.16), transparent 52%),
        radial-gradient(640px 420px at 70% 108%, rgba(52, 211, 153, 0.08), transparent 48%),
        linear-gradient(180deg, var(--bg1) 0%, var(--bg0) 100%);
      background-attachment: fixed;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }}
    .wrap {{
      max-width: 1080px;
      margin: 0 auto;
      padding: 40px 24px 72px;
    }}
    .kicker {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      margin: 0 0 12px;
      font-size: 0.72rem;
      font-weight: 650;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--cyan);
    }}
    .kicker::before {{
      content: "";
      width: 18px;
      height: 2px;
      border-radius: 2px;
      background: linear-gradient(90deg, var(--cyan), var(--violet));
    }}
    h1 {{
      margin: 0 0 8px;
      font-size: 1.85rem;
      font-weight: 700;
      letter-spacing: -0.03em;
      line-height: 1.15;
      text-wrap: balance;
    }}
    .meta {{
      margin: 0;
      color: var(--ink-faint);
      font-size: 0.82rem;
    }}
    .verdict {{
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 10px 24px;
      margin: 22px 0 16px;
      padding: 16px 18px;
      border-radius: var(--radius);
      border: 1px solid var(--line);
      background: var(--panel);
    }}
    .verdict.is-ok {{
      border-color: rgba(52, 211, 153, 0.32);
      background: linear-gradient(135deg, var(--mint-dim), transparent 58%), var(--panel);
    }}
    .verdict.is-bad {{
      border-color: rgba(251, 113, 133, 0.38);
      background: linear-gradient(135deg, var(--rose-dim), transparent 58%), var(--panel);
    }}
    .verdict.is-idle {{
      border-color: rgba(167, 139, 250, 0.28);
      background: linear-gradient(135deg, var(--violet-dim), transparent 58%), var(--panel);
    }}
    .verdict-kicker {{
      font-size: 0.68rem;
      font-weight: 650;
      letter-spacing: 0.1em;
      text-transform: uppercase;
      color: var(--ink-faint);
    }}
    .verdict.is-ok .verdict-kicker {{ color: var(--mint); }}
    .verdict.is-bad .verdict-kicker {{ color: var(--rose); }}
    .verdict.is-idle .verdict-kicker {{ color: var(--violet); }}
    .verdict-title {{
      margin: 4px 0 6px;
      font-size: 1.12rem;
      font-weight: 650;
      letter-spacing: -0.02em;
    }}
    .verdict.is-ok .verdict-title {{ color: #a7f3d0; }}
    .verdict.is-bad .verdict-title {{ color: #fecdd3; }}
    .verdict-body {{
      margin: 0;
      max-width: 56ch;
      color: var(--ink-dim);
      font-size: 0.86rem;
    }}
    .verdict-side {{
      align-self: center;
      text-align: right;
    }}
    .verdict-rate {{
      font-family: var(--mono);
      font-size: 1.45rem;
      font-weight: 700;
      letter-spacing: -0.03em;
      color: var(--ink);
    }}
    .verdict.is-ok .verdict-rate {{ color: var(--mint); }}
    .verdict.is-bad .verdict-rate {{ color: var(--rose); }}
    .verdict-rate-lbl {{
      margin-top: 4px;
      font-size: 0.68rem;
      font-weight: 500;
      color: var(--ink-faint);
    }}
    .grid {{
      display: grid;
      grid-template-columns: minmax(260px, 300px) 1fr;
      gap: 12px;
      margin-bottom: 16px;
    }}
    .card {{
      border-radius: var(--radius);
      border: 1px solid var(--line);
      background: var(--panel);
      padding: 16px 18px;
    }}
    .card h2 {{
      margin: 0 0 12px;
      font-size: 0.92rem;
      font-weight: 650;
      color: var(--ink);
    }}
    .pie-wrap {{
      display: flex;
      align-items: center;
      gap: 16px;
    }}
    .pie {{
      width: 128px;
      height: 128px;
      flex: 0 0 128px;
      filter: drop-shadow(0 0 18px rgba(56, 189, 248, 0.12));
    }}
    .legend {{
      display: flex;
      flex-direction: column;
      gap: 8px;
      font-size: 0.82rem;
      color: var(--ink-dim);
    }}
    .legend span {{
      display: inline-block;
      width: 8px;
      height: 8px;
      border-radius: 99px;
      margin-right: 8px;
    }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 8px;
    }}
    .stat {{
      padding: 10px 12px;
      background: var(--elev);
      border: 1px solid var(--line);
      border-radius: 10px;
    }}
    .stat span {{ display: block; color: var(--ink-faint); font-size: 0.72rem; }}
    .stat strong {{
      display: block;
      margin-top: 4px;
      font-size: 1.25rem;
      font-variant-numeric: tabular-nums;
    }}
    .stat.pass {{ background: linear-gradient(180deg, var(--mint-dim), transparent 70%), var(--elev); }}
    .stat.fail {{ background: linear-gradient(180deg, var(--rose-dim), transparent 70%), var(--elev); }}
    .stat.pass strong {{ color: var(--mint); }}
    .stat.fail strong {{ color: var(--rose); }}
    .results {{
      border-radius: var(--radius);
      border: 1px solid var(--line);
      background: var(--panel);
      overflow: hidden;
    }}
    .results-bar {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px 14px;
      padding: 14px 16px;
      border-bottom: 1px solid var(--line);
      background: linear-gradient(90deg, var(--cyan-dim), var(--violet-dim) 55%, transparent);
    }}
    .results-bar h2 {{
      margin: 0;
      font-size: 0.92rem;
      font-weight: 650;
    }}
    .filters {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .chip {{
      appearance: none;
      border: 1px solid var(--line-strong);
      background: rgba(7, 11, 20, 0.35);
      color: var(--ink-dim);
      border-radius: 999px;
      padding: 5px 11px;
      font: inherit;
      font-size: 0.75rem;
      font-weight: 650;
      cursor: pointer;
      transition: background var(--ease), color var(--ease), border-color var(--ease);
    }}
    .chip:hover {{ color: var(--ink); border-color: rgba(56, 189, 248, 0.35); }}
    .chip:focus-visible {{ outline: 2px solid var(--cyan); outline-offset: 2px; }}
    .chip[aria-pressed="true"] {{
      color: var(--ink);
      background: var(--cyan-dim);
      border-color: rgba(56, 189, 248, 0.42);
    }}
    .chip[data-filter="passed"][aria-pressed="true"] {{
      background: var(--mint-dim);
      border-color: rgba(52, 211, 153, 0.42);
    }}
    .chip[data-filter="failed"][aria-pressed="true"] {{
      background: var(--rose-dim);
      border-color: rgba(251, 113, 133, 0.45);
    }}
    .chip[data-filter="pending"][aria-pressed="true"] {{
      background: var(--amber-dim);
      border-color: rgba(251, 191, 36, 0.42);
    }}
    .case-list {{
      display: flex;
      flex-direction: column;
    }}
    .case {{
      padding: 14px 16px 12px;
      border-bottom: 1px solid var(--line);
    }}
    .case:last-child {{ border-bottom: 0; }}
    .case.is-passed {{ background: linear-gradient(90deg, rgba(52, 211, 153, 0.06), transparent 28%); }}
    .case.is-failed {{ background: linear-gradient(90deg, rgba(251, 113, 133, 0.08), transparent 32%); }}
    .case.is-pending {{ background: linear-gradient(90deg, rgba(251, 191, 36, 0.05), transparent 28%); }}
    .case-head {{
      display: grid;
      grid-template-columns: 2.2rem minmax(0, 1fr) auto auto;
      gap: 8px 12px;
      align-items: start;
    }}
    .idx {{
      font-family: var(--mono);
      font-size: 0.78rem;
      font-weight: 650;
      color: var(--violet);
      padding-top: 3px;
    }}
    .case-title strong {{
      display: block;
      font-size: 0.92rem;
      font-weight: 650;
      letter-spacing: -0.01em;
    }}
    .rule {{
      display: block;
      margin-top: 2px;
      color: var(--ink-faint);
      font-size: 0.74rem;
      line-height: 1.45;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      word-break: break-word;
    }}
    time {{
      font-family: var(--mono);
      font-size: 0.72rem;
      color: var(--ink-faint);
      white-space: nowrap;
      padding-top: 4px;
    }}
    .cmd {{
      margin: 10px 0 0 2.2rem;
      max-width: calc(100% - 2.2rem);
      padding: 8px 10px;
      border-radius: 8px;
      border: 1px solid rgba(56, 189, 248, 0.16);
      background: rgba(8, 16, 32, 0.55);
      color: #7dd3fc;
      font-family: var(--mono);
      font-size: 0.75rem;
      line-height: 1.45;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      word-break: break-word;
      max-height: 4.6em;
      overflow: auto;
    }}
    .step {{
      margin: 10px 0 0 2.2rem;
      padding: 10px 10px 8px;
      max-width: calc(100% - 2.2rem);
      border-radius: 10px;
      border: 1px solid var(--line);
      background: rgba(8, 16, 32, 0.28);
    }}
    .step .cmd, .step .facts {{
      margin-left: 0;
      max-width: 100%;
    }}
    .step-head {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }}
    .step-head strong {{
      font-size: 0.8rem;
      color: var(--ink);
    }}
    .facts {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 8px 12px;
      margin: 8px 0 0 2.2rem;
      max-width: calc(100% - 2.2rem);
    }}
    .facts div {{
      min-width: 0;
      padding: 6px 8px;
      border-radius: 8px;
      background: var(--panel-2);
      border: 1px solid var(--line);
    }}
    .facts dt {{
      font-size: 0.68rem;
      color: var(--ink-faint);
    }}
    .facts dd {{
      margin: 2px 0 0;
      color: var(--ink-dim);
      font-family: var(--mono);
      font-size: 0.74rem;
      line-height: 1.45;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      word-break: break-word;
    }}
    .facts .diagnostic {{
      grid-column: 1 / -1;
    }}
    .status {{
      display: inline-flex;
      min-width: 52px;
      justify-content: center;
      padding: 3px 8px;
      border-radius: 999px;
      font-weight: 700;
      font-size: 0.72rem;
      border: 1px solid transparent;
      white-space: nowrap;
    }}
    .status.passed {{ background: var(--mint-dim); color: #6ee7b7; border-color: rgba(52, 211, 153, 0.28); }}
    .status.failed {{ background: var(--rose-dim); color: #fda4af; border-color: rgba(251, 113, 133, 0.30); }}
    .status.running, .status.retrying {{ background: var(--cyan-dim); color: #7dd3fc; border-color: rgba(56, 189, 248, 0.28); }}
    .status.stopped, .status.idle {{ background: var(--amber-dim); color: #fde68a; border-color: rgba(251, 191, 36, 0.28); }}
    .empty, .filter-empty {{
      margin: 0;
      color: var(--ink-faint);
      text-align: center;
      padding: 28px 16px;
    }}
    .filter-empty[hidden], .case[hidden] {{ display: none; }}
    footer {{
      margin-top: 18px;
      color: var(--ink-faint);
      font-size: 0.72rem;
    }}
    @media (max-width: 760px) {{
      .grid, .verdict, .case-head, .facts {{ grid-template-columns: 1fr; }}
      .cmd, .facts, .step {{ margin-left: 0; max-width: 100%; }}
      .verdict-side, time {{ text-align: left; }}
    }}
    @media print {{
      body {{ background: #fff; color: #111827; }}
      .cmd {{ max-height: none; overflow: visible; }}
      .chip {{ display: none; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="kicker">ADBRUN · Automation</div>
    <h1>{profile_name}</h1>
    <p class="meta">生成时间 {esc(generated_at)} · {profile_desc}</p>

    <section class="verdict {verdict_class}">
      <div>
        <div class="verdict-kicker">本轮结论</div>
        <div class="verdict-title">{esc(verdict)}</div>
        <p class="verdict-body">{esc(verdict_body)}</p>
      </div>
      <div class="verdict-side">
        <div class="verdict-rate">{pass_rate:.0f}%</div>
        <div class="verdict-rate-lbl">通过率</div>
      </div>
    </section>

    <div class="grid">
      <section class="card">
        <h2>结果分布</h2>
        <div class="pie-wrap">
          <svg class="pie" viewBox="-1.15 -1.15 2.3 2.3" role="img" aria-label="通过失败饼图">
            {pie_svg}
            <circle cx="0" cy="0" r="0.58" fill="#111827"></circle>
          </svg>
          <div class="legend">
            <div><span style="background:#34d399"></span>通过 {passed}</div>
            <div><span style="background:#fb7185"></span>失败 {failed}</div>
            <div><span style="background:#fbbf24"></span>待执行 {pending}</div>
          </div>
        </div>
      </section>
      <section class="card">
        <h2>汇总</h2>
        <div class="stats">
          <div class="stat"><span>用例</span><strong>{total}</strong></div>
          <div class="stat"><span>启用</span><strong>{enabled}</strong></div>
          <div class="stat pass"><span>通过</span><strong>{passed}</strong></div>
          <div class="stat fail"><span>失败</span><strong>{failed}</strong></div>
        </div>
      </section>
    </div>

    <section class="results">
      <div class="results-bar">
        <h2>用例明细</h2>
        <div class="filters" role="group" aria-label="按结果筛选">
          <button type="button" class="chip" data-filter="all" aria-pressed="true">全部 {total}</button>
          <button type="button" class="chip" data-filter="passed" aria-pressed="false">通过 {passed}</button>
          <button type="button" class="chip" data-filter="failed" aria-pressed="false">失败 {failed}</button>
          {pending_chip}
        </div>
      </div>
      <div class="case-list" id="case-list">
        {cases_html}
        <p class="filter-empty" id="filter-empty" hidden>当前筛选没有匹配的用例。</p>
      </div>
    </section>
    <footer>ADBRUN 自动化测试报告</footer>
  </div>
  <script>
    (function () {{
      var buttons = document.querySelectorAll("[data-filter]");
      var cases = document.querySelectorAll(".case");
      var empty = document.getElementById("filter-empty");
      function apply(filter) {{
        var shown = 0;
        cases.forEach(function (el) {{
          var ok = filter === "all" || el.getAttribute("data-status") === filter;
          el.hidden = !ok;
          if (ok) shown += 1;
        }});
        if (empty) empty.hidden = shown > 0 || cases.length === 0;
        buttons.forEach(function (btn) {{
          btn.setAttribute("aria-pressed", btn.getAttribute("data-filter") === filter ? "true" : "false");
        }});
      }}
      buttons.forEach(function (btn) {{
        btn.addEventListener("click", function () {{ apply(btn.getAttribute("data-filter")); }});
      }});
    }})();
  </script>
</body>
</html>
"""

    def _self_check_report_dir(self) -> Path:
        """报告目录：优先用宿主给的日志目录，取不到就退回全局 APP_LOGS_DIR_PATH。"""
        logs_dir_getter = getattr(self, "_logs_dir", None)
        if callable(logs_dir_getter):
            try:
                logs_dir = Path(logs_dir_getter())
            except (TypeError, OSError):
                logs_dir = APP_LOGS_DIR_PATH
        else:
            logs_dir = APP_LOGS_DIR_PATH
        return logs_dir / "automation-reports"

    def _self_check_report_file_name(self, profile: dict[str, Any]) -> str:
        """文件名带时间戳，方案名做安全化处理（去非法字符、截前 40 字），便于按方案归档。"""
        profile_name = safe_text(profile.get("name")) or "automation"
        safe_name = re.sub(r'[<>:"/\\|?*\s]+', "-", profile_name).strip("-")
        if not safe_name:
            safe_name = "automation"
        return f"automation-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{safe_name[:40]}.html"

    def _write_self_check_html_report(self, target: Path, profile: dict[str, Any]) -> Path:
        """写盘并记住路径（`_self_check_last_report_path` 供“打开最近报告”用）。"""
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self._build_self_check_html_report(profile), encoding="utf-8")
        self._self_check_last_report_path = target
        return target

    def _open_self_check_html_report(self, target: Path | None) -> bool:
        """用系统默认浏览器打开报告；文件不存在或系统拒绝打开时返回 False。"""
        if target is None:
            return False
        path = Path(target)
        if not path.is_file():
            return False
        return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve()))))

    def _auto_export_self_check_report(self) -> Path | None:
        """跑完一轮自检后自动导出并打开报告；没有方案或写盘失败返回 None。

        自动导出属于“顺带动作”，失败只在终端提示，不弹窗打断流程。
        """
        profile = self._current_self_check_profile()
        if profile is None:
            return None
        target = self._self_check_report_dir() / self._self_check_report_file_name(profile)
        try:
            path = self._write_self_check_html_report(target, profile)
        except OSError as exc:
            if hasattr(self, "_append_terminal_notice"):
                self._append_terminal_notice(f"[自动化报告自动保存失败]\n{exc}", log_message=f"Automation report auto export failed: {exc}")
            return None
        self._open_self_check_html_report(path)
        return path

    def _export_self_check_results_to_html(self, target: Path | None = None) -> Path | None:
        """用户点“导出报告”时走这里：不传路径就按默认位置生成，后缀统一成 .html。"""
        profile = self._current_self_check_profile()
        if profile is None:
            return None
        path = Path(target) if target is not None else (
            self._self_check_report_dir() / self._self_check_report_file_name(profile)
        )
        if path.suffix.lower() not in {".html", ".htm"}:
            path = path.with_suffix(".html")
        return self._write_self_check_html_report(path, profile)
