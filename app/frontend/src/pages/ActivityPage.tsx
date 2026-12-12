import { useMemo, useState } from 'react'
import { resumeRun } from '../api'
import { UcBadge } from '../components/UcBadge'
import { AlertIcon, LockIcon, PlayIcon, RefreshIcon, TraceIcon } from '../Icons'
import { getNavItem, UC_BUSINESS_META } from '../lib/navigation'
import { useWorkspace } from '../state/workspaceContext'
import { TraceInspector } from '../TraceInspector'

const STATUS_VI: Record<string, string> = {
  done: 'Hoàn tất',
  approved: 'Đã duyệt',
  awaiting_approval: 'Chờ duyệt',
  running: 'Đang chạy',
  failed: 'Cần xem lại',
}

export function ActivityPage() {
  const {
    runs,
    loadingRuns,
    runsError,
    refreshRuns,
    openHistoricalRun,
    attachWorkflowStream,
    navigate,
  } = useWorkspace()

  const [typeFilter, setTypeFilter] = useState<string>('all')
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [inspectedTraceId, setInspectedTraceId] = useState<string | null>(null)
  const [resumeError, setResumeError] = useState<string | null>(null)

  const nav = getNavItem('activity')

  const filteredRuns = useMemo(() => {
    return runs.filter((item) => {
      if (typeFilter !== 'all' && item.uc !== typeFilter) return false
      if (statusFilter !== 'all' && item.status !== statusFilter) return false
      return true
    })
  }, [runs, typeFilter, statusFilter])

  async function handleResume(runId: string) {
    setResumeError(null)
    try {
      await resumeRun(runId)
      navigate('editorial', { subTab: 'calendar', runId })
      attachWorkflowStream('editorial', runId, { reset: true })
    } catch (err) {
      setResumeError((err as Error).message)
    }
  }

  return (
    <div className="section-block">
      <div className="page-head">
        <div className="page-head__copy">
          <div className="page-head__title-row">
            <h1>{nav.title}</h1>
            <UcBadge code="Trace · HR-05" k="K8" />
          </div>
          <p className="lead">{nav.lead}</p>
        </div>

        <div className="filter-bar">
          <select
            aria-label="Lọc theo nghiệp vụ"
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
          >
            <option value="all">Tất cả nghiệp vụ</option>
            {Object.entries(UC_BUSINESS_META).map(([uc, meta]) => (
              <option key={uc} value={uc}>
                {meta.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Lọc theo trạng thái"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="all">Tất cả trạng thái</option>
            <option value="awaiting_approval">Chờ duyệt</option>
            <option value="running">Đang chạy</option>
            <option value="done">Hoàn tất</option>
            <option value="failed">Cần xem lại</option>
          </select>

          <button
            type="button"
            className="btn btn--quiet"
            onClick={() => void refreshRuns()}
            disabled={loadingRuns}
            aria-busy={loadingRuns}
          >
            <RefreshIcon />
            <span>{loadingRuns ? 'Đang tải…' : 'Làm mới'}</span>
          </button>
        </div>
      </div>

      {runsError && (
        <div className="alert alert--error" role="alert">
          <div className="alert__head">
            <AlertIcon />
            <h2>Không tải được nhật ký hoạt động</h2>
          </div>
          <p>{runsError}</p>
        </div>
      )}

      {resumeError && (
        <div className="alert alert--error" role="alert">
          <div className="alert__head">
            <AlertIcon />
            <h2>Không thể chạy tiếp phiên</h2>
          </div>
          <p>{resumeError}</p>
        </div>
      )}

      {loadingRuns && runs.length === 0 ? (
        <div className="skeleton-list" aria-busy="true" aria-label="Đang tải nhật ký hoạt động">
          <div className="skeleton-row" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      ) : filteredRuns.length === 0 ? (
        <div className="empty-state">
          <p className="empty-state__title">Không có phiên hoạt động nào khớp bộ lọc.</p>
          <p className="muted">
            Thử bỏ bộ lọc hoặc chạy một tác vụ từ thanh điều hướng bên trái để lưu vết vào hệ thống.
          </p>
        </div>
      ) : (
        <div className="scroll">
          <table className="responsive-table">
            <thead>
              <tr>
                <th>Nghiệp vụ</th>
                <th>Mã phiên</th>
                <th>Trạng thái</th>
                <th>Thời gian tạo</th>
                <th>Hành động</th>
              </tr>
            </thead>
            <tbody>
              {filteredRuns.map((item) => {
                const meta = UC_BUSINESS_META[item.uc] ?? UC_BUSINESS_META.uc01
                return (
                  <tr key={item.run_id}>
                    <td data-label="Nghiệp vụ">
                      <div className="tag-group">
                        <strong>{meta.label}</strong>
                        <UcBadge code={meta.badge} />
                      </div>
                    </td>
                    <td data-label="Mã phiên">
                      <code className="num" title={item.run_id}>
                        {item.run_id.slice(0, 12)}
                      </code>
                    </td>
                    <td data-label="Trạng thái">
                      <span
                        className={`status-pill status-pill--${
                          item.status === 'done' || item.status === 'approved'
                            ? 'approved'
                            : item.status === 'awaiting_approval'
                              ? 'review'
                              : item.status === 'failed'
                                ? 'failed'
                                : item.status === 'running'
                                  ? 'researching'
                                  : 'todo'
                        }`}
                      >
                        {STATUS_VI[item.status] ?? item.status}
                      </span>
                    </td>
                    <td data-label="Thời gian tạo" className="num">
                      {item.created_at
                        ? new Date(item.created_at).toLocaleString('vi-VN')
                        : 'Chưa ghi nhận'}
                    </td>
                    <td data-label="Hành động">
                      <div className="row-actions">
                        <button
                          type="button"
                          className="link"
                          onClick={() => openHistoricalRun(item)}
                        >
                          {item.status === 'awaiting_approval' && <LockIcon width={14} height={14} />}
                          <span>
                            {item.status === 'awaiting_approval'
                              ? 'Mở cổng duyệt'
                              : 'Mở không gian làm việc'}
                          </span>
                        </button>
                        <button
                          type="button"
                          className="link"
                          onClick={() =>
                            setInspectedTraceId(
                              inspectedTraceId === item.run_id ? null : item.run_id,
                            )
                          }
                        >
                          <TraceIcon width={14} height={14} />
                          <span>{inspectedTraceId === item.run_id ? 'Ẩn Trace' : 'Xem Trace'}</span>
                        </button>
                        {item.uc === 'uc09' && item.status !== 'done' && (
                          <button
                            type="button"
                            className="link"
                            onClick={() => void handleResume(item.run_id)}
                          >
                            <PlayIcon width={14} height={14} />
                            <span>Chạy tiếp</span>
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {inspectedTraceId && (
        <div className="results-stage">
          <TraceInspector
            runId={inspectedTraceId}
            onClose={() => setInspectedTraceId(null)}
          />
        </div>
      )}
    </div>
  )
}
