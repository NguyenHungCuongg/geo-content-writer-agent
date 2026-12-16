import type { ReactNode } from 'react'
import {
  AlertIcon,
  BanIcon,
  BookmarkIcon,
  CalendarIcon,
  CheckIcon,
  CompressIcon,
  LockIcon,
  PlayIcon,
  RefreshIcon,
  ShieldIcon,
  TraceIcon,
  UserIcon,
} from '../Icons'
import { deriveProgressStages, describeEventMeta, getActiveRuntimeWarning } from '../lib/events'
import type { EventIconKind } from '../lib/events'
import type { WorkflowKey } from '../lib/navigation'
import { useWorkspace } from '../state/workspaceContext'

const ERROR_TITLES: Record<string, string> = {
  InputError: 'Đầu vào chưa hợp lệ',
  ConfigError: 'Hệ thống thiếu cấu hình',
  quota_exhausted: 'API đã hết hạn mức (Quota)',
  llm_error: 'Không kết nối được mô hình AI',
  max_iterations: 'Tác nhân dừng giữa chừng',
  loop_detected: 'Tác nhân dừng do phát hiện lặp',
  repair_failed: 'Không hoàn tất sau các vòng tự sửa',
}

function renderEventIcon(kind: EventIconKind): ReactNode {
  switch (kind) {
    case 'refresh':
      return <RefreshIcon />
    case 'check':
      return <CheckIcon />
    case 'alert':
      return <AlertIcon />
    case 'ban':
      return <BanIcon />
    case 'calendar':
      return <CalendarIcon />
    case 'lock':
      return <LockIcon />
    case 'user':
      return <UserIcon />
    case 'compress':
      return <CompressIcon />
    case 'trace':
      return <TraceIcon />
    case 'bookmark':
      return <BookmarkIcon />
    case 'shield':
      return <ShieldIcon />
    default:
      return <PlayIcon />
  }
}

export function RunProgressRail({
  workflow,
  title = 'Tiến độ xử lý',
  onToggleTrace,
  showingTrace = false,
}: {
  workflow: WorkflowKey
  title?: string
  onToggleTrace?: (runId: string) => void
  showingTrace?: boolean
}) {
  const { streams } = useWorkspace()
  const stream = streams[workflow]
  const { events, runId, status, notice, stallNotice } = stream
  const errorEvent = [...events].reverse().find((e) => e.event === 'error')
  const runtimeWarning = getActiveRuntimeWarning(events, status)
  const stages = deriveProgressStages(workflow, events, status)

  return (
    <div className="section-block" style={{ gap: 'var(--space-md)' }}>
      {(errorEvent || notice) && (
        <div className="alert alert--error" role="alert">
          <div className="alert__head">
            <AlertIcon />
            <h3>
              {errorEvent
                ? ERROR_TITLES[String(errorEvent.reason ?? '')] ?? 'Xảy ra lỗi khi xử lý'
                : notice}
            </h3>
          </div>
          {errorEvent && <p>{String(errorEvent.message ?? '')}</p>}
          {runId && (
            <p className="muted">
              Mã phiên để tra cứu trace: <code className="num">{runId}</code>
            </p>
          )}
        </div>
      )}

      {!errorEvent && !notice && status === 'running' && (runtimeWarning || stallNotice) && (
        <div className="alert alert--warning" role="status" aria-live="polite">
          <div className="alert__head">
            {runtimeWarning?.kind === 'retry' ? <RefreshIcon /> : <AlertIcon />}
            <h3>{runtimeWarning?.title ?? 'Phiên chạy đang phản hồi chậm'}</h3>
          </div>
          <p>{runtimeWarning?.message ?? stallNotice}</p>
        </div>
      )}

      <section className="panel" aria-label={title}>
        <div className="panel__head">
          <h3>{title}</h3>
          <div className="row-actions">
            {runId && <code className="num">{runId.slice(0, 8)}</code>}
            {runId && onToggleTrace && (
              <button
                type="button"
                className="link"
                onClick={() => onToggleTrace(runId)}
              >
                <TraceIcon />
                <span>{showingTrace ? 'Ẩn Trace' : 'Xem Trace'}</span>
              </button>
            )}
          </div>
        </div>

        <ol className="stage-list" aria-live="polite">
          {stages.map((stage) => (
            <li key={stage.id} className={`stage-item stage-item--${stage.status}`}>
              <span className="stage-item__icon" aria-hidden="true">
                {stage.status === 'done' ? (
                  <CheckIcon width={14} height={14} />
                ) : stage.status === 'warning' ? (
                  <LockIcon width={14} height={14} />
                ) : stage.status === 'error' ? (
                  <AlertIcon width={14} height={14} />
                ) : (
                  <PlayIcon width={12} height={12} />
                )}
              </span>
              <div className="stage-item__copy">
                <span className="stage-item__label">{stage.label}</span>
                <span className="stage-item__detail">{stage.detail}</span>
              </div>
            </li>
          ))}
        </ol>

        {events.length > 0 && (
          <details style={{ marginTop: 'var(--space-md)' }}>
            <summary>
              Nhật ký trực tiếp (<span className="num">{events.length}</span> sự kiện)
            </summary>
            <ol className="timeline">
              {events.map((e, i) => {
                const info = describeEventMeta(e)
                return (
                  <li key={i} className={`timeline__item timeline__item--${info.tone}`}>
                    <time className="timeline__time num">
                      {new Date(e.ts).toLocaleTimeString('vi-VN')}
                    </time>
                    <span className="timeline__icon">{renderEventIcon(info.icon)}</span>
                    <span className="timeline__text">{info.text}</span>
                  </li>
                )
              })}
              {status === 'running' && (
                <li className="timeline__item timeline__item--info">
                  <span className="timeline__time muted">Đang chạy</span>
                  <span className="timeline__icon">
                    <PlayIcon />
                  </span>
                  <span className="timeline__text muted">Tác nhân đang xử lý…</span>
                </li>
              )}
              {status === 'awaiting_approval' && (
                <li className="timeline__item timeline__item--warning">
                  <span className="timeline__time muted">Tạm dừng</span>
                  <span className="timeline__icon">
                    <LockIcon />
                  </span>
                  <span className="timeline__text">Đang tạm dừng tại cổng phê duyệt…</span>
                </li>
              )}
            </ol>
          </details>
        )}
      </section>
    </div>
  )
}
