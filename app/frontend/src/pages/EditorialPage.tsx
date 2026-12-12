import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { resumeRun, startRunUC09, submitApproval } from '../api'
import type { ApprovalDecision } from '../api'
import { CalendarView } from '../CalendarView'
import { RunProgressRail } from '../components/RunProgressRail'
import { UcBadge } from '../components/UcBadge'
import { CalendarIcon, LockIcon, PlayIcon, RefreshIcon, SparklesIcon } from '../Icons'
import { getNavItem } from '../lib/navigation'
import { useWorkspace } from '../state/workspaceContext'
import { TraceInspector } from '../TraceInspector'

type EditorialSubTab = 'approvals' | 'calendar'

const DEFAULT_CAMPAIGN_BRIEF =
  'Skyveil là thương hiệu sơn và vật liệu chống nóng mái nhà tại TP.HCM, Đồng Nai, Tây Ninh. Dòng sản phẩm chính: Skyveil R200, D500, P100.'

export function EditorialPage() {
  const {
    subTab,
    navigate,
    config,
    runs,
    refreshRuns,
    streams,
    startWorkflowRun,
    attachWorkflowStream,
    bumpMemoryVersion,
  } = useWorkspace()

  const activeTab: EditorialSubTab = subTab === 'approvals' ? 'approvals' : 'calendar'

  const [brief, setBrief] = useState(DEFAULT_CAMPAIGN_BRIEF)
  const [topics, setTopics] = useState(['sơn chống nóng mái tôn', '', ''])
  const [showTrace, setShowTrace] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  const nav = getNavItem('editorial')
  const stream = streams.editorial

  const approvalRuns = useMemo(
    () => runs.filter((r) => r.uc === 'uc09' && r.status === 'awaiting_approval'),
    [runs],
  )
  const resumableRuns = useMemo(
    () => runs.filter((r) => r.uc === 'uc09' && r.status !== 'done' && r.status !== 'awaiting_approval'),
    [runs],
  )

  function selectTab(next: EditorialSubTab) {
    navigate('editorial', { subTab: next })
  }

  function fillSampleBrief() {
    if (config?.default_brief) setBrief(config.default_brief)
  }

  async function handleStartCampaign(e: FormEvent) {
    e.preventDefault()
    setShowTrace(false)
    setActionError(null)
    await startWorkflowRun('editorial', () =>
      startRunUC09(
        brief,
        topics.filter((t) => t.trim()),
        false,
      ),
    )
  }

  async function handleApprove(decision: ApprovalDecision) {
    if (!stream.runId) return
    setActionError(null)
    await submitApproval(stream.runId, decision)
    bumpMemoryVersion()
    void refreshRuns()
    attachWorkflowStream('editorial', stream.runId, { reset: true })
  }

  async function handleResume(targetRunId?: string) {
    const id = targetRunId ?? stream.runId
    if (!id) return
    setActionError(null)
    try {
      await resumeRun(id)
      void refreshRuns()
      attachWorkflowStream('editorial', id, { reset: true })
    } catch (err) {
      setActionError((err as Error).message)
    }
  }

  return (
    <div className="section-block">
      <div className="page-head">
        <div className="page-head__copy">
          <div className="page-head__title-row">
            <h1>{nav.title}</h1>
            <UcBadge code="UC-09" k="K4 · K5" />
          </div>
          <p className="lead">{nav.lead}</p>
        </div>

        <div className="subtabs" role="tablist" aria-label="Phân mục kế hoạch và duyệt bài">
          <button
            type="button"
            role="tab"
            className="subtab-btn"
            aria-selected={activeTab === 'approvals'}
            onClick={() => selectTab('approvals')}
          >
            <LockIcon width={14} height={14} />
            <span>Hàng chờ duyệt</span>
            {approvalRuns.length > 0 && (
              <span className="sidebar__badge">{approvalRuns.length}</span>
            )}
          </button>
          <button
            type="button"
            role="tab"
            className="subtab-btn"
            aria-selected={activeTab === 'calendar'}
            onClick={() => selectTab('calendar')}
          >
            <CalendarIcon width={14} height={14} />
            <span>Lịch biên tập 4 tuần</span>
          </button>
        </div>
      </div>

      {actionError && (
        <div className="alert alert--error" role="alert">
          <p>{actionError}</p>
        </div>
      )}

      {activeTab === 'approvals' && (
        <section className="section-block" aria-label="Danh sách chiến dịch chờ duyệt">
          <div className="section-head">
            <h2>Chiến dịch đang dừng tại Cổng phê duyệt ({approvalRuns.length})</h2>
            <button
              type="button"
              className="btn btn--quiet btn--compact"
              onClick={() => void refreshRuns()}
            >
              <RefreshIcon />
              <span>Làm mới danh sách</span>
            </button>
          </div>

          {approvalRuns.length === 0 ? (
            <div className="empty-state">
              <p className="empty-state__title">Hiện không có bài viết nào đang chờ duyệt.</p>
              <p className="muted">
                Chuyển sang tab <strong>Lịch biên tập 4 tuần</strong> để khởi chạy chiến dịch mới, hoặc mở lại một chiến dịch đang dở bên dưới.
              </p>
            </div>
          ) : (
            <div className="scroll">
              <table className="responsive-table">
                <thead>
                  <tr>
                    <th>Mã chiến dịch</th>
                    <th>Trạng thái</th>
                    <th>Thời gian tạo</th>
                    <th>Hành động</th>
                  </tr>
                </thead>
                <tbody>
                  {approvalRuns.map((item) => (
                    <tr key={item.run_id}>
                      <td data-label="Mã chiến dịch">
                        <code className="num">{item.run_id}</code>
                      </td>
                      <td data-label="Trạng thái">
                        <span className="status-pill status-pill--review">Chờ phê duyệt</span>
                      </td>
                      <td data-label="Thời gian tạo" className="num">
                        {item.created_at
                          ? new Date(item.created_at).toLocaleString('vi-VN')
                          : 'Chưa ghi nhận'}
                      </td>
                      <td data-label="Hành động">
                        <button
                          type="button"
                          className="btn btn--primary btn--compact"
                          onClick={() => attachWorkflowStream('editorial', item.run_id, { reset: true })}
                        >
                          <LockIcon width={14} height={14} />
                          <span>
                            {stream.runId === item.run_id ? 'Đang mở bên dưới' : 'Mở cổng duyệt'}
                          </span>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {resumableRuns.length > 0 && (
            <details>
              <summary>
                Chiến dịch đang dở có thể chạy tiếp từ checkpoint ({resumableRuns.length})
              </summary>
              <div className="scroll">
                <table>
                  <tbody>
                    {resumableRuns.map((item) => (
                      <tr key={item.run_id}>
                        <td>
                          <code className="num">{item.run_id}</code>
                        </td>
                        <td>
                          <span className="badge">{item.status}</span>
                        </td>
                        <td className="num">
                          {item.created_at
                            ? new Date(item.created_at).toLocaleString('vi-VN')
                            : '—'}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="link"
                            onClick={() => void handleResume(item.run_id)}
                          >
                            <PlayIcon width={14} height={14} />
                            <span>Chạy tiếp (Resume)</span>
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </section>
      )}

      {activeTab === 'calendar' && (
        <div className="workbench">
          <section className="panel">
            <form className="uc-form" onSubmit={handleStartCampaign}>
              <div className="field-group">
                <div className="field-label-row">
                  <label className="field-label" htmlFor="editorial-brief">
                    Brief chiến dịch thương hiệu
                  </label>
                  <button
                    type="button"
                    className="btn btn--quiet btn--compact"
                    onClick={fillSampleBrief}
                  >
                    <SparklesIcon width={14} height={14} />
                    <span>Nạp brief đầy đủ Skyveil</span>
                  </button>
                </div>
                <textarea
                  id="editorial-brief"
                  required
                  maxLength={20000}
                  rows={5}
                  value={brief}
                  onChange={(e) => setBrief(e.target.value)}
                  placeholder="Nhập brief thương hiệu để lập lịch 8 bài viết trong 4 tuần..."
                />
              </div>

              <fieldset className="field-section">
                <legend>Chủ đề chiến dịch (1–3 chủ đề)</legend>
                {topics.map((topic, i) => (
                  <input
                    key={i}
                    aria-label={`Chủ đề chiến dịch ${i + 1}`}
                    required={i === 0}
                    value={topic}
                    onChange={(e) =>
                      setTopics(topics.map((t, j) => (j === i ? e.target.value : t)))
                    }
                    placeholder={i === 0 ? 'Ví dụ: sơn chống nóng mái tôn' : 'Không bắt buộc'}
                  />
                ))}
              </fieldset>

              <div className="form-actions">
                <button
                  type="submit"
                  className="btn btn--primary"
                  disabled={stream.status === 'running'}
                  aria-busy={stream.status === 'running'}
                >
                  <CalendarIcon />
                  <span>
                    {stream.status === 'running'
                      ? 'Đang điều phối chiến dịch…'
                      : 'Lập kế hoạch & Khởi chạy 8 bài'}
                  </span>
                </button>
                <button
                  type="button"
                  className="btn btn--quiet"
                  onClick={() => navigate('brand', { subTab: 'memory' })}
                >
                  Quản lý Bộ nhớ thương hiệu →
                </button>
              </div>
            </form>
          </section>

          <aside className="telemetry-rail">
            <RunProgressRail
              workflow="editorial"
              title="Tiến độ điều phối chiến dịch"
              showingTrace={showTrace}
              onToggleTrace={() => setShowTrace((v) => !v)}
            />
          </aside>
        </div>
      )}

      {stream.runId && stream.events.length > 0 && (
        <div className="results-stage">
          <CalendarView
            runId={stream.runId}
            events={stream.events}
            canResume={stream.status !== 'running' && stream.status !== 'done'}
            onApprove={handleApprove}
            onResume={() => handleResume(stream.runId ?? undefined)}
          />
        </div>
      )}

      {showTrace && stream.runId && (
        <div className="results-stage">
          <TraceInspector runId={stream.runId} onClose={() => setShowTrace(false)} />
        </div>
      )}
    </div>
  )
}
