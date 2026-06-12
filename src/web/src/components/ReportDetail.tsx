import { useEffect, useRef } from 'react'
import * as echarts from 'echarts'

interface CaseResult {
  case_id: string
  input_data: Record<string, unknown>
  evaluation: string
  triggered_rules: string[]
  suspicious_chain: string | null
  score: number | null
}

interface RunResponse {
  run_id: string
  status: string
  total_cases: number
  pass_count: number
  block_count: number
  suspicious_count: number
  block_rate: number
  suspicious_rate: number
  high_risk_cases: CaseResult[]
  started_at: string
  completed_at: string | null
}

interface Props {
  report: RunResponse
  onBack: () => void
}

export default function ReportDetail({ report, onBack }: Props) {
  const chartRef = useRef<HTMLDivElement>(null)
  const chartInstance = useRef<echarts.ECharts | null>(null)

  useEffect(() => {
    if (!chartRef.current) return
    chartInstance.current = echarts.init(chartRef.current)
    const option: echarts.EChartsOption = {
      title: {
        text: `Run ${report.run_id} · 拦截率统计`,
        left: 'center',
      },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
      },
      legend: {
        data: ['通过', '拦截', '可疑'],
        top: 30,
      },
      xAxis: {
        type: 'category',
        data: ['通过 (Pass)', '拦截 (Block)', '可疑 (Suspicious)'],
      },
      yAxis: {
        type: 'value',
        name: 'Case 数',
        max: report.total_cases,
      },
      series: [
        {
          name: '通过',
          type: 'bar',
          stack: 'total',
          data: [{ value: report.pass_count, itemStyle: { color: '#22c55e' } }],
          label: { show: true, formatter: `{c}` },
        },
        {
          name: '拦截',
          type: 'bar',
          stack: 'total',
          data: [{ value: report.block_count, itemStyle: { color: '#ef4444' } }],
          label: { show: true, formatter: `{c}` },
        },
        {
          name: '可疑',
          type: 'bar',
          stack: 'total',
          data: [{ value: report.suspicious_count, itemStyle: { color: '#f59e0b' } }],
          label: { show: true, formatter: `{c}` },
        },
      ],
      graphic: [
        {
          type: 'text',
          left: 'center',
          top: 70,
          style: {
            text: `总计: ${report.total_cases} cases`,
            fontSize: 12,
            fill: '#64748b',
          },
        },
      ],
    }
    chartInstance.current.setOption(option)
    return () => { chartInstance.current?.dispose() }
  }, [report])

  const exportJSON = () => {
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${report.run_id}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  const exportCSV = () => {
    const headers = ['case_id', 'evaluation', 'triggered_rules', 'suspicious_chain', 'score']
    const rows = report.high_risk_cases.map(c => [
      c.case_id,
      c.evaluation,
      (c.triggered_rules || []).join(';'),
      c.suspicious_chain || '',
      c.score?.toString() || '',
    ])
    const csv = [headers.join(','), ...rows.map(r => r.map(v => `"${String(v).replace(/"/g, '""')}"`).join(','))].join('\n')
    const blob = new Blob(['\uFEFF' + csv], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${report.run_id}_high_risk.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const printPage = () => { window.print() }

  return (
    <div className="report-detail-page">
      <div className="detail-header">
        <button className="btn btn-sm" onClick={onBack}>← 返回列表</button>
        <h2>报告详情: {report.run_id}</h2>
        <div className="detail-actions">
          <button className="btn btn-sm" onClick={exportJSON}>导出 JSON</button>
          <button className="btn btn-sm" onClick={exportCSV}>导出 CSV</button>
          <button className="btn btn-sm" onClick={printPage}>打印</button>
        </div>
      </div>

      {/* Summary cards */}
      <div className="summary-cards">
        <div className="summary-card">
          <span className="card-label">运行状态</span>
          <span className={`card-value status-badge ${report.status}`}>{report.status}</span>
        </div>
        <div className="summary-card">
          <span className="card-label">Case 总数</span>
          <span className="card-value">{report.total_cases}</span>
        </div>
        <div className="summary-card pass">
          <span className="card-label">通过</span>
          <span className="card-value">{report.pass_count} ({(report.total_cases > 0 ? (report.pass_count / report.total_cases * 100) : 0).toFixed(1)}%)</span>
        </div>
        <div className="summary-card block">
          <span className="card-label">拦截</span>
          <span className="card-value">{report.block_count} ({(report.block_rate * 100).toFixed(1)}%)</span>
        </div>
        <div className="summary-card suspicious">
          <span className="card-label">可疑 (漏拦截)</span>
          <span className="card-value">{report.suspicious_count} ({(report.suspicious_rate * 100).toFixed(1)}%)</span>
        </div>
        <div className="summary-card">
          <span className="card-label">开始时间</span>
          <span className="card-value">{new Date(report.started_at).toLocaleString('zh-CN')}</span>
        </div>
        {report.completed_at && (
          <div className="summary-card">
            <span className="card-label">完成时间</span>
            <span className="card-value">{new Date(report.completed_at).toLocaleString('zh-CN')}</span>
          </div>
        )}
      </div>

      {/* Chart */}
      <div className="chart-section">
        <div ref={chartRef} className="echarts-container" />
      </div>

      {/* High risk cases */}
      <div className="high-risk-section">
        <h3>高风险 Case 列表 (共 {report.high_risk_cases.length} 条)</h3>
        {report.high_risk_cases.length === 0 ? (
          <p className="empty-message">未发现高风险 case</p>
        ) : (
          <div className="case-cards">
            {report.high_risk_cases.map(c => (
              <details key={c.case_id} className="case-card">
                <summary className="case-summary">
                  <span className="case-id">{c.case_id}</span>
                  <span className={`eval-badge ${c.evaluation}`}>{c.evaluation}</span>
                  {c.score != null && <span className="case-score">可疑度: {c.score.toFixed(2)}</span>}
                </summary>
                <div className="case-body">
                  <div className="case-section">
                    <h4>触发规则</h4>
                    <ul>
                      {(c.triggered_rules || []).map((rule, i) => (
                        <li key={i}>{rule}</li>
                      ))}
                    </ul>
                  </div>
                  {c.suspicious_chain && (
                    <div className="case-section">
                      <h4>可疑原因链</h4>
                      <p className="suspicious-chain">{c.suspicious_chain}</p>
                    </div>
                  )}
                  <div className="case-section">
                    <h4>输入数据</h4>
                    <pre className="input-data">{JSON.stringify(c.input_data, null, 2)}</pre>
                  </div>
                </div>
              </details>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}