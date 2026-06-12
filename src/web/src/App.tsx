import { useState, useEffect } from 'react'
import ReportList from './components/ReportList'
import ReportDetail from './components/ReportDetail'
import Theme from './components/Theme'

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

function App() {
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null)
  const [report, setReport] = useState<RunResponse | null>(null)
  const [theme, setTheme] = useState<'light' | 'dark' | 'wecom'>('light')

  useEffect(() => {
    const saved = localStorage.getItem('theme') as 'light' | 'dark' | 'wecom' | null
    if (saved) setTheme(saved)
  }, [])

  useEffect(() => {
    localStorage.setItem('theme', theme)
    document.documentElement.setAttribute('data-theme', theme)
  }, [theme])

  useEffect(() => {
    if (!selectedRunId) return
    fetch(`/api/reports/${selectedRunId}`)
      .then(r => r.json())
      .then(data => setReport(data))
      .catch(console.error)
  }, [selectedRunId])

  const handleRunComplete = () => {
    setSelectedRunId(null)
    setReport(null)
  }

  return (
    <div className={`app theme-${theme}`}>
      <header className="app-header">
        <div className="header-inner">
          <div className="header-left">
            <h1 className="app-title">RuleRedTeam</h1>
            <span className="app-subtitle">临床规则对抗性红队工具</span>
          </div>
          <div className="header-right">
            <Theme current={theme} onChange={setTheme} />
          </div>
        </div>
      </header>
      <main className="app-main">
        {selectedRunId && report ? (
          <ReportDetail
            report={report}
            onBack={() => { setSelectedRunId(null); setReport(null) }}
          />
        ) : (
          <ReportList onSelect={setSelectedRunId} onRunComplete={handleRunComplete} />
        )}
      </main>
    </div>
  )
}

export default App