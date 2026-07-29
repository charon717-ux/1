import { useState } from 'react'

import { StatusBadge } from '../components/StatusBadge'
import { api, ApiError } from '../lib/api'
import type { DataClassification, DocumentResponse, ExcelImportReport } from '../types/api'

export function UploadPage() {
  const [mode, setMode] = useState<'document' | 'excel'>('document')
  const [file, setFile] = useState<File | null>(null)
  const [classification, setClassification] = useState<DataClassification>('synthetic')
  const [confirmed, setConfirmed] = useState(false)
  const [loading, setLoading] = useState(false)
  const [document, setDocument] = useState<DocumentResponse | null>(null)
  const [report, setReport] = useState<ExcelImportReport | null>(null)
  const [error, setError] = useState<{ code: string; message: string } | null>(null)

  const submit = async () => {
    if (!file || !confirmed) return
    setLoading(true)
    setError(null)
    setDocument(null)
    setReport(null)
    try {
      if (mode === 'document') setDocument(await api.uploadDocument(file, classification))
      else setReport(await api.importExcel(file, classification))
    } catch (caught) {
      const safe = caught instanceof ApiError ? caught : new ApiError('UPLOAD_FAILED', '上传失败', 0)
      setError({ code: safe.code, message: safe.message })
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <p className="eyebrow">DOCUMENT INTAKE</p>
          <h1>文件入口</h1>
          <p>上传前先确认数据等级；所有文件都会经过格式、内容和提示词注入预检。</p>
        </div>
      </header>

      <section className="panel upload-panel">
        <div className="segmented" role="group" aria-label="导入类型">
          <button type="button" className={mode === 'document' ? 'active' : ''} onClick={() => setMode('document')}>文档解析</button>
          <button type="button" className={mode === 'excel' ? 'active' : ''} onClick={() => setMode('excel')}>Excel 批量校验</button>
        </div>
        <label className="file-drop">
          <span>{file ? file.name : mode === 'document' ? '选择 PDF、DOCX、Markdown 或 TXT' : '选择 XLSX 文件'}</span>
          <input
            aria-label="选择文件"
            type="file"
            accept={mode === 'document' ? '.pdf,.docx,.md,.txt' : '.xlsx'}
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        </label>
        <div className="form-row">
          <label>
            数据等级
            <select value={classification} onChange={(event) => setClassification(event.target.value as DataClassification)}>
              <option value="synthetic">合成数据</option>
              <option value="public">公开资料</option>
            </select>
          </label>
          <label className="checkbox-label">
            <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
            我确认文件不包含秘密、敏感个人信息或未经授权资料
          </label>
        </div>
        <button type="button" className="button button--primary" disabled={!file || !confirmed || loading} onClick={submit}>
          {loading ? '正在预检…' : '安全预检并上传'}
        </button>
      </section>

      {error && <div className="error-banner" role="alert"><strong>{error.message}</strong><code>{error.code}</code></div>}
      {document && (
        <section className={document.status === 'quarantined' ? 'result-card result-card--danger' : 'result-card'} role={document.status === 'quarantined' ? 'alert' : undefined}>
          <div><p className="eyebrow">DOCUMENT RESULT</p><h2>{document.filename}</h2></div>
          <StatusBadge status={document.status} />
          {document.status === 'quarantined' && <p>已隔离：{document.security_report.reason_codes.join('、')}</p>}
          {document.text_preview && <p className="preview">{document.text_preview}</p>}
        </section>
      )}
      {report && (
        <section className="result-card">
          <h2>Excel 校验完成</h2>
          <div className="stats"><span>总行数 <strong>{report.total_rows}</strong></span><span>通过 <strong>{report.accepted_rows}</strong></span><span>待补充 <strong>{report.needs_clarification_rows}</strong></span><span>失败 <strong>{report.failed_rows}</strong></span></div>
          <p>本阶段不会自动创建需求：requirements_created = {report.requirements_created}</p>
        </section>
      )}
    </div>
  )
}
