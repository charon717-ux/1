import { BoundaryNotice } from '../components/BoundaryNotice'

const STEPS = [
  ['01', '需求理解', '通过自然语言对话形成结构化、可追溯的需求画像。'],
  ['02', '冲突分析', '确定性规则检出重复、空间、时间、职责与政策冲突。'],
  ['03', '政策证据', '检索政策库，附页码定位、文号与适用性判定。'],
  ['04', '报告导出', '人工确认后一键导出 Word / Excel 需求分析报告。'],
]

export function HomePage({ onStart }: { onStart: () => void }) {
  return (
    <div className="page page--home">
      <header className="hero">
        <p className="eyebrow">LOW-ALTITUDE REQUIREMENT ENGINEERING</p>
        <h1>低空场景需求工程多智能体系统</h1>
        <p className="hero__lead">
          用自然语言描述低空场景需求，系统自动澄清、检出冲突、检索政策证据，输出可追溯的需求分析报告。
        </p>
        <div className="hero__actions">
          <button type="button" className="button button--primary" onClick={onStart}>
            开始需求分析
          </button>
          <span>混合冲突分析 · 政策证据链 · 报告导出</span>
        </div>
      </header>

      <section className="process-grid" aria-label="演示流程">
        {STEPS.map(([number, title, body]) => (
          <article key={number} className="process-card">
            <span>{number}</span>
            <h2>{title}</h2>
            <p>{body}</p>
          </article>
        ))}
      </section>

      <BoundaryNotice />
    </div>
  )
}
