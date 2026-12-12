import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { loadPromptSet, startRunUC03, startRunUC04 } from '../api'
import type { Article, ClaimReport, PromptSet } from '../api'
import { ArticleView } from '../ArticleView'
import { RunProgressRail } from '../components/RunProgressRail'
import { UcBadge } from '../components/UcBadge'
import { FactCheckPanel } from '../FactCheckPanel'
import { PenIcon, PlayIcon, ShieldIcon, TraceIcon } from '../Icons'
import { getNavItem, resolveStudioView } from '../lib/navigation'
import { useWorkspace } from '../state/workspaceContext'
import { TraceInspector } from '../TraceInspector'

type StudioMode = 'write' | 'check'
type CanvasTab = 'article' | 'factcheck' | 'trace'

const MAX_PROMPTS = 8

function WritePromptForm({
  promptSet,
  initialTopic,
  isRunning,
  onSubmit,
}: {
  promptSet: PromptSet
  initialTopic: string
  isRunning: boolean
  onSubmit: (topic: string, selectedPromptIds: string[]) => Promise<void>
}) {
  const [topic, setTopic] = useState(initialTopic || promptSet.prompts[0]?.topic || '')
  const [picked, setPicked] = useState<string[]>(() =>
    promptSet.prompts.slice(0, 5).map((p) => p.id),
  )

  function togglePrompt(id: string) {
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    await onSubmit(topic.trim(), picked)
  }

  return (
    <form className="uc-form" onSubmit={handleSubmit}>
      <div className="field-group">
        <label className="field-label" htmlFor="studio-topic">
          Chủ đề bài viết
        </label>
        <input
          id="studio-topic"
          required
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="Ví dụ: sơn chống nóng mái tôn"
        />
      </div>

      <fieldset className="field-section">
        <legend>
          Câu hỏi mục tiêu (<span className="num">{picked.length}/{MAX_PROMPTS}</span> đã chọn)
        </legend>
        <div className="scroll table-scroll-cap">
          <table>
            <tbody>
              {promptSet.prompts.map((p) => (
                <tr key={p.id}>
                  <td style={{ width: '32px' }}>
                    <input
                      type="checkbox"
                      id={`studio-pick-${p.id}`}
                      checked={picked.includes(p.id)}
                      disabled={!picked.includes(p.id) && picked.length >= MAX_PROMPTS}
                      onChange={() => togglePrompt(p.id)}
                    />
                  </td>
                  <td>
                    <label htmlFor={`studio-pick-${p.id}`} style={{ cursor: 'pointer' }}>
                      {p.text}
                    </label>
                  </td>
                  <td>
                    <span className="badge">{p.intent}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </fieldset>

      <div className="form-actions">
        <button
          type="submit"
          className="btn btn--primary"
          disabled={isRunning || picked.length === 0}
          aria-busy={isRunning}
          style={{ width: '100%' }}
        >
          <PlayIcon />
          <span>{isRunning ? 'Đang tạo bản thảo…' : 'Tạo bản thảo GEO'}</span>
        </button>
      </div>
      {picked.length === 0 && (
        <p className="field-hint">Chọn ít nhất 1 câu hỏi mục tiêu để bắt đầu tạo bản thảo.</p>
      )}
    </form>
  )
}

export function StudioPage() {
  const {
    subTab,
    navigate,
    runs,
    streams,
    startWorkflowRun,
    activePromptSet,
    setActivePromptSet,
  } = useWorkspace()

  const mode: StudioMode = subTab === 'check' ? 'check' : 'write'
  const [prevMode, setPrevMode] = useState<StudioMode>(mode)
  const [canvasTab, setCanvasTab] = useState<CanvasTab>(mode === 'check' ? 'factcheck' : 'article')
  const [traceTarget, setTraceTarget] = useState<'studio_write' | 'studio_check'>(
    mode === 'check' ? 'studio_check' : 'studio_write',
  )

  if (mode !== prevMode) {
    setPrevMode(mode)
    setCanvasTab(mode === 'check' ? 'factcheck' : 'article')
    setTraceTarget(mode === 'check' ? 'studio_check' : 'studio_write')
  }

  // PromptSet loader state
  const [manualRunId, setManualRunId] = useState('')
  const [loadingPromptSet, setLoadingPromptSet] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  // Standalone fact-check form state
  const [manualTitle, setManualTitle] = useState('Bản thảo cần kiểm chứng')
  const [manualMarkdown, setManualMarkdown] = useState('')

  const nav = getNavItem('studio')
  const writeStream = streams.studio_write
  const checkStream = streams.studio_check

  const writeOutput = [...writeStream.events].reverse().find((e) => e.event === 'output')
  const generatedArticle = writeOutput?.article as Article | undefined

  const checkOutput = [...checkStream.events].reverse().find((e) => e.event === 'output')
  const claimReport = checkOutput?.report as ClaimReport | undefined

  const completedBrandRuns = useMemo(
    () => runs.filter((r) => r.uc === 'uc01' && r.status === 'done'),
    [runs],
  )

  function selectMode(next: StudioMode) {
    navigate('studio', { subTab: next })
    setCanvasTab(next === 'check' ? 'factcheck' : 'article')
    setTraceTarget(next === 'check' ? 'studio_check' : 'studio_write')
  }

  async function handleSelectBrandRun(runId: string) {
    if (!runId) return
    setLoadError(null)
    setLoadingPromptSet(true)
    try {
      const set = await loadPromptSet(runId)
      setActivePromptSet({ set, runId, topic: set.prompts[0]?.topic || '' })
    } catch (err) {
      setLoadError((err as Error).message)
    } finally {
      setLoadingPromptSet(false)
    }
  }

  async function handleWriteArticle(topic: string, selectedIds: string[]) {
    if (!activePromptSet) return
    const selectedPrompts = activePromptSet.set.prompts.filter((p) => selectedIds.includes(p.id))
    setCanvasTab('article')
    setTraceTarget('studio_write')
    await startWorkflowRun('studio_write', () => startRunUC03(topic, selectedPrompts))
  }

  async function handleFactCheckGenerated() {
    if (!generatedArticle) return
    setCanvasTab('factcheck')
    setTraceTarget('studio_check')
    await startWorkflowRun('studio_check', () => startRunUC04(generatedArticle))
  }

  async function handleFactCheckManual(e: FormEvent) {
    e.preventDefault()
    if (!manualMarkdown.trim()) return
    const standaloneArticle: Article = {
      outline: {
        title: manualTitle.trim() || 'Bản thảo kiểm chứng',
        meta_description: '',
        primary_keyword: '',
        secondary_keywords: [],
        target_prompts: [],
        sections: [],
        faq: [],
      },
      markdown: manualMarkdown,
      citations: [],
      notes: [],
    }
    setCanvasTab('factcheck')
    setTraceTarget('studio_check')
    await startWorkflowRun('studio_check', () => startRunUC04(standaloneArticle))
  }

  const { railWorkflow, activeTraceRunId, closeTraceTab } = resolveStudioView({
    mode,
    canvasTab,
    traceTarget,
    writeRunId: writeStream.runId,
    checkRunId: checkStream.runId,
    hasArticle: Boolean(generatedArticle),
    hasReport: Boolean(claimReport),
  })

  return (
    <div className="section-block">
      <div className="page-head">
        <div className="page-head__copy">
          <div className="page-head__title-row">
            <h1>{nav.title}</h1>
            <UcBadge code="UC-03" k="K1 · K2" />
            <UcBadge code="UC-04" k="K3 · K6 · K7" />
          </div>
          <p className="lead">{nav.lead}</p>
        </div>

        <div className="subtabs" role="tablist" aria-label="Chế độ tòa soạn">
          <button
            type="button"
            role="tab"
            className="subtab-btn"
            aria-selected={mode === 'write'}
            onClick={() => selectMode('write')}
          >
            <PenIcon width={14} height={14} />
            <span>Soạn bài mới</span>
          </button>
          <button
            type="button"
            role="tab"
            className="subtab-btn"
            aria-selected={mode === 'check'}
            onClick={() => selectMode('check')}
          >
            <ShieldIcon width={14} height={14} />
            <span>Kiểm chứng bản thảo</span>
          </button>
        </div>
      </div>

      {/* Folia-inspired 2-column Studio layout */}
      <div className="studio-grid">
        <aside className="studio-rail">
          <section className="panel uc-form">
            <div className="panel__head" style={{ marginBottom: 0 }}>
              <h3>{mode === 'write' ? 'Thông tin bài viết' : 'Bản thảo cần kiểm chứng'}</h3>
            </div>

            {mode === 'write' ? (
              <>
                <div className="field-group">
                  <label className="field-label" htmlFor="studio-prompt-source">
                    Bộ câu hỏi khách hàng
                  </label>
                  {completedBrandRuns.length > 0 ? (
                    <select
                      id="studio-prompt-source"
                      value={activePromptSet?.runId ?? ''}
                      disabled={loadingPromptSet}
                      onChange={(e) => void handleSelectBrandRun(e.target.value)}
                    >
                      <option value="">-- Chọn từ phiên phân tích thương hiệu --</option>
                      {completedBrandRuns.map((r) => (
                        <option key={r.run_id} value={r.run_id}>
                          {new Date(r.created_at).toLocaleString('vi-VN')} ({r.run_id.slice(0, 8)})
                        </option>
                      ))}
                    </select>
                  ) : (
                    <p className="muted" style={{ fontSize: 'var(--text-xs)' }}>
                      Chưa có bộ câu hỏi nào.{' '}
                      <button
                        type="button"
                        className="link"
                        style={{ padding: 0, minHeight: 'auto' }}
                        onClick={() => navigate('brand', { subTab: 'brief' })}
                      >
                        Phân tích brief thương hiệu →
                      </button>
                    </p>
                  )}

                  {activePromptSet && (
                    <p className="field-hint">
                      Đang dùng {activePromptSet.set.prompts.length} câu hỏi từ phiên{' '}
                      <code className="num">{activePromptSet.runId.slice(0, 8) || 'hiện tại'}</code>.
                    </p>
                  )}

                  <details>
                    <summary>Nạp bằng mã phiên phân tích (tuỳ chọn)</summary>
                    <div className="field-row">
                      <input
                        aria-label="Mã phiên phân tích thương hiệu"
                        value={manualRunId}
                        onChange={(e) => setManualRunId(e.target.value)}
                        placeholder="Mã 32 ký tự hex"
                      />
                      <button
                        type="button"
                        className="btn btn--quiet btn--compact"
                        disabled={
                          loadingPromptSet || !/^[0-9a-f]{32}$/.test(manualRunId.trim().toLowerCase())
                        }
                        onClick={() => void handleSelectBrandRun(manualRunId.trim().toLowerCase())}
                      >
                        {loadingPromptSet ? 'Đang tải…' : 'Tải'}
                      </button>
                    </div>
                  </details>

                  {loadError && (
                    <p className="field-error" role="alert">
                      {loadError}
                    </p>
                  )}
                </div>

                {activePromptSet && (
                  <WritePromptForm
                    key={activePromptSet.runId || 'inline'}
                    promptSet={activePromptSet.set}
                    initialTopic={activePromptSet.topic || ''}
                    isRunning={writeStream.status === 'running'}
                    onSubmit={handleWriteArticle}
                  />
                )}
              </>
            ) : (
              <form className="uc-form" onSubmit={handleFactCheckManual}>
                <div className="field-group">
                  <label className="field-label" htmlFor="check-title">
                    Tiêu đề bài viết
                  </label>
                  <input
                    id="check-title"
                    required
                    value={manualTitle}
                    onChange={(e) => setManualTitle(e.target.value)}
                    placeholder="Tiêu đề bài viết cần kiểm chứng"
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="check-markdown">
                    Nội dung bài viết (Markdown)
                  </label>
                  <textarea
                    id="check-markdown"
                    required
                    rows={10}
                    value={manualMarkdown}
                    onChange={(e) => setManualMarkdown(e.target.value)}
                    placeholder="Dán nội dung bài viết vào đây để bộ kiểm chứng tách từng khẳng định số liệu và đối chiếu nguồn..."
                  />
                </div>
                <div className="form-actions">
                  <button
                    type="submit"
                    className="btn btn--primary"
                    disabled={checkStream.status === 'running' || !manualMarkdown.trim()}
                    aria-busy={checkStream.status === 'running'}
                    style={{ width: '100%' }}
                  >
                    <ShieldIcon />
                    <span>
                      {checkStream.status === 'running'
                        ? 'Đang kiểm chứng sự thật…'
                        : 'Kiểm chứng sự thật'}
                    </span>
                  </button>
                </div>
              </form>
            )}
          </section>

          <RunProgressRail
            workflow={railWorkflow}
            title={railWorkflow === 'studio_check' ? 'Tiến độ kiểm chứng' : 'Tiến độ tạo bài'}
            showingTrace={canvasTab === 'trace'}
            onToggleTrace={() => {
              setTraceTarget(railWorkflow)
              setCanvasTab((t) => (t === 'trace' ? closeTraceTab : 'trace'))
            }}
          />
        </aside>

        <section className="studio-canvas" aria-label="Không gian bản thảo và kiểm chứng">
          {!generatedArticle && !claimReport && !activeTraceRunId ? (
            <div className="studio-canvas__empty">
              <span className="studio-canvas__empty-icon">
                <PenIcon width={22} height={22} />
              </span>
              <h2>Chưa có bản thảo</h2>
              <p className="muted" style={{ maxWidth: '46ch' }}>
                Chọn bộ câu hỏi và bấm <strong>Tạo bản thảo GEO</strong> ở cột bên trái, hoặc chuyển sang tab{' '}
                <strong>Kiểm chứng bản thảo</strong> để kiểm tra số liệu của một bài viết có sẵn.
              </p>
            </div>
          ) : (
            <>
              <div className="studio-canvas__bar">
                <div className="subtabs" role="tablist" aria-label="Chế độ xem bản thảo">
                  <button
                    type="button"
                    role="tab"
                    className="subtab-btn"
                    aria-selected={canvasTab === 'article'}
                    onClick={() => {
                      setCanvasTab('article')
                      setTraceTarget('studio_write')
                    }}
                  >
                    Bản thảo &amp; Trích dẫn
                    {generatedArticle && (
                      <span className="badge num">{generatedArticle.citations.length}</span>
                    )}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    className="subtab-btn"
                    aria-selected={canvasTab === 'factcheck'}
                    onClick={() => {
                      setCanvasTab('factcheck')
                      setTraceTarget('studio_check')
                    }}
                  >
                    Kiểm chứng sự thật
                    {claimReport && (
                      <span className="badge num">{claimReport.claims.length}</span>
                    )}
                  </button>
                  {activeTraceRunId && (
                    <button
                      type="button"
                      role="tab"
                      className="subtab-btn"
                      aria-selected={canvasTab === 'trace'}
                      onClick={() => setCanvasTab('trace')}
                    >
                      <TraceIcon width={14} height={14} />
                      <span>Trace &amp; Trích dẫn</span>
                    </button>
                  )}
                </div>

                {generatedArticle && (
                  <button
                    type="button"
                    className="btn btn--primary btn--compact"
                    disabled={checkStream.status === 'running'}
                    onClick={() => void handleFactCheckGenerated()}
                  >
                    <ShieldIcon width={14} height={14} />
                    <span>
                      {checkStream.status === 'running'
                        ? 'Đang kiểm chứng…'
                        : 'Kiểm chứng sự thật bài này'}
                    </span>
                  </button>
                )}
              </div>

              {canvasTab === 'article' &&
                (generatedArticle ? (
                  <ArticleView article={generatedArticle} />
                ) : (
                  <div className="empty-state">
                    <p className="empty-state__title">Chưa có bản thảo được sinh trong phiên này.</p>
                    <p className="muted">
                      Bấm <strong>Tạo bản thảo GEO</strong> ở cột trái hoặc xem kết quả ở tab{' '}
                      <strong>Kiểm chứng sự thật</strong>.
                    </p>
                  </div>
                ))}

              {canvasTab === 'factcheck' &&
                (claimReport ? (
                  <FactCheckPanel report={claimReport} events={checkStream.events} />
                ) : (
                  <div className="empty-state">
                    <p className="empty-state__title">
                      {checkStream.status === 'running'
                        ? 'Đang kiểm chứng các khẳng định trong bài…'
                        : 'Chưa có báo cáo kiểm chứng sự thật.'}
                    </p>
                    <p className="muted">
                      {generatedArticle
                        ? 'Bấm nút "Kiểm chứng sự thật bài này" ở thanh trên để đối chiếu toàn bộ số liệu của bài vừa viết.'
                        : 'Chuyển sang tab Kiểm chứng bản thảo bên trái để dán bài cần kiểm tra.'}
                    </p>
                  </div>
                ))}

              {canvasTab === 'trace' && activeTraceRunId && (
                <div className="section-block">
                  {writeStream.runId && checkStream.runId && (
                    <div className="row-actions">
                      <span className="muted" style={{ fontSize: 'var(--text-xs)' }}>
                        Chọn phiên trace:
                      </span>
                      <button
                        type="button"
                        className={`btn btn--compact ${traceTarget === 'studio_write' ? 'btn--primary' : 'btn--quiet'}`}
                        onClick={() => setTraceTarget('studio_write')}
                      >
                        Soạn bài ({writeStream.runId.slice(0, 8)})
                      </button>
                      <button
                        type="button"
                        className={`btn btn--compact ${traceTarget === 'studio_check' ? 'btn--primary' : 'btn--quiet'}`}
                        onClick={() => setTraceTarget('studio_check')}
                      >
                        Kiểm chứng ({checkStream.runId.slice(0, 8)})
                      </button>
                    </div>
                  )}
                  <TraceInspector
                    runId={activeTraceRunId}
                    onClose={() => setCanvasTab(closeTraceTab)}
                  />
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  )
}
