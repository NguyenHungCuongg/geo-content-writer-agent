import type { ClaimReport, ClaimVerdict, TraceEvent } from './api'
import { AlertIcon, CheckIcon, HashIcon, LockIcon, ShieldIcon, TraceIcon } from './Icons'

const VERDICT_META: Record<ClaimVerdict['verdict'], { cls: string; label: string }> = {
  supported: { cls: 'status-pill--approved', label: 'Supported (Hợp lệ)' },
  contradicted: { cls: 'status-pill--failed', label: 'Contradicted (Mâu thuẫn)' },
  unverifiable: { cls: 'status-pill--drafting', label: 'Unverifiable (Chưa chứng minh)' },
}

const FACT_CHECKER_ALLOWED_TOOLS = ['kb_search', 'web_search', 'fetch_url'] as const

type HandoffStep = {
  round: number
  fromAgent: string
  toAgent: string
  payloadType: string
  claimsTotal: number
  blockingCount: number
  feedbackCount: number
  ts?: string
}

function formatAgentLabel(agent: string): string {
  if (agent === 'writer') return 'Writer (UC-03)'
  if (agent === 'fact_checker') return 'Fact-checker (UC-04)'
  return agent
}

function extractHandoffs(events: TraceEvent[], report: ClaimReport, blockingCount: number): HandoffStep[] {
  const realHandoffs: HandoffStep[] = events
    .filter((e) => e.event === 'decision' && e.action === 'agent_handoff')
    .map((e) => ({
      round: Number(e.round ?? report.round ?? 1),
      fromAgent: String(e.from_agent ?? 'writer'),
      toAgent: String(e.to_agent ?? 'fact_checker'),
      payloadType: String(e.payload_type ?? 'ClaimReport'),
      claimsTotal: Number(e.claims_total ?? 0),
      blockingCount: Number(e.blocking_count ?? 0),
      feedbackCount: Number(e.feedback_count ?? 0),
      ts: e.ts,
    }))

  if (realHandoffs.length > 0) return realHandoffs

  // Khi chạy UC-04 độc lập (không qua fact_check_loop): hiển thị sơ đồ giao tiếp chuẩn K6 của vòng hiện tại.
  const round = Math.max(1, report.round || 1)
  return [
    {
      round,
      fromAgent: 'writer',
      toAgent: 'fact_checker',
      payloadType: 'Article',
      claimsTotal: 0,
      blockingCount: 0,
      feedbackCount: 0,
    },
    {
      round,
      fromAgent: 'fact_checker',
      toAgent: 'writer',
      payloadType: blockingCount > 0 ? 'ClaimReport+feedback' : 'ClaimReport',
      claimsTotal: report.claims.length,
      blockingCount,
      feedbackCount: blockingCount,
    },
  ]
}

export function FactCheckPanel({
  report,
  events = [],
  baseHeadingLevel = 2,
}: {
  report: ClaimReport
  events?: TraceEvent[]
  baseHeadingLevel?: 2 | 3
}) {
  const blocking = report.claims.filter((c) => c.has_number && c.verdict !== 'supported')
  const handoffs = extractHandoffs(events, report, blocking.length)
  const deniedEvents = events.filter((e) => e.event === 'decision' && e.action === 'permission_denied')
  const SectionHeading = baseHeadingLevel === 3 ? 'h3' : 'h2'
  const AlertHeading = baseHeadingLevel === 3 ? 'h4' : 'h3'

  return (
    <section className="section-block uc04-panel">
      <div className="tag-group" style={{ justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
        <SectionHeading style={{ margin: 0 }}>
          Báo cáo Fact-check (Vòng <span className="num">{report.round}</span>)
        </SectionHeading>
        <div className="tag-group">
          <span
            className="badge badge--info"
            title="Fact-checker chạy trong context độc lập, không có quyền sửa bài viết (can_mutate_article=false)"
          >
            <LockIcon />
            <span>Read-only Verifier</span>
          </span>
          <span
            className="badge"
            title="Tập công cụ tối thiểu (least privilege) được phép gọi"
          >
            <ShieldIcon />
            <span>Tools: {FACT_CHECKER_ALLOWED_TOOLS.join(', ')}</span>
          </span>
        </div>
      </div>

      {deniedEvents.length > 0 && (
        <div className="alert alert--error" role="alert">
          <div className="alert__head">
            <AlertIcon />
            <AlertHeading>
              Đã chặn <span className="num">{deniedEvents.length}</span> yêu cầu gọi công cụ vượt quyền
            </AlertHeading>
          </div>
          <p>
            {deniedEvents.map((d) => `${String(d.agent ?? 'fact_checker')} -> ${String(d.tool ?? '')}`).join('; ')}
          </p>
        </div>
      )}

      <div className="card" style={{ marginBottom: '1rem', padding: '0.85rem 1rem' }}>
        <div className="tag-group" style={{ marginBottom: '0.5rem', alignItems: 'center' }}>
          <TraceIcon />
          <strong>Phối hợp Multi-Agent: Writer ↔ Fact-checker</strong>
          <span className="muted num">({handoffs.length} lượt bàn giao · tối đa 2 vòng sửa)</span>
        </div>
        <ol className="timeline" aria-label="Timeline phối hợp Writer và Fact-checker">
          {handoffs.map((h, idx) => {
            const isToChecker = h.toAgent === 'fact_checker'
            const toneClass = isToChecker
              ? 'timeline__item--info'
              : h.blockingCount > 0
                ? 'timeline__item--warning'
                : 'timeline__item--success'
            return (
              <li key={idx} className={`timeline__item ${toneClass}`}>
                <span className="timeline__time num">Vòng {h.round}</span>
                <span className="timeline__icon">
                  {isToChecker ? <TraceIcon /> : h.blockingCount > 0 ? <AlertIcon /> : <CheckIcon />}
                </span>
                <span className="timeline__text">
                  <strong>{formatAgentLabel(h.fromAgent)}</strong> →{' '}
                  <strong>{formatAgentLabel(h.toAgent)}</strong>{' '}
                  <span className="badge">{h.payloadType}</span>{' '}
                  {isToChecker ? (
                    <span className="muted">Chuyển bài viết vào context kiểm định độc lập</span>
                  ) : (
                    <span className="muted num">
                      {h.claimsTotal} claim · {h.blockingCount} claim chặn · {h.feedbackCount} phản hồi sửa
                    </span>
                  )}
                </span>
              </li>
            )
          })}
        </ol>
      </div>

      {blocking.length > 0 ? (
        <div className="alert alert--warning" role="status">
          <div className="alert__head">
            <AlertIcon />
            <AlertHeading>
              Có <span className="num">{blocking.length}</span> claim số liệu chưa đạt Supported (Đang khoá xuất bản)
            </AlertHeading>
          </div>
          <p>
            Các claim có số liệu bắt buộc phải được chứng minh bằng ít nhất 1 nguồn Tier A hoặc 2 nguồn Tier B độc lập.
          </p>
        </div>
      ) : (
        <div className="alert alert--success" role="status">
          <div className="alert__head">
            <CheckIcon />
            <AlertHeading>
              Toàn bộ claim số liệu đã được chứng minh (Đủ điều kiện duyệt)
            </AlertHeading>
          </div>
        </div>
      )}

      <div className="scroll">
        <table className="responsive-table">
          <thead>
            <tr>
              <th>Khẳng định (Claim)</th>
              <th>Vị trí</th>
              <th>Có số</th>
              <th>Phán quyết</th>
              <th>Bằng chứng & Nguồn</th>
            </tr>
          </thead>
          <tbody>
            {report.claims.map((c, i) => {
              const meta = VERDICT_META[c.verdict]
              return (
                <tr key={i}>
                  <td data-label="Khẳng định"><strong>{c.claim}</strong></td>
                  <td data-label="Vị trí" className="muted num">
                    {c.location.heading ? `${c.location.heading} (đoạn ${c.location.paragraph})` : `Mở đầu (đoạn ${c.location.paragraph})`}
                  </td>
                  <td data-label="Có số">
                    {c.has_number ? (
                      <span className="badge" title="Chứa số liệu cần nguồn">
                        <HashIcon />
                        <span className="visually-hidden">Có số liệu</span>
                      </span>
                    ) : (
                      <span className="muted">Không</span>
                    )}
                  </td>
                  <td data-label="Phán quyết">
                    <span className={`status-pill ${meta.cls}`}>
                      {meta.label}
                    </span>
                  </td>
                  <td data-label="Bằng chứng & Nguồn">
                    {c.evidence && c.evidence.length > 0 ? (
                      <ul className="inline-list">
                        {c.evidence.map((ev, ei) => (
                          <li key={ei}>
                            <div className="tag-group">
                              <span className="badge">Tier {ev.trust_tier}</span>
                              <span className={ev.stance === 'supports' ? 'stance--supports' : 'stance--contradicts'}>
                                [{ev.stance}]
                              </span>
                              <a href={ev.url} target="_blank" rel="noreferrer" className="url-break">
                                {ev.url}
                              </a>
                            </div>
                            {ev.quote && (
                              <div className="evidence-quote">
                                "{ev.quote}"
                              </div>
                            )}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <span className="muted">Không tìm thấy nguồn</span>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}
