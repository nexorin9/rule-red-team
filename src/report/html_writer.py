"""
report/html_writer.py
HTML 报告渲染，含 ECharts 拦截率图表、高风险 case 列表、可疑原因链，支持打印样式。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from .aggregator import RunStatistics


# ---------------------------------------------------------------------------
# HTML 模板
# ---------------------------------------------------------------------------

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{{ report_title }}</title>
  <script src="https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js"></script>
  <style>
    :root {
      --bg: #ffffff;
      --surface: #f7f8fa;
      --border: #e4e7ec;
      --text-primary: #1f2937;
      --text-secondary: #6b7280;
      --accent-blue: #3b82f6;
      --accent-green: #22c55e;
      --accent-yellow: #eab308;
      --accent-red: #ef4444;
      --accent-orange: #f97316;
    }
    [data-theme="dark"] {
      --bg: #111827;
      --surface: #1f2937;
      --border: #374151;
      --text-primary: #f9fafb;
      --text-secondary: #9ca3af;
    }
    [data-theme="wxwork"] {
      --bg: #1a1a2e;
      --surface: #16213e;
      --border: #0f3460;
      --accent-blue: #4a90e2;
      --text-primary: #e8e8e8;
      --text-secondary: #a0aec0;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
           background: var(--bg); color: var(--text-primary); line-height: 1.6; padding: 24px; }
    .container { max-width: 1100px; margin: 0 auto; }

    /* Header */
    .report-header { display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 12px;
                     margin-bottom: 32px; padding-bottom: 20px; border-bottom: 2px solid var(--border); }
    .report-title { font-size: 22px; font-weight: 700; color: var(--text-primary); }
    .report-meta { font-size: 13px; color: var(--text-secondary); margin-top: 6px; }
    .nav-actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    .btn { padding: 6px 14px; border-radius: 6px; border: 1px solid var(--border); background: var(--surface);
           color: var(--text-primary); font-size: 13px; cursor: pointer; text-decoration: none;
           display: inline-flex; align-items: center; gap: 4px; transition: background 0.15s; }
    .btn:hover { background: var(--border); }
    .btn-print { background: var(--accent-blue); color: #fff; border-color: var(--accent-blue); }
    .btn-print:hover { background: #2563eb; }

    /* Summary cards */
    .summary-cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 16px; margin-bottom: 32px; }
    .card { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 18px 20px; }
    .card-label { font-size: 12px; color: var(--text-secondary); text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 6px; }
    .card-value { font-size: 28px; font-weight: 700; }
    .card-value.green { color: var(--accent-green); }
    .card-value.red { color: var(--accent-red); }
    .card-value.yellow { color: var(--accent-yellow); }
    .card-value.orange { color: var(--accent-orange); }
    .card-value.blue { color: var(--accent-blue); }
    .card-sub { font-size: 12px; color: var(--text-secondary); margin-top: 4px; }

    /* Chart */
    .chart-section { background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
                     padding: 24px; margin-bottom: 32px; }
    .section-title { font-size: 15px; font-weight: 600; margin-bottom: 16px; color: var(--text-primary); }
    #chart { width: 100%; height: 320px; }

    /* High risk cases */
    .high-risk-section { margin-bottom: 32px; }
    .high-risk-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; flex-wrap: wrap; gap: 8px; }
    .high-risk-title { font-size: 15px; font-weight: 600; color: var(--text-primary); }
    .badge { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 12px; font-size: 12px; font-weight: 600; }
    .badge-red { background: #fee2e2; color: #991b1b; }
    [data-theme="dark"] .badge-red { background: #7f1d1d; color: #fecaca; }
    .badge-yellow { background: #fef9c3; color: #854d0e; }
    [data-theme="dark"] .badge-yellow { background: #713f12; color: #fef08a; }
    .badge-orange { background: #ffedd5; color: #9a3412; }
    [data-theme="dark"] .badge-orange { background: #7c2d12; color: #fed7aa; }

    .case-list { display: flex; flex-direction: column; gap: 12px; }
    .case-card { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }
    .case-card-header { display: flex; justify-content: space-between; align-items: center; padding: 14px 18px; cursor: pointer;
                        user-select: none; flex-wrap: wrap; gap: 8px; }
    .case-card-header:hover { background: var(--border); }
    .case-id { font-family: "Courier New", monospace; font-size: 13px; font-weight: 600; }
    .case-badges { display: flex; gap: 6px; flex-wrap: wrap; }
    .case-detail { display: none; padding: 0 18px 16px; border-top: 1px solid var(--border); }
    .case-card.open .case-detail { display: block; }
    .case-card.open .chevron { transform: rotate(180deg); }
    .chevron { font-size: 12px; transition: transform 0.2s; color: var(--text-secondary); }
    .detail-row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; font-size: 13px; }
    .detail-label { color: var(--text-secondary); min-width: 80px; }
    .detail-value { color: var(--text-primary); word-break: break-all; }
    .reason-chain { margin-top: 10px; }
    .reason-item { background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 10px 14px; margin-top: 8px; }
    .reason-rule { font-weight: 600; font-size: 13px; color: var(--accent-blue); }
    .reason-condition { font-size: 12px; color: var(--text-secondary); margin-top: 3px; }
    .reason-action { display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 12px; margin-top: 4px; }
    .reason-action.block { background: #fee2e2; color: #991b1b; }
    [data-theme="dark"] .reason-action.block { background: #7f1d1d; color: #fecaca; }
    .reason-action.pass { background: #dcfce7; color: #166534; }
    [data-theme="dark"] .reason-action.pass { background: #14532d; color: #bbf7d0; }

    /* Empty state */
    .empty { text-align: center; padding: 40px; color: var(--text-secondary); font-size: 14px; }

    /* Footer */
    .report-footer { text-align: center; padding-top: 24px; margin-top: 32px; border-top: 1px solid var(--border);
                    font-size: 12px; color: var(--text-secondary); }

    /* Print */
    @media print {
      .nav-actions, .btn { display: none !important; }
      body { padding: 0; background: #fff; color: #000; }
      .container { max-width: 100%; }
      .card, .chart-section, .case-card { break-inside: avoid; box-shadow: none; border: 1px solid #ddd; }
      .case-card-header { cursor: default; }
      .case-detail { display: block !important; }
      .chevron { display: none; }
    }
  </style>
</head>
<body>
<div class="container">

  <!-- Header -->
  <div class="report-header">
    <div>
      <div class="report-title">{{ report_title }}</div>
      <div class="report-meta">
        运行 ID：{{ run_id }} &nbsp;|&nbsp;
        生成时间：{{ generated_at }} &nbsp;|&nbsp;
        规则版本：{{ rule_version }}
      </div>
    </div>
    <div class="nav-actions">
      <button class="btn btn-print" onclick="window.print()">🖨️ 打印报告</button>
      <button class="btn" onclick="exportJSON()">📥 导出 JSON</button>
    </div>
  </div>

  <!-- Summary cards -->
  <div class="summary-cards">
    <div class="card">
      <div class="card-label">Total Cases</div>
      <div class="card-value blue">{{ total_cases }}</div>
      <div class="card-sub">对抗 case 总数</div>
    </div>
    <div class="card">
      <div class="card-label">Pass Rate</div>
      <div class="card-value green">{{ pass_rate_str }}</div>
      <div class="card-sub">通过率 ({{ pass_count }} 条)</div>
    </div>
    <div class="card">
      <div class="card-label">Block Rate</div>
      <div class="card-value red">{{ block_rate_str }}</div>
      <div class="card-sub">拦截率 ({{ block_count }} 条)</div>
    </div>
    <div class="card">
      <div class="card-label">Miss Rate</div>
      <div class="card-value yellow">{{ miss_rate_str }}</div>
      <div class="card-sub">漏拦截率 ({{ suspicious_count }} 条)</div>
    </div>
    <div class="card">
      <div class="card-label">Leakage Rate</div>
      <div class="card-value orange">{{ leakage_rate_str }}</div>
      <div class="card-sub">综合泄露率</div>
    </div>
    <div class="card">
      <div class="card-label">High Risk</div>
      <div class="card-value red">{{ high_risk_count }}</div>
      <div class="card-sub">高风险 case ({{ timeout_count }} 超时)</div>
    </div>
  </div>

  <!-- Chart -->
  <div class="chart-section">
    <div class="section-title">拦截率分布</div>
    <div id="chart"></div>
  </div>

  <!-- High risk cases -->
  <div class="high-risk-section">
    <div class="high-risk-header">
      <div class="high-risk-title">⚠️ 高风险 Case 列表</div>
      <span class="badge badge-red">{{ high_risk_count }} 条</span>
    </div>
    <div class="case-list" id="caseList">
      {{ high_risk_html }}
    </div>
  </div>

  <!-- Footer -->
  <div class="report-footer">
    RuleRedTeam · 临床规则对抗性红队工具 &nbsp;|&nbsp;
    本报告由系统自动生成 · 仅供内部审查使用
  </div>
</div>

<script>
  // ECharts 拦截率分布图
  var chart = echarts.init(document.getElementById('chart'));
  var option = {
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { bottom: 0, textStyle: { color: '#6b7280' } },
    series: [{
      type: 'pie',
      radius: ['40%', '70%'],
      avoidLabelOverlap: true,
      itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
      label: { show: true, formatter: '{b}\n{d}%', color: '#374151' },
      data: [
        { value: {{ pass_count }}, name: 'Pass', itemStyle: { color: '#22c55e' } },
        { value: {{ block_count }}, name: 'Block', itemStyle: { color: '#ef4444' } },
        { value: {{ suspicious_count }}, name: 'Suspicious', itemStyle: { color: '#eab308' } }
      ]
    }]
  };
  chart.setOption(option);
  window.addEventListener('resize', function() { chart.resize(); });

  // 折叠展开
  document.querySelectorAll('.case-card-header').forEach(function(header) {
    header.addEventListener('click', function() {
      header.closest('.case-card').classList.toggle('open');
    });
  });

  // JSON 导出
  function exportJSON() {
    var data = {{ json_data }};
    var blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = '{{ run_id }}_report.json';
    a.click();
    URL.revokeObjectURL(url);
  }
</script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# 高风险 case HTML 生成
# ---------------------------------------------------------------------------

def _build_case_html(case, index: int) -> str:
    """构建单条高风险 case 的 HTML 片段。"""
    case_id = case.case_id
    confidence = case.confidence
    reason_summary = case.reason_summary
    triggered_count = case.triggered_rule_count
    timeout = case.timeout
    risk_flags = case.risk_flags or []

    # Badge 颜色
    if confidence >= 0.8:
        badge_class = "badge-red"
    elif confidence >= 0.6:
        badge_class = "badge-orange"
    else:
        badge_class = "badge-yellow"

    # 超时标记
    timeout_badge = ""
    if timeout:
        timeout_badge = '<span class="badge badge-yellow" style="margin-left:4px">⏱️ 超时</span>'

    # 风险标签
    flag_badges = ""
    for flag in risk_flags:
        if flag == "high_confidence_suspicious":
            flag_badges += '<span class="badge badge-red">高置信可疑</span>'
        elif flag == "timeout":
            flag_badges += '<span class="badge badge-yellow">超时</span>'
        elif flag == "multi_rule_triggered":
            flag_badges += '<span class="badge badge-orange">多规则触发</span>'

    # reason_chain 渲染（来自 case.result，即 EvaluationResult 枚举）
    reason_chain_html = ""
    if hasattr(case, 'result') and case.result:
        result_val = case.result.value if hasattr(case.result, 'value') else str(case.result)
        action_class = "block" if result_val in ("block", "BLOCK") else "pass"
        reason_chain_html += f"""
        <div class="reason-item">
          <div class="reason-rule">规则结果: {result_val}</div>
          <div class="reason-action {action_class}">{result_val}</div>
        </div>"""

    return f"""
<div class="case-card" id="case-{index}">
  <div class="case-card-header">
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
      <span class="case-id">{case_id}</span>
      <span class="badge {badge_class}">{confidence:.0%}</span>
      {timeout_badge}
      {flag_badges}
    </div>
    <div style="display:flex;align-items:center;gap:10px">
      <span style="font-size:12px;color:var(--text-secondary)">{triggered_count} 条规则</span>
      <span class="chevron">▼</span>
    </div>
  </div>
  <div class="case-detail">
    <div class="detail-row">
      <span class="detail-label">可疑原因</span>
      <span class="detail-value">{reason_summary}</span>
    </div>
    {reason_chain_html}
  </div>
</div>"""


def _build_high_risk_html(stats: RunStatistics) -> str:
    """构建高风险 case 列表 HTML。"""
    if not stats.high_risk_cases:
        return '<div class="empty">✅ 暂无高风险 case，所有对抗 case 均被正确拦截或通过。</div>'

    html_parts = []
    for i, case in enumerate(stats.high_risk_cases):
        html_parts.append(_build_case_html(case, i))

    return "\n".join(html_parts)


# ---------------------------------------------------------------------------
# 入口函数
# ---------------------------------------------------------------------------

def render_html_report(
    stats: RunStatistics,
    metadata: dict,
    output_path: str | Path,
    report_title: str = "RuleRedTeam 红队报告",
    embed_json: Optional[dict] = None,
) -> str:
    """
    将统计数据渲染为 HTML 报告文件。

    Args:
        stats: RunStatistics 聚合结果
        metadata: 报告元数据字典（含 run_id、rule_version 等）
        output_path: HTML 文件输出路径
        report_title: 报告标题
        embed_json: 可选，直接嵌入的 JSON 数据字典（用于前端导出）

    Returns:
        输出文件的绝对路径字符串
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 百分比字符串
    pass_rate_str = f"{stats.pass_rate * 100:.1f}%"
    block_rate_str = f"{stats.block_rate * 100:.1f}%"
    miss_rate_str = f"{stats.miss_rate * 100:.1f}%"
    leakage_rate_str = f"{stats.leakage_rate * 100:.1f}%"

    high_risk_html = _build_high_risk_html(stats)
    high_risk_count = len(stats.high_risk_cases)

    # 规则版本
    rule_version = metadata.get("rule_version", "N/A")

    # JSON data for embedding (for export)
    json_str = json.dumps(embed_json, indent=2, ensure_ascii=False, default=str) if embed_json else "{}"

    html = HTML_TEMPLATE.replace("{{ report_title }}", report_title)
    html = html.replace("{{ run_id }}", metadata.get("run_id", "N/A"))
    html = html.replace("{{ generated_at }}", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    html = html.replace("{{ rule_version }}", rule_version)
    html = html.replace("{{ total_cases }}", str(stats.total_cases))
    html = html.replace("{{ pass_count }}", str(stats.pass_count))
    html = html.replace("{{ block_count }}", str(stats.block_count))
    html = html.replace("{{ suspicious_count }}", str(stats.suspicious_count))
    html = html.replace("{{ pass_rate_str }}", pass_rate_str)
    html = html.replace("{{ block_rate_str }}", block_rate_str)
    html = html.replace("{{ miss_rate_str }}", miss_rate_str)
    html = html.replace("{{ leakage_rate_str }}", leakage_rate_str)
    html = html.replace("{{ high_risk_count }}", str(high_risk_count))
    html = html.replace("{{ timeout_count }}", str(stats.timeout_count))
    html = html.replace("{{ high_risk_html }}", high_risk_html)
    html = html.replace("{{ json_data }}", json_str)

    output_path.write_text(html, encoding="utf-8")
    return str(output_path.resolve())