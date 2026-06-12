import { useState, useEffect, useCallback } from 'react'
import axios from 'axios'

interface ReportSummary {
  run_id: string
  created_at: string
  total_cases: number
  pass_count: number
  block_count: number
  suspicious_count: number
  block_rate: number
  suspicious_rate: number
  rule_version_hash: string
}

interface ReportListResponse {
  reports: ReportSummary[]
  total: number
  limit: number
  offset: number
}

interface RunStatus {
  run_id: string
  status: string
  total_cases: number
  current: number
  pass_count: number
  block_count: number
  suspicious_count: number
}

interface SuspiciousCaseCard {
  case_id: string
  input_data: Record<string, unknown>
  triggered_rules: string[]
  suspicious_chain: string | null
  score: number | null
  received_at: number
}

interface Props {
  onSelect: (runId: string) => void
  onRunComplete: () => void
}

type SortKey = 'created_at' | 'total_cases' | 'suspicious_rate' | 'block_rate'
type SortDir = 'asc' | 'desc'

const STATUS_COLORS: Record<string, string> = {
  pass: '#22c55e',
  block: '#ef4444',
  suspicious: '#f59e0b',
}

export default function ReportList({ onSelect, onRunComplete }: Props) {
  const [reports, setReports] = useState<ReportSummary[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [limit, setLimit] = useState(10)
  const [offset, setOffset] = useState(0)
  const [sortKey, setSortKey] = useState<SortKey>('created_at')
  const [sortDir, setSortDir] = useState<SortDir>('desc')
  const [running, setRunning] = useState<RunStatus | null>(null)
  const [wsConnected, setWsConnected] = useState(false)
  const [filterStatus, setFilterStatus] = useState<string>('all')
  const [liveCards, setLiveCards] = useState<SuspiciousCaseCard[]>([])

  const fetchReports = useCallback(async () => {
    setLoading(true)
    try {
      const res = await axios.get<ReportListResponse>('/api/reports', {
        params: { limit, offset },
      })
      setReports(res.data.reports)
      setTotal(res.data.total)
    } catch (e) {
      console.error('Failed to fetch reports', e)
    } finally {
      setLoading(false)
    }
  }, [limit, offset])

  useEffect(() => {
    fetchReports()
  }, [fetchReports])

  // WebSocket for real-time progress
  useEffect(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    // Connect to global WebSocket endpoint for all-run updates
    const wsUrl = `${protocol}//${window.location.host}/ws/global`
    let ws: WebSocket | null = null
    let retries = 0
    let retryTimer: ReturnType<typeof setTimeout> | null = null

    const connect = () => {
      ws = new WebSocket(wsUrl)
      ws.onopen = () => { setWsConnected(true); retries = 0 }
      ws.onclose = () => {
        setWsConnected(false)
        if (retries < 3) {
          retries++
          const delay = Math.min(2000 * retries, 10000)
          retryTimer = setTimeout(connect, delay)
        }
      }
      ws.onerror = () => { ws?.close() }
      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data)
          if (msg.event === 'progress' && msg.status === 'running') {
            setRunning({
              run_id: msg.run_id,
              status: 'running',
              total_cases: msg.total,
              current: msg.current,
              pass_count: 0,
              block_count: 0,
              suspicious_count: 0,
            })
          } else if (msg.event === 'suspicious_case') {
            setRunning(prev => prev ? {
              ...prev,
              suspicious_count: prev.suspicious_count + 1,
            } : prev)
            // Render real-time high-risk card (keep latest 5)
            const card: SuspiciousCaseCard = {
              case_id: msg.case?.case_id ?? `unknown-${Date.now()}`,
              input_data: msg.case?.input_data ?? {},
              triggered_rules: msg.case?.triggered_rules ?? [],
              suspicious_chain: msg.case?.suspicious_chain ?? null,
              score: msg.case?.score ?? null,
              received_at: Date.now(),
            }
            setLiveCards(prev => [card, ...prev].slice(0, 5))
          } else if (msg.event === 'run_completed') {
            setRunning(null)
            setLiveCards([])
            fetchReports()
            onRunComplete()
          }
        } catch { /* ignore parse errors */ }
      }
    }

    connect()
    return () => {
      ws?.close()
      if (retryTimer) clearTimeout(retryTimer)
    }
  }, [fetchReports, onRunComplete])

  const sortedReports = [...reports].sort((a, b) => {
    let cmp = 0
    switch (sortKey) {
      case 'created_at':
        cmp = new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
        break
      case 'total_cases':
        cmp = b.total_cases - a.total_cases
        break
      case 'suspicious_rate':
        cmp = b.suspicious_rate - a.suspicious_rate
        break
      case 'block_rate':
        cmp = b.block_rate - a.block_rate
        break
    }
    return sortDir === 'asc' ? -cmp : cmp
  })

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir(d => d === 'asc' ? 'desc' : 'asc')
    } else {
      setSortKey(key)
      setSortDir('desc')
    }
  }

  const handleRun = async () => {
    try {
      await axios.post('/api/run', {
        rules_dir: 'rules',
        max_cases: 50,
        baseline: false,
      })
    } catch (e) {
      console.error('Failed to trigger run', e)
    }
  }

  const totalPages = Math.ceil(total / limit)
  const currentPage = Math.floor(offset / limit) + 1

  return (
    <div className="report-list-page">
      {/* Running banner */}
      {running && (
        <div className="running-banner">
          <div className="running-info">
            <span className="running-dot" />
            <span>红队运行中: {running.run_id}</span>
            <span className="running-progress">
              {running.current} / {running.total_cases}
              ({Math.round((running.current / running.total_cases) * 100)}%)
            </span>
            <span className="running-suspicious">可疑: {running.suspicious_count}</span>
          </div>
          <div className="running-bar">
            <div
              className="running-bar-fill"
              style={{ width: `${(running.current / running.total_cases) * 100}%` }}
            />
          </div>
        </div>
      )}

      {/* Real-time high-risk case cards */}
      {liveCards.length > 0 && (
        <div className="live-cards-panel">
          <div className="live-cards-header">
            <span className="live-cards-title">实时高风险 Case</span>
            <span className="live-cards-count">{liveCards.length}</span>
          </div>
          <div className="live-cards-grid">
            {liveCards.map((card) => (
              <div key={`${card.case_id}-${card.received_at}`} className="live-card">
                <div className="live-card-header">
                  <span className="live-card-id">{card.case_id}</span>
                  {card.score !== null && (
                    <span className="live-card-score">{(card.score).toFixed(0)}分</span>
                  )}
                </div>
                <div className="live-card-chain">
                  {card.suspicious_chain || '无可疑原因链'}
                </div>
                {card.triggered_rules.length > 0 && (
                  <div className="live-card-rules">
                    {card.triggered_rules.map((r, i) => (
                      <span key={i} className="rule-tag">{r}</span>
                    ))}
                  </div>
                )}
                <div className="live-card-time">
                  {new Date(card.received_at).toLocaleTimeString('zh-CN')}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Controls */}
      <div className="report-list-controls">
        <div className="controls-left">
          <h2>报告列表</h2>
          <span className="ws-indicator" title={wsConnected ? '实时推送已连接' : '实时推送未连接'}>
            <span className={`ws-dot ${wsConnected ? 'connected' : ''}`} />
            {wsConnected ? '实时' : '离线'}
          </span>
        </div>
        <div className="controls-right">
          <button className="btn btn-primary" onClick={handleRun} disabled={!!running}>
            发起红队运行
          </button>
        </div>
      </div>

      {/* Sort/filter bar */}
      <div className="sort-bar">
        <span className="sort-label">排序:</span>
        {(['created_at', 'total_cases', 'suspicious_rate', 'block_rate'] as SortKey[]).map(key => (
          <button
            key={key}
            className={`sort-btn ${sortKey === key ? 'active' : ''}`}
            onClick={() => handleSort(key)}
          >
            {{
              created_at: '时间',
              total_cases: 'case数',
              suspicious_rate: '可疑率',
              block_rate: '拦截率',
            }[key]}
            {sortKey === key && (sortDir === 'asc' ? ' ↑' : ' ↓')}
          </button>
        ))}
        <span className="filter-label">筛选:</span>
        <select
          value={filterStatus}
          onChange={e => setFilterStatus(e.target.value)}
          className="filter-select"
        >
          <option value="all">全部</option>
          <option value="high-risk">高风险 (可疑率&gt;5%)</option>
        </select>
      </div>

      {/* Table */}
      {loading ? (
        <div className="loading">加载中...</div>
      ) : (
        <div className="report-table-wrap">
          <table className="report-table">
            <thead>
              <tr>
                <th>Run ID</th>
                <th>创建时间</th>
                <th>Case 总数</th>
                <th>通过</th>
                <th>拦截</th>
                <th>可疑</th>
                <th>可疑率</th>
                <th>拦截率</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {sortedReports
                .filter(r => filterStatus === 'all' || (filterStatus === 'high-risk' && r.suspicious_rate > 0.05))
                .map(r => (
                <tr key={r.run_id}>
                  <td className="run-id">{r.run_id}</td>
                  <td>{new Date(r.created_at).toLocaleString('zh-CN')}</td>
                  <td>{r.total_cases}</td>
                  <td style={{ color: STATUS_COLORS.pass }}>{r.pass_count}</td>
                  <td style={{ color: STATUS_COLORS.block }}>{r.block_count}</td>
                  <td style={{ color: STATUS_COLORS.suspicious }}>{r.suspicious_count}</td>
                  <td>{(r.suspicious_rate * 100).toFixed(1)}%</td>
                  <td>{(r.block_rate * 100).toFixed(1)}%</td>
                  <td>
                    <button className="btn btn-sm" onClick={() => onSelect(r.run_id)}>
                      查看详情
                    </button>
                  </td>
                </tr>
              ))}
              {sortedReports.length === 0 && (
                <tr>
                  <td colSpan={9} className="empty-row">
                    暂无报告，请先发起红队运行
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination */}
      <div className="pagination">
        <span className="page-info">
          共 {total} 条，第 {currentPage}/{totalPages} 页
        </span>
        <div className="page-btns">
          <button
            className="btn btn-sm"
            onClick={() => setOffset(0)}
            disabled={offset === 0}
          >首页</button>
          <button
            className="btn btn-sm"
            onClick={() => setOffset(o => Math.max(0, o - limit))}
            disabled={offset === 0}
          >上一页</button>
          <button
            className="btn btn-sm"
            onClick={() => setOffset(o => Math.min((totalPages - 1) * limit, o + limit))}
            disabled={offset >= (totalPages - 1) * limit}
          >下一页</button>
          <select
            value={limit}
            onChange={e => { setLimit(Number(e.target.value)); setOffset(0) }}
            className="limit-select"
          >
            {[10, 20, 50, 100].map(n => (
              <option key={n} value={n}>{n}/页</option>
            ))}
          </select>
        </div>
      </div>
    </div>
  )
}