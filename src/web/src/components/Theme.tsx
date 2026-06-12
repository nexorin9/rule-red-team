import './Theme.css'

interface Props {
  current: 'light' | 'dark' | 'wecom'
  onChange: (theme: 'light' | 'dark' | 'wecom') => void
}

export default function Theme({ current, onChange }: Props) {
  return (
    <div className="theme-switcher">
      <span className="theme-label">主题:</span>
      {(['light', 'dark', 'wecom'] as const).map(t => (
        <button
          key={t}
          className={`theme-btn ${current === t ? 'active' : ''}`}
          onClick={() => onChange(t)}
          title={{
            light: '亮色主题',
            dark: '暗色主题',
            wecom: '企业微信主题',
          }[t]}
        >
          {{
            light: '☀️ 亮',
            dark: '🌙 暗',
            wecom: '💼 企微',
          }[t]}
        </button>
      ))}
    </div>
  )
}