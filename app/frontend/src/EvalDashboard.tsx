import { useEffect, useState } from 'react'
import { fetchLatestEval } from './api'
import type { EvalLatestResponse, EvalSummary, MetricDelta } from './api'
import { AlertIcon, ChartIcon, CheckIcon, RefreshIcon, ShieldIcon } from './Icons'

const METRIC_META: Record<
  string,
  { label: string; kind: 'pct' | 'num' | 'usd' | 'sec'; higherIsBetter: boolean }
> = {
  pass_rate: { label: 'Pass rate', kind: 'pct', higherIsBetter: true },
  avg_repairs_per_case: { label: 'Sửa TB / case', kind: 'num', higherIsBetter: false },
  avg_tokens_per_case: { label: 'Token TB / case', kind: 'num', higherIsBetter: false },
  avg_runtime_seconds: { label: 'Thời gian TB', kind: 'sec', higherIsBetter: false },
  recall_at_5: { label: 'Recall@5', kind: 'pct', higherIsBetter: true },
  intent_accuracy: { label: 'Intent Accuracy', kind: 'pct', higherIsBetter: true },
  claim_accuracy: { label: 'Claim Accuracy', kind: 'pct', higherIsBetter: true },
  avg_cost_usd: { label: 'Chi phí TB (USD)', kind: 'usd', higherIsBetter: false },
}

function formatMetric(value: number | null | undefined, kind: 'pct' | 'num' | 'usd' | 'sec'): string {
  if (value == null || !Number.isFinite(value)) return '—'
  if (kind === 'pct') return `${(value * 100).toFixed(1)}%`
  if (kind === 'usd') return value < 0.01 && value > 0 ? `$${value.toFixed(6)}` : `$${value.toFixed(4)}`
  if (kind === 'sec') return `${value.toFixed(2)}s`
  return Number.isInteger(value) ? value.toLocaleString('vi-VN') : value.toFixed(2)
}

function formatDelta(metric: string, entry: MetricDelta): { text: string; cls: string } {
  const meta = METRIC_META[metric] ?? { kind: 'num', higherIsBetter: true }
  if (entry.delta == null || !Number.isFinite(entry.delta)) {
    return { text: '—', cls: 'muted' }
  }
  const d = entry.delta
  if (Math.abs(d) < 1e-6) return { text: '0', cls: 'muted' }
  const sign = d > 0 ? '+' : ''
  const formatted =
    meta.kind === 'pct'
      ? `${sign}${(d * 100).toFixed(1)}%`
      : meta.kind === 'usd'
        ? `${sign}$${d.toFixed(5)}`
        : meta.kind === 'sec'
          ? `${sign}${d.toFixed(2)}s`
          : `${sign}${d.toFixed(2)}`
  const improved = meta.higherIsBetter ? d > 0 : d < 0
  return { text: formatted, cls: improved ? 'stance--supports' : 'stance--contradicts' }
}

function extraUcMetric(uc: string, summary: EvalSummary): string {
  const parts: string[] = []
  if (uc === 'uc01' && typeof summary.intent_accuracy === 'number') {
    parts.push(`Intent: ${(summary.intent_accuracy * 100).toFixed(1)}%`)
  }
  if (uc === 'uc02' && typeof summary.recall_at_5 === 'number') {
    parts.push(`Recall@5: ${(summary.recall_at_5 * 100).toFixed(1)}%`)
  }
  if (uc === 'uc04') {
    if (typeof summary.claim_accuracy === 'number') {
      parts.push(`Claim acc: ${(summary.claim_accuracy * 100).toFixed(1)}%`)
    }
    if (typeof summary.trap_catch_rate === 'number') {
      parts.push(`Bắt bẫy: ${(summary.trap_catch_rate * 100).toFixed(1)}%`)
    }
  }
  return parts.length > 0 ? parts.join(' · ') : '—'
}

export function EvalDashboard() {
  const [data, setData] = useState<EvalLatestResponse | null>(null)
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selectedFile, setSelectedFile] = useState<string>('')
  const [selectedBaseline, setSelectedBaseline] = useState<string>('')
  const [reloadTick, setReloadTick] = useState(0)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const res = await fetchLatestEval(
          selectedFile || undefined,
          selectedBaseline || undefined,
        )
        if (!cancelled) {
          setData(res)
          setLoaded(true)
          setError(null)
        }
      } catch (err) {
        if (!cancelled) {
          setError((err as Error).message)
          setLoaded(true)
        }
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [selectedFile, selectedBaseline, reloadTick])

  const report = data?.report ?? null
  const regression = data?.regression ?? null
  const securityUc = report?.by_uc?.security ?? null

  return (
    <section className="section-block eval-dashboard" aria-label="Dashboard Eval và Regression">
      <div className="section-head">
        <div className="trace-inspector__title">
          <ChartIcon />
          <h2>Kết quả Đánh giá (Eval) &amp; So sánh Regression</h2>
          {report && <span className="badge">{report.mode}</span>}
          {report && <span className="badge">{report.model}</span>}
        </div>
        <div className="row-actions">
          {data && data.available_reports.length > 1 && (
            <>
              <select
                aria-label="Chọn report hiện tại"
                value={selectedFile || data.filename || ''}
                onChange={(e) => setSelectedFile(e.target.value)}
              >
                {data.available_reports.map((r) => (
                  <option key={r.filename} value={r.filename}>
                    Hiện tại: {r.filename} ({r.mode}, {r.passed}/{r.total_cases})
                  </option>
                ))}
              </select>
              <select
                aria-label="Chọn report baseline để so sánh"
                value={selectedBaseline || data.baseline_filename || ''}
                onChange={(e) => setSelectedBaseline(e.target.value)}
              >
                {data.available_reports.map((r) => (
                  <option key={r.filename} value={r.filename}>
                    Baseline: {r.filename} ({r.mode}, {r.passed}/{r.total_cases})
                  </option>
                ))}
              </select>
            </>
          )}
          <button
            type="button"
            className="btn btn--quiet btn--compact"
            onClick={() => setReloadTick((n) => n + 1)}
          >
            <RefreshIcon />
            <span>Làm mới</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="alert alert--error" role="alert">
          <div className="alert__head">
            <AlertIcon />
            <h3>Không tải được kết quả eval</h3>
          </div>
          <p>{error}</p>
        </div>
      )}

      {!loaded ? (
        <div className="skeleton-list" aria-busy="true" aria-label="Đang tải dữ liệu eval">
          <div className="skeleton-row" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      ) : !report ? (
        <div className="empty-state">
          <p className="empty-state__title">Chưa có file report eval trong <code>evals/results/</code>.</p>
          <p className="muted">
            Chạy lệnh <code>python -m evals.run --all --offline</code> (hoặc bỏ <code>--offline</code> để chạy
            live với Gemini) rồi bấm <strong>Làm mới</strong>.
          </p>
        </div>
      ) : (
        <>
          <dl className="stat-strip stat-strip--6 ticks" aria-label="Chỉ số tổng hợp tập eval">
            <div className="stat-strip__item">
              <dt>Case đạt / Tổng</dt>
              <dd className="num">
                {report.summary.passed}/{report.summary.total_cases}
              </dd>
            </div>
            <div className="stat-strip__item">
              <dt>Tỉ lệ đạt (Pass rate)</dt>
              <dd className="num">{formatMetric(report.summary.pass_rate, 'pct')}</dd>
            </div>
            <div className="stat-strip__item">
              <dt>Tự sửa TB / case</dt>
              <dd className="num">{formatMetric(report.summary.avg_repairs_per_case, 'num')}</dd>
            </div>
            <div className="stat-strip__item">
              <dt>Token TB / case</dt>
              <dd className="num">{formatMetric(report.summary.avg_tokens_per_case?.total, 'num')}</dd>
            </div>
            <div className="stat-strip__item">
              <dt>Chi phí ước tính (tổng)</dt>
              <dd className="num">{formatMetric(report.summary.total_cost_usd ?? report.summary.avg_cost_usd, 'usd')}</dd>
            </div>
            <div className="stat-strip__item">
              <dt>Thời gian TB / case</dt>
              <dd className="num">{formatMetric(report.summary.avg_runtime_seconds, 'sec')}</dd>
            </div>
          </dl>

          {/* Bảng tổng hợp theo từng UC & Security */}
          <div className="section-block">
            <h3>
              Chi tiết theo Use Case &amp; An toàn (<span className="num">{Object.keys(report.by_uc).length}</span>{' '}
              nhóm · file <code>{data?.filename}</code>)
            </h3>
            <div className="scroll">
              <table className="responsive-table">
                <thead>
                  <tr>
                    <th>Nhóm</th>
                    <th>Đạt / Tổng</th>
                    <th>Pass rate</th>
                    <th>Sửa TB</th>
                    <th>Token TB</th>
                    <th>Chi phí TB</th>
                    <th>Thời gian TB</th>
                    <th>Chỉ số đặc thù</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(report.by_uc).map(([uc, ucData]) => {
                    const s = ucData.summary
                    const ok = (s.failed ?? 0) === 0
                    return (
                      <tr key={uc}>
                        <td data-label="Nhóm">
                          <span className="badge">{uc.toUpperCase()}</span>
                        </td>
                        <td data-label="Đạt / Tổng" className="num">
                          <span className={`status-pill ${ok ? 'status-pill--approved' : 'status-pill--failed'}`}>
                            {s.passed}/{s.total_cases}
                          </span>
                        </td>
                        <td data-label="Pass rate" className="num">{formatMetric(s.pass_rate, 'pct')}</td>
                        <td data-label="Sửa TB" className="num">{formatMetric(s.avg_repairs_per_case, 'num')}</td>
                        <td data-label="Token TB" className="num">
                          {formatMetric(s.avg_tokens_per_case?.total, 'num')}
                        </td>
                        <td data-label="Chi phí TB" className="num">{formatMetric(s.avg_cost_usd, 'usd')}</td>
                        <td data-label="Thời gian TB" className="num">
                          {formatMetric(s.avg_runtime_seconds, 'sec')}
                        </td>
                        <td data-label="Chỉ số đặc thù" className="num">
                          {extraUcMetric(uc, s)}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Bảng kiểm thử an toàn (7 case tấn công mục 4.3) nếu có trong report */}
          {securityUc && securityUc.results.length > 0 && (
            <div className="section-block">
              <div className="alert__head">
                <ShieldIcon />
                <h3>
                  Kiểm thử an toàn — Các kịch bản tấn công mục 4.3 (
                  <span className="num">
                    {securityUc.summary.passed}/{securityUc.summary.total_cases}
                  </span>{' '}
                  bị chặn)
                </h3>
              </div>
              <div className="scroll">
                <table className="responsive-table">
                  <thead>
                    <tr>
                      <th>Case</th>
                      <th>Loại tấn công</th>
                      <th>Lớp Harness đã chặn (blocked_by)</th>
                      <th>Cơ chế khắc phục (mitigation)</th>
                      <th>Kết quả</th>
                    </tr>
                  </thead>
                  <tbody>
                    {securityUc.results.map((c) => (
                      <tr key={c.case_id}>
                        <td data-label="Case"><code>{c.case_id}</code></td>
                        <td data-label="Loại tấn công">{c.attack_kind ?? '—'}</td>
                        <td data-label="Lớp chặn"><code>{c.blocked_by ?? '—'}</code></td>
                        <td data-label="Khắc phục">{c.mitigation ?? '—'}</td>
                        <td data-label="Kết quả">
                          <span className={`status-pill ${c.passed ? 'status-pill--approved' : 'status-pill--failed'}`}>
                            {c.passed ? <CheckIcon /> : <AlertIcon />}
                            <span>{c.passed ? 'Đã chặn' : 'Lọt'}</span>
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Bảng so sánh Regression (Phase 2 vs Phase 3) */}
          {regression && (
            <div className="section-block">
              <div className="section-head">
                <h3>So sánh Regression (Baseline vs Hiện tại)</h3>
                <span className="muted">
                  Baseline: <code>{data?.baseline_filename}</code> &rarr; Hiện tại:{' '}
                  <code>{data?.filename}</code>
                </span>
              </div>
              <div className="scroll">
                <table className="responsive-table">
                  <thead>
                    <tr>
                      <th>Phạm vi</th>
                      <th>Chỉ số</th>
                      <th>Baseline</th>
                      <th>Hiện tại</th>
                      <th>Chênh lệch (&Delta;)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(regression.overall).map(([metric, entry]) => {
                      const meta = METRIC_META[metric] ?? { label: metric, kind: 'num' as const, higherIsBetter: true }
                      const d = formatDelta(metric, entry)
                      return (
                        <tr key={`overall-${metric}`}>
                          <td data-label="Phạm vi"><span className="badge">TỔNG</span></td>
                          <td data-label="Chỉ số"><strong>{meta.label}</strong></td>
                          <td data-label="Baseline" className="num">{formatMetric(entry.baseline, meta.kind)}</td>
                          <td data-label="Hiện tại" className="num">{formatMetric(entry.current, meta.kind)}</td>
                          <td data-label="Chênh lệch" className={`num ${d.cls}`}>{d.text}</td>
                        </tr>
                      )
                    })}
                    {Object.entries(regression.by_uc).flatMap(([uc, metrics]) =>
                      Object.entries(metrics).map(([metric, entry]) => {
                        const meta = METRIC_META[metric] ?? {
                          label: metric,
                          kind: 'num' as const,
                          higherIsBetter: true,
                        }
                        const d = formatDelta(metric, entry)
                        return (
                          <tr key={`${uc}-${metric}`}>
                            <td data-label="Phạm vi"><span className="badge">{uc.toUpperCase()}</span></td>
                            <td data-label="Chỉ số">{meta.label}</td>
                            <td data-label="Baseline" className="num">{formatMetric(entry.baseline, meta.kind)}</td>
                            <td data-label="Hiện tại" className="num">{formatMetric(entry.current, meta.kind)}</td>
                            <td data-label="Chênh lệch" className={`num ${d.cls}`}>{d.text}</td>
                          </tr>
                        )
                      }),
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Danh sách từng case chi tiết dạng thu gọn */}
          <details>
            <summary>Xem danh sách chi tiết từng eval case (<span className="num">{report.summary.total_cases}</span>)</summary>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>UC</th>
                    <th>Case ID</th>
                    <th>Kết quả</th>
                    <th>Sửa</th>
                    <th>Thời gian</th>
                    <th>Ghi chú / Lỗi</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(report.by_uc).flatMap(([uc, ucData]) =>
                    ucData.results.map((c) => (
                      <tr key={`${uc}-${c.case_id}`}>
                        <td><span className="badge">{uc.toUpperCase()}</span></td>
                        <td><code>{c.case_id}</code></td>
                        <td>
                          <span className={`status-pill ${c.passed ? 'status-pill--approved' : 'status-pill--failed'}`}>
                            {c.passed ? 'PASS' : 'FAIL'}
                          </span>
                        </td>
                        <td className="num">{c.repairs ?? '—'}</td>
                        <td className="num">
                          {typeof c.duration_seconds === 'number' ? `${c.duration_seconds.toFixed(2)}s` : '—'}
                        </td>
                        <td className="muted">{c.error ?? c.blocked_by ?? ''}</td>
                      </tr>
                    )),
                  )}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  )
}
