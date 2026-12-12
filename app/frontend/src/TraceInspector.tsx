import { useEffect, useMemo, useState } from 'react'
import { fetchRunTrace } from './api'
import type { RunTraceResponse, TraceEvent } from './api'
import { UcBadge } from './components/UcBadge'
import { AlertIcon, CheckIcon, CloseIcon, RefreshIcon, TraceIcon } from './Icons'
import { UC_BUSINESS_META } from './lib/navigation'

type EventFilter =
  | 'all'
  | 'node'
  | 'llm_call'
  | 'tool_call'
  | 'skill_invocation'
  | 'decision'
  | 'error'
  | 'input'
  | 'output'

const FILTER_OPTIONS: { value: EventFilter; label: string }[] = [
  { value: 'all', label: 'Tất cả sự kiện' },
  { value: 'node', label: 'Node' },
  { value: 'llm_call', label: 'LLM Call' },
  { value: 'tool_call', label: 'Tool Call' },
  { value: 'skill_invocation', label: 'Skill' },
  { value: 'decision', label: 'Quyết định' },
  { value: 'error', label: 'Lỗi' },
  { value: 'input', label: 'Input' },
  { value: 'output', label: 'Output' },
]

function formatUsd(val: number): string {
  if (!Number.isFinite(val) || val <= 0) return '$0.0000'
  if (val < 0.01) return `$${val.toFixed(6)}`
  return `$${val.toFixed(4)}`
}

function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return '0 ms'
  if (ms < 1000) return `${ms} ms`
  return `${(ms / 1000).toFixed(2)} s`
}

function formatEventTime(ts: string): string {
  const parsed = new Date(ts)
  return Number.isNaN(parsed.getTime()) ? ts : parsed.toLocaleTimeString('vi-VN')
}

function summarizeEventRow(e: TraceEvent): string {
  const d = e as Record<string, unknown>
  switch (e.event) {
    case 'node':
      return `${String(d.name ?? '')}${d.item_id ? ` [${String(d.item_id)}]` : ''} -> ${String(d.status ?? '')}`
    case 'llm_call':
      return (
        `${String(d.model ?? 'llm')}${d.structured ? ' [JSON]' : ''}: ` +
        `${Number(d.input_tokens ?? 0).toLocaleString('vi-VN')} in / ` +
        `${Number(d.output_tokens ?? 0).toLocaleString('vi-VN')} out` +
        (Array.isArray(d.tool_calls) && d.tool_calls.length > 0
          ? ` -> tools: ${d.tool_calls.join(', ')}`
          : '')
      )
    case 'tool_call':
      return (
        `${String(d.name ?? '')}: ${d.ok === false ? `lỗi (${String(d.error ?? '')})` : 'ok'}` +
        (d.duration_ms != null ? ` · ${String(d.duration_ms)} ms` : '')
      )
    case 'skill_invocation':
      return `Skill ${String(d.name ?? '')}`
    case 'decision':
      if (d.action === 'agent_handoff') {
        return `Handoff vòng ${String(d.round ?? '?')}: ${String(d.from_agent ?? '')} -> ${String(d.to_agent ?? '')} (${String(d.payload_type ?? '')})`
      }
      if (d.action === 'permission_denied') {
        return `Chặn vượt quyền: agent ${String(d.agent ?? '')} gọi ${String(d.tool ?? '')}`
      }
      if (d.action === 'repair') {
        return `Sửa schema lần ${String(d.attempt ?? '')}: ${String(d.error ?? '').slice(0, 140)}`
      }
      if (d.action === 'compact') {
        return `Nén ngữ cảnh tại ${String(d.input_tokens_before ?? d.tokens_before ?? '?')} token`
      }
      if (d.action === 'approval') {
        return `Duyệt (${String(d.reviewer ?? '')}): ${String(d.decision ?? '')} [${String(d.item_id ?? '')}]`
      }
      if (d.action === 'await_approval') {
        return `Chờ duyệt [${String(d.item_id ?? '')}] (${String(d.blocking ?? 0)} claim chặn)`
      }
      if (d.action === 'brand_memory_loaded') {
        return `Nạp ${String(d.count ?? 0)} mục bộ nhớ thương hiệu`
      }
      if (d.action === 'brand_memory_saved') {
        return `Lưu ${String(d.count ?? 0)} mục bộ nhớ thương hiệu từ phản hồi duyệt`
      }
      return `Quyết định: ${String(d.action ?? '')}`
    case 'error':
      return `${String(d.reason ?? 'error')}: ${String(d.message ?? '')}`
    case 'input':
      return d.topic
        ? `Chủ đề: ${String(d.topic)}`
        : d.revise
          ? 'Yêu cầu sửa bài (revise_uc03)'
          : d.brief
            ? `Brief (${String(d.brief).length} ký tự)`
            : 'Đầu vào phiên chạy'
    case 'output':
      return d.calendar
        ? 'Xuất lịch nội dung UC-09'
        : d.article
          ? 'Xuất bài viết Markdown + trích dẫn'
          : d.prompt_set
            ? 'Xuất hồ sơ thương hiệu + tập prompt'
            : d.report
              ? 'Xuất báo cáo nghiên cứu / fact-check'
              : 'Kết quả phiên chạy'
    default:
      return e.event
  }
}

function eventPayloadPreview(e: TraceEvent): Record<string, unknown> {
  const rest: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(e)) {
    if (k === 'ts' || k === 'run_id' || k === 'event') continue
    rest[k] = v
  }
  return rest
}

export function TraceInspector({
  runId,
  onClose,
}: {
  runId: string
  onClose?: () => void
}) {
  const [result, setResult] = useState<{
    runId: string
    data: RunTraceResponse | null
    error: string | null
  } | null>(null)
  const [reloadTick, setReloadTick] = useState(0)
  const [filter, setFilter] = useState<EventFilter>('all')
  const [query, setQuery] = useState('')

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const fetched = await fetchRunTrace(runId)
        if (!cancelled) {
          setResult({ runId, data: fetched, error: null })
        }
      } catch (err) {
        if (!cancelled) {
          setResult({ runId, data: null, error: (err as Error).message })
        }
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [runId, reloadTick])

  const loading = result?.runId !== runId
  const data = result?.runId === runId ? result.data : null
  const error = result?.runId === runId ? result.error : null
  const events = useMemo(() => data?.events ?? [], [data])

  const countsByType = useMemo(() => {
    const counts: Record<string, number> = { all: events.length }
    for (const ev of events) {
      counts[ev.event] = (counts[ev.event] ?? 0) + 1
    }
    return counts
  }, [events])

  const filteredEvents = useMemo(() => {
    const q = query.trim().toLowerCase()
    return events.filter((ev) => {
      if (filter !== 'all' && ev.event !== filter) return false
      if (!q) return true
      return JSON.stringify(ev).toLowerCase().includes(q)
    })
  }, [events, filter, query])

  return (
    <section className="section-block trace-inspector" aria-label="Trình xem Trace">
      <div className="section-head">
        <div className="trace-inspector__title">
          <TraceIcon />
          <h2>Trình xem Trace &amp; Tra ngược trích dẫn</h2>
          <code className="num">{runId.slice(0, 12)}</code>
          {data && (
            <span className="badge">
              {UC_BUSINESS_META[data.uc]?.label ?? data.uc.toUpperCase()}
            </span>
          )}
          {data && <UcBadge code={data.uc.toUpperCase()} />}
          {data && (
            <span
              className={`status-pill status-pill--${
                data.status === 'done'
                  ? 'approved'
                  : data.status === 'failed'
                    ? 'failed'
                    : data.status === 'awaiting_approval'
                      ? 'review'
                      : 'researching'
              }`}
            >
              {data.status}
            </span>
          )}
        </div>
        <div className="row-actions">
          <button
            type="button"
            className="btn btn--quiet btn--compact"
            onClick={() => setReloadTick((n) => n + 1)}
            disabled={loading}
          >
            <RefreshIcon />
            <span>Làm mới</span>
          </button>
          {onClose && (
            <button
              type="button"
              className="btn btn--quiet btn--compact"
              onClick={onClose}
              aria-label="Đóng trình xem trace"
            >
              <CloseIcon />
              <span>Đóng</span>
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="alert alert--error" role="alert">
          <div className="alert__head">
            <AlertIcon />
            <h3>Không tải được trace</h3>
          </div>
          <p>{error}</p>
        </div>
      )}

      {loading && (
        <div className="skeleton-list" aria-busy="true" aria-label="Đang tải chi tiết trace">
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      )}

      {data && !loading && (
        <>
          <dl className="stat-strip stat-strip--6 ticks" aria-label="Thống kê phiên chạy">
            <div className="stat-strip__item">
              <dt>Sự kiện / Nodes</dt>
              <dd className="num">
                {data.summary.total_events} / {data.summary.node_count}
              </dd>
            </div>
            <div className="stat-strip__item">
              <dt>LLM / Tool / Skill</dt>
              <dd className="num">
                {data.summary.llm_calls} / {data.summary.tool_calls} / {data.summary.skill_invocations}
              </dd>
            </div>
            <div className="stat-strip__item">
              <dt>Tổng token (in / out)</dt>
              <dd className="num" title={`${data.summary.input_tokens} in, ${data.summary.output_tokens} out`}>
                {data.summary.total_tokens.toLocaleString('vi-VN')}
              </dd>
            </div>
            <div className="stat-strip__item">
              <dt>Chi phí ước tính (USD)</dt>
              <dd className="num">{formatUsd(data.summary.estimated_cost_usd)}</dd>
            </div>
            <div className="stat-strip__item">
              <dt>Sửa / Nén / Handoff</dt>
              <dd className="num">
                {data.summary.repairs} / {data.summary.compactions} / {data.summary.handoffs}
              </dd>
            </div>
            <div className="stat-strip__item">
              <dt>Thời lượng</dt>
              <dd className="num">{formatDuration(data.summary.duration_ms)}</dd>
            </div>
          </dl>

          {/* Bảng Tra ngược trích dẫn (Câu [n] -> Chunk nguồn -> Lời gọi Tool) */}
          <div className="section-block">
            <div className="section-head">
              <h3>
                Tra ngược trích dẫn: Câu <code>[n]</code> &rarr; Chunk nguồn &rarr; Lời gọi Tool (
                <span className="num">{data.citation_lineage.length}</span>)
              </h3>
            </div>
            {data.citation_lineage.length === 0 ? (
              <div className="empty-state">
                <p className="muted">
                  Phiên xử lý này chưa phát sinh trích dẫn nguồn (chỉ các phiên Nghiên cứu, Soạn bài, Kiểm chứng hoặc Chiến dịch biên tập mới sinh trích dẫn).
                </p>
              </div>
            ) : (
              <div className="scroll">
                <table className="responsive-table">
                  <thead>
                    <tr>
                      <th>Mã</th>
                      <th>Câu trong bài / Khẳng định</th>
                      <th>Chunk nguồn &amp; Trích dẫn</th>
                      <th>Lời gọi Tool truy xuất</th>
                      <th>Xác minh</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.citation_lineage.map((item, idx) => (
                      <tr key={`${item.chunk_id}-${item.n ?? idx}-${idx}`}>
                        <td data-label="Mã" className="num">
                          <span className="badge">[{item.n ?? idx + 1}]</span>
                        </td>
                        <td data-label="Câu trong bài">
                          {item.sentence ? (
                            <span>{item.sentence}</span>
                          ) : (
                            <span className="muted">(Trích dẫn không gắn trực tiếp câu)</span>
                          )}
                        </td>
                        <td data-label="Chunk nguồn">
                          <div className="lineage-cell">
                            {item.chunk_id && <code className="num">{item.chunk_id}</code>}
                            {item.url &&
                              (/^https?:\/\//i.test(item.url) ? (
                                <a href={item.url} target="_blank" rel="noreferrer" className="url-break">
                                  {item.url}
                                </a>
                              ) : (
                                <code className="url-break">{item.url}</code>
                              ))}
                            {item.quote && <div className="evidence-quote">&ldquo;{item.quote}&rdquo;</div>}
                          </div>
                        </td>
                        <td data-label="Lời gọi Tool">
                          {item.tool_name ? (
                            <div className="lineage-cell">
                              <div className="tag-group">
                                <span className="badge">{item.tool_name}</span>
                                {item.tool_duration_ms != null && (
                                  <span className="muted num">{item.tool_duration_ms} ms</span>
                                )}
                                {item.tool_ts && (
                                  <span className="muted num">{formatEventTime(item.tool_ts)}</span>
                                )}
                              </div>
                              {item.tool_args && (
                                <code className="url-break">{JSON.stringify(item.tool_args)}</code>
                              )}
                            </div>
                          ) : (
                            <span className="muted">Không khớp lời gọi tool trong trace</span>
                          )}
                        </td>
                        <td data-label="Xác minh">
                          {item.verified ? (
                            <span className="status-pill status-pill--approved">
                              <CheckIcon />
                              <span>Đã xác minh</span>
                            </span>
                          ) : (
                            <span className="status-pill status-pill--failed">
                              <AlertIcon />
                              <span>Chưa xác minh</span>
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Danh sách sự kiện kèm bộ lọc và xem chi tiết JSON */}
          <div className="section-block">
            <div className="section-head">
              <h3>
                Nhật ký sự kiện chi tiết (<span className="num">{filteredEvents.length}</span>/
                <span className="num">{events.length}</span>)
              </h3>
              <div className="filter-bar">
                <select
                  aria-label="Lọc sự kiện theo loại"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value as EventFilter)}
                >
                  {FILTER_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label} ({countsByType[opt.value] ?? 0})
                    </option>
                  ))}
                </select>
                <input
                  type="search"
                  aria-label="Tìm trong trace"
                  className="trace-search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Tìm tên tool, action, chunk_id..."
                />
              </div>
            </div>

            {filteredEvents.length === 0 ? (
              <div className="empty-state">
                <p className="muted">Không có sự kiện nào khớp bộ lọc hiện tại.</p>
              </div>
            ) : (
              <div className="trace-events-list">
                {filteredEvents.map((ev, idx) => (
                  <details key={`${ev.ts}-${ev.event}-${idx}`} className="trace-event-card">
                    <summary className="trace-event-card__summary">
                      <span className="timeline__time num">{formatEventTime(ev.ts)}</span>
                      <span
                        className={`badge${
                          ev.event === 'error'
                            ? ' badge--error'
                            : ev.event === 'tool_call'
                              ? ' badge--info'
                              : ev.event === 'decision'
                                ? ' badge--warning'
                                : ''
                        }`}
                      >
                        {ev.event}
                      </span>
                      <span className="trace-event-card__desc">{summarizeEventRow(ev)}</span>
                    </summary>
                    <pre className="json-block">
                      {JSON.stringify(eventPayloadPreview(ev), null, 2)}
                    </pre>
                  </details>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </section>
  )
}
