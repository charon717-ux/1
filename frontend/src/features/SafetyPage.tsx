import { BoundaryNotice } from '../components/BoundaryNotice'

export function SafetyPage() {
  return (
    <div className="page">
      <header className="page-header">
        <div>
          <p className="eyebrow">DATA & SAFETY</p>
          <h1>数据安全与项目边界</h1>
          <p>所有输入都按不可信内容处理，输出始终保留人工判断责任。</p>
        </div>
      </header>
      <BoundaryNotice />
      <section className="safety-grid">
        <article className="panel">
          <h2>允许的数据</h2>
          <ul className="check-list">
            <li>公开发布且允许使用的资料</li>
            <li>匿名化、无真实个人信息的合成数据</li>
            <li>为本项目专门生成的演示文档</li>
          </ul>
        </article>
        <article className="panel panel--danger">
          <h2>禁止上传</h2>
          <ul className="check-list check-list--danger">
            <li>国家秘密、工作秘密和内部未公开材料</li>
            <li>敏感个人信息、真实密钥或身份号码</li>
            <li>未公开空域信息和未经授权的内部文件</li>
          </ul>
        </article>
      </section>
      <section className="panel">
        <h2>系统不会做什么</h2>
        <div className="tag-list">
          {['真实飞控', '航路规划', '空域审批', '安全保证', '供应商采购推荐', '政府正式决策'].map(
            (item) => <span key={item}>{item}</span>,
          )}
        </div>
      </section>
    </div>
  )
}
