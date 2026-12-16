import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { loadPromptSet, startRunUC02 } from '../api'
import type { PromptSet, ResearchReport, RunSummary } from '../api'
import { PromptPicker } from '../components/PromptPicker'
import { RunProgressRail } from '../components/RunProgressRail'
import { UcBadge } from '../components/UcBadge'
import { AlertIcon, CloseIcon, PlayIcon, PlusIcon, ShieldIcon, SparklesIcon } from '../Icons'
import { getConfigHealthNotice, getNavItem } from '../lib/navigation'
import { pickInitialPromptIds } from '../lib/prompts'
import { ResearchReportView } from '../Results'
import { useWorkspace } from '../state/workspaceContext'
import { TraceInspector } from '../TraceInspector'

type ResearchSubTab = 'run' | 'sources'

const MAX_PICKED_QUESTIONS = 8
const DEFAULT_PICK_COUNT = 4

const DEFAULT_QUESTIONS = [
  'Tuân thủ QCVN 09:2017/BXD có thể tiết kiệm bao nhiêu phần trăm năng lượng?',
  'Nhiệt độ mặt mái tôn mùa hè có thể lên tới bao nhiêu độ C?',
]

function ResearchForm({
  initialTopic,
  initialQuestions,
  isRunning,
  onSubmit,
  activePromptSet,
  completedBrandRuns,
  onLoadBrandRun,
  loadingPromptSet,
  loadError,
}: {
  initialTopic: string
  initialQuestions: string[]
  isRunning: boolean
  onSubmit: (topic: string, questions: string[]) => Promise<void>
  activePromptSet: { set: PromptSet; runId: string; topic?: string } | null
  completedBrandRuns: RunSummary[]
  onLoadBrandRun: (runId: string) => Promise<PromptSet | null>
  loadingPromptSet: boolean
  loadError: string | null
}) {
  const [topic, setTopic] = useState(initialTopic)
  const [questions, setQuestions] = useState<string[]>(
    initialQuestions.length > 0 ? initialQuestions : DEFAULT_QUESTIONS,
  )
  const [pickerOpen, setPickerOpen] = useState(false)
  const [pickedIds, setPickedIds] = useState<string[]>([])

  const canOpenPicker = Boolean(activePromptSet?.set.prompts.length || completedBrandRuns.length > 0)

  function openPickerWith(promptSet: PromptSet | null) {
    if (promptSet) {
      setPickedIds(
        pickInitialPromptIds(
          promptSet.prompts,
          questions,
          DEFAULT_PICK_COUNT,
          MAX_PICKED_QUESTIONS,
        ),
      )
    }
    setPickerOpen(true)
  }

  async function handleTogglePicker() {
    if (pickerOpen) {
      setPickerOpen(false)
      return
    }
    if (activePromptSet?.set.prompts.length) {
      openPickerWith(activePromptSet.set)
      return
    }
    setPickerOpen(true)
    if (completedBrandRuns.length > 0) {
      const loaded = await onLoadBrandRun(completedBrandRuns[0].run_id)
      if (loaded) openPickerWith(loaded)
    }
  }

  async function handleSelectBrandRun(runId: string) {
    if (!runId) return
    const loaded = await onLoadBrandRun(runId)
    if (loaded) {
      setPickedIds(
        pickInitialPromptIds(
          loaded.prompts,
          questions,
          DEFAULT_PICK_COUNT,
          MAX_PICKED_QUESTIONS,
        ),
      )
    }
  }

  function handleApplyPicked() {
    if (!activePromptSet || pickedIds.length === 0) return
    const selected = activePromptSet.set.prompts.filter((p) => pickedIds.includes(p.id))
    if (selected.length === 0) return
    setQuestions(selected.map((p) => p.text))
    const nextTopic = activePromptSet.topic || selected[0]?.topic
    if (nextTopic) setTopic(nextTopic)
    setPickerOpen(false)
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    await onSubmit(
      topic.trim(),
      questions.filter((q) => q.trim()),
    )
  }

  return (
    <form className="uc-form" onSubmit={handleSubmit}>
      <div className="field-group">
        <div className="field-label-row">
          <label className="field-label" htmlFor="research-topic">
            Chủ đề nghiên cứu
          </label>
          {canOpenPicker && (
            <button
              type="button"
              className="btn btn--quiet btn--compact"
              onClick={() => void handleTogglePicker()}
            >
              <SparklesIcon width={14} height={14} />
              <span>{pickerOpen ? 'Ẩn danh sách Thương hiệu' : 'Chọn từ câu hỏi Thương hiệu'}</span>
            </button>
          )}
        </div>
        <input
          id="research-topic"
          required
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="Ví dụ: sơn chống nóng mái tôn"
        />
      </div>

      {pickerOpen && (
        <fieldset className="field-section">
          <legend>
            Chọn từ bộ câu hỏi Thương hiệu (
            <span className="num">
              {pickedIds.length}/{MAX_PICKED_QUESTIONS}
            </span>{' '}
            đã chọn)
          </legend>

          {completedBrandRuns.length > 0 && (
            <div className="field-group">
              <label className="field-label" htmlFor="research-prompt-source">
                Phiên phân tích thương hiệu (UC-01)
              </label>
              <select
                id="research-prompt-source"
                value={activePromptSet?.runId ?? ''}
                disabled={loadingPromptSet}
                onChange={(e) => void handleSelectBrandRun(e.target.value)}
              >
                <option value="">-- Chọn phiên đã hoàn tất --</option>
                {completedBrandRuns.map((r) => (
                  <option key={r.run_id} value={r.run_id}>
                    {new Date(r.created_at).toLocaleString('vi-VN')} ({r.run_id.slice(0, 8)})
                  </option>
                ))}
              </select>
            </div>
          )}

          {loadingPromptSet && <p className="field-hint">Đang tải bộ câu hỏi từ phiên Thương hiệu…</p>}
          {loadError && (
            <p className="field-error" role="alert">
              {loadError}
            </p>
          )}

          {activePromptSet && activePromptSet.set.prompts.length > 0 && (
            <>
              <PromptPicker
                prompts={activePromptSet.set.prompts}
                selectedIds={pickedIds}
                maxCount={MAX_PICKED_QUESTIONS}
                idPrefix="research-pick"
                onChange={setPickedIds}
              />
              <div className="row-actions">
                <button
                  type="button"
                  className="btn btn--primary btn--compact"
                  disabled={pickedIds.length === 0}
                  onClick={handleApplyPicked}
                >
                  Áp dụng {pickedIds.length} câu hỏi đã chọn
                </button>
                <button
                  type="button"
                  className="btn btn--quiet btn--compact"
                  onClick={() => setPickerOpen(false)}
                >
                  Đóng
                </button>
              </div>
            </>
          )}
        </fieldset>
      )}

      <fieldset className="field-section">
        <legend>Câu hỏi cần tìm nguồn &amp; dẫn chứng ({questions.length})</legend>
        {questions.map((q, i) => (
          <div key={i} className="field-row">
            <input
              aria-label={`Câu hỏi ${i + 1}`}
              required={i === 0}
              value={q}
              onChange={(e) =>
                setQuestions(questions.map((item, j) => (j === i ? e.target.value : item)))
              }
              placeholder={`Câu hỏi ${i + 1}`}
            />
            {questions.length > 1 && (
              <button
                type="button"
                className="btn btn--quiet btn--compact"
                aria-label={`Xoá câu hỏi ${i + 1}`}
                title="Xoá câu hỏi"
                onClick={() => setQuestions(questions.filter((_, j) => j !== i))}
              >
                <CloseIcon width={14} height={14} />
              </button>
            )}
          </div>
        ))}
        <div>
          <button
            type="button"
            className="btn btn--quiet btn--compact"
            onClick={() => setQuestions([...questions, ''])}
          >
            <PlusIcon />
            <span>Thêm câu hỏi</span>
          </button>
        </div>
      </fieldset>

      <div className="form-actions">
        <button
          type="submit"
          className="btn btn--primary"
          disabled={isRunning}
          aria-busy={isRunning}
        >
          <PlayIcon />
          <span>{isRunning ? 'Đang nghiên cứu nguồn…' : 'Bắt đầu nghiên cứu'}</span>
        </button>
      </div>
    </form>
  )
}

export function ResearchPage() {
  const {
    subTab,
    navigate,
    config,
    configError,
    runs,
    streams,
    startWorkflowRun,
    researchSeed,
    activePromptSet,
    setActivePromptSet,
  } = useWorkspace()

  const activeTab: ResearchSubTab = subTab === 'sources' ? 'sources' : 'run'
  const [showTrace, setShowTrace] = useState(false)
  const [loadingPromptSet, setLoadingPromptSet] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const nav = getNavItem('research')
  const stream = streams.research
  const output = [...stream.events].reverse().find((e) => e.event === 'output')
  const report = output?.report as ResearchReport | undefined

  const completedBrandRuns = useMemo(
    () => runs.filter((r) => r.uc === 'uc01' && r.status === 'done'),
    [runs],
  )

  function selectTab(next: ResearchSubTab) {
    navigate('research', { subTab: next })
  }

  async function handleLoadBrandRun(runId: string): Promise<PromptSet | null> {
    setLoadError(null)
    setLoadingPromptSet(true)
    try {
      const set = await loadPromptSet(runId)
      setActivePromptSet({ set, runId, topic: set.prompts[0]?.topic || '' })
      return set
    } catch (err) {
      setLoadError((err as Error).message)
      return null
    } finally {
      setLoadingPromptSet(false)
    }
  }

  async function handleRun(topic: string, questions: string[]) {
    setShowTrace(false)
    await startWorkflowRun('research', () => startRunUC02(topic, questions))
  }

  const allowlist = config?.allowlist ?? { A: [], B: [], C: [] }
  const sourcesNotice = getConfigHealthNotice(configError, allowlist)

  return (
    <div className="section-block">
      <div className="page-head">
        <div className="page-head__copy">
          <div className="page-head__title-row">
            <h1>{nav.title}</h1>
            <UcBadge code="UC-02" k="K2 · K3 · K8" />
          </div>
          <p className="lead">{nav.lead}</p>
        </div>

        <div className="subtabs" role="tablist" aria-label="Phân mục nghiên cứu">
          <button
            type="button"
            role="tab"
            className="subtab-btn"
            aria-selected={activeTab === 'run'}
            onClick={() => selectTab('run')}
          >
            Nghiên cứu chủ đề
          </button>
          <button
            type="button"
            role="tab"
            className="subtab-btn"
            aria-selected={activeTab === 'sources'}
            onClick={() => selectTab('sources')}
          >
            Nguồn tin cậy ({allowlist.A.length + allowlist.B.length + allowlist.C.length})
          </button>
        </div>
      </div>

      {activeTab === 'run' && (
        <>
          <div className="workbench">
            <section className="panel">
              <ResearchForm
                key={researchSeed?.id ?? 0}
                initialTopic={researchSeed?.topic || 'sơn chống nóng mái tôn'}
                initialQuestions={researchSeed?.questions ?? DEFAULT_QUESTIONS}
                isRunning={stream.status === 'running'}
                onSubmit={handleRun}
                activePromptSet={activePromptSet}
                completedBrandRuns={completedBrandRuns}
                onLoadBrandRun={handleLoadBrandRun}
                loadingPromptSet={loadingPromptSet}
                loadError={loadError}
              />
            </section>

            <aside className="telemetry-rail">
              <RunProgressRail
                workflow="research"
                title="Tiến độ nghiên cứu nguồn"
                showingTrace={showTrace}
                onToggleTrace={() => setShowTrace((v) => !v)}
              />
            </aside>
          </div>

          {report && (
            <div className="results-stage">
              <ResearchReportView report={report} events={stream.events} />
            </div>
          )}

          {showTrace && stream.runId && (
            <div className="results-stage">
              <TraceInspector runId={stream.runId} onClose={() => setShowTrace(false)} />
            </div>
          )}
        </>
      )}

      {activeTab === 'sources' && (
        <section className="section-block">
          {sourcesNotice && (
            <div className="alert alert--warning" role="alert">
              <div className="alert__head">
                <AlertIcon />
                <h3>
                  {sourcesNotice.kind === 'error'
                    ? 'Không tải được danh sách nguồn tin cậy'
                    : 'Chưa có tên miền nào trong Allowlist'}
                </h3>
              </div>
              <p>{sourcesNotice.message}</p>
            </div>
          )}

          <div className="alert alert--info" role="note">
            <div className="alert__head">
              <ShieldIcon />
              <h3>Nguyên tắc tin cậy nguồn (Allowlist &amp; Luật bằng chứng)</h3>
            </div>
            <p className="muted">
              Mọi yêu cầu tìm kiếm và tải trang chỉ được phép truy cập các tên miền dưới đây (kiểm tra lại sau mỗi lần chuyển hướng, timeout 15 giây).
              Mọi số liệu kỹ thuật trong bài viết cần <strong>≥ 1 nguồn Tier A</strong> hoặc <strong>≥ 2 nguồn Tier B</strong> độc lập.
            </p>
          </div>

          <div className="tier-grid">
            <div className="panel section-block">
              <div className="section-head">
                <h3>Tier A — Cơ quan &amp; Tiêu chuẩn</h3>
                <span className="badge badge--success num">{allowlist.A.length}</span>
              </div>
              <p className="muted" style={{ fontSize: 'var(--text-xs)' }}>
                Cơ quan nhà nước, viện nghiên cứu, tiêu chuẩn kỹ thuật (QCVN/TCVN).
              </p>
              <div className="domain-chip-list">
                {allowlist.A.map((domain) => (
                  <code key={domain}>{domain}</code>
                ))}
              </div>
            </div>

            <div className="panel section-block">
              <div className="section-head">
                <h3>Tier B — Báo chí &amp; Kỹ thuật</h3>
                <span className="badge badge--info num">{allowlist.B.length}</span>
              </div>
              <p className="muted" style={{ fontSize: 'var(--text-xs)' }}>
                Báo chí chính thống, bách khoa, tạp chí chuyên ngành uy tín.
              </p>
              <div className="domain-chip-list">
                {allowlist.B.map((domain) => (
                  <code key={domain}>{domain}</code>
                ))}
              </div>
            </div>

            <div className="panel section-block">
              <div className="section-head">
                <h3>Tier C — Tham khảo &amp; Kiểm thử</h3>
                <span className="badge num">{allowlist.C.length}</span>
              </div>
              <p className="muted" style={{ fontSize: 'var(--text-xs)' }}>
                Blog, diễn đàn, trang tổng hợp (không đủ làm bằng chứng độc lập cho số liệu).
              </p>
              <div className="domain-chip-list">
                {allowlist.C.map((domain) => (
                  <code key={domain}>{domain}</code>
                ))}
              </div>
            </div>
          </div>
        </section>
      )}
    </div>
  )
}
