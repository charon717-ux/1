import { BoundaryNotice } from '../components/BoundaryNotice'

const STEPS = [
  ['01', '需求理解', '通过自然交流理解业务问题，实时形成可追溯需求画像。'],
  ['02', '证据检索', '先做权限与地区过滤，再引用公开或合成资料。'],
  ['03', '能力匹配', '呈现覆盖、缺口、冲突和人工核验标记。'],
  ['04', '人工确认', 'POC 与审核结果必须由人确认后才算完成。'],
]

export function HomePage({ onStart }: { onStart: () => void }) {
  return (
    <div className="page page--home">
      <header className="hero">
        <p className="eyebrow">LOW-ALTITUDE REQUIREMENT ENGINEERING</p>
        <h1>低空应用需求分析 Agent</h1>
        <p className="hero__lead">
          与低空行业顾问自然交流，逐步完成场景澄清、政策证据检索、能力匹配和 POC 草案生成。
        </p>
        <div className="hero__actions">
          <button type="button" className="button button--primary" onClick={onStart}>
            开始需求分析
          </button>
          <span>受控 AI 需求访谈 · 结构化需求工程</span>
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
