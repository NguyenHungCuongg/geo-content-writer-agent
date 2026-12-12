import { useEffect, useState } from 'react'
import { fetchBrandMemories, fetchLatestEval } from '../api'
import type { EvalLatestResponse } from '../api'
import {
  ArrowRightIcon,
  BookIcon,
  BrandIcon,
  CalendarIcon,
  LockIcon,
  PenIcon,
  RefreshIcon,
} from '../Icons'
import { getNavItem, UC_BUSINESS_META } from '../lib/navigation'
import { useWorkspace } from '../state/workspaceContext'
import { UcBadge } from '../components/UcBadge'

const STATUS_VI: Record<string, string> = {
  done: 'Hoàn tất',
  approved: 'Đã duyệt',
  awaiting_approval: 'Chờ duyệt',
  running: 'Đang chạy',
  failed: 'Cần xem lại',
}

export function OverviewPage() {
  const {
    runs,
    loadingRuns,
    refreshRuns,
    pendingApprovalCount,
    navigate,
    openHistoricalRun,
    config,
    memoryVersion,
  } = useWorkspace()

  const [memoryCount, setMemoryCount] = useState<number | null>(null)
  const [evalData, setEvalData] = useState<EvalLatestResponse | null>(null)

  useEffect(() => {
    let cancelled = false
    async function loadSummary() {
      const [memRes, evalRes] = await Promise.allSettled([
        fetchBrandMemories(),
        fetchLatestEval(),
      ])
      if (cancelled) return
      if (memRes.status === 'fulfilled') setMemoryCount(memRes.value.length)
      if (evalRes.status === 'fulfilled') setEvalData(evalRes.value)
    }
    void loadSummary()
    return () => {
      cancelled = true
    }
  }, [memoryVersion])

  const nav = getNavItem('overview')
  const recentRuns = runs.slice(0, 6)
  const passRate = evalData?.report?.summary.pass_rate
  const securitySummary = evalData?.report?.by_uc?.security?.summary

  return (
    <div className="section-block">
      <div className="page-head">
        <div className="page-head__copy">
          <div className="page-head__title-row">
            <h1>{nav.title}</h1>
            {config?.brand_kit?.tagline && (
              <span className="badge">{config.brand_kit.tagline}</span>
            )}
          </div>
          <p className="lead">{nav.lead}</p>
        </div>
        <div className="row-actions">
          <button
            type="button"
            className="btn btn--quiet"
            onClick={() => void refreshRuns()}
            disabled={loadingRuns}
          >
            <RefreshIcon />
            <span>{loadingRuns ? 'Đang cập nhật…' : 'Làm mới'}</span>
          </button>
          <button
            type="button"
            className="btn btn--primary"
            onClick={() => navigate('studio', { subTab: 'write' })}
          >
            <PenIcon />
            <span>Tạo bài viết mới</span>
          </button>
        </div>
      </div>

      {pendingApprovalCount > 0 && (
        <div className="alert alert--warning" role="status">
          <div className="banner-row">
            <div>
              <div className="alert__head">
                <LockIcon />
                <h2>
                  Có <span className="num">{pendingApprovalCount}</span> chiến dịch đang dừng tại Cổng phê duyệt
                </h2>
              </div>
              <p className="muted">
                Biên tập viên cần kiểm tra bản thảo, trích dẫn nguồn và bảng kiểm chứng số liệu trước khi phê duyệt.
              </p>
            </div>
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => navigate('editorial', { subTab: 'approvals' })}
            >
              <span>Đi tới Hàng chờ duyệt</span>
              <ArrowRightIcon />
            </button>
          </div>
        </div>
      )}

      <section className="kpi-grid" aria-label="Chỉ số tổng quan">
        <article className={`kpi-card${pendingApprovalCount > 0 ? ' kpi-card--warn' : ''}`}>
          <span className="kpi-card__label">Bài / chiến dịch chờ duyệt</span>
          <span className="kpi-card__value">{pendingApprovalCount}</span>
          <span className="kpi-card__meta">
            {pendingApprovalCount > 0 ? 'Cần biên tập viên xem xét' : 'Không có bài tồn đọng'}
          </span>
        </article>

        <article className="kpi-card">
          <span className="kpi-card__label">Phiên xử lý đã ghi nhận</span>
          <span className="kpi-card__value">{runs.length}</span>
          <span className="kpi-card__meta">Có đầy đủ nhật ký &amp; truy vết nguồn</span>
        </article>

        <article className="kpi-card">
          <span className="kpi-card__label">Quy tắc bộ nhớ thương hiệu</span>
          <span className="kpi-card__value">{memoryCount ?? '—'}</span>
          <span className="kpi-card__meta">
            Tự nạp khi soạn bài · TTL {config?.governance.memory_ttl_days ?? 90} ngày
          </span>
        </article>

        <article className="kpi-card">
          <span className="kpi-card__label">Chất lượng &amp; Lá chắn an toàn</span>
          <span className="kpi-card__value">
            {typeof passRate === 'number' ? `${(passRate * 100).toFixed(0)}%` : '—'}
          </span>
          <span className="kpi-card__meta">
            {securitySummary
              ? `An toàn: chặn ${securitySummary.passed}/${securitySummary.total_cases} kịch bản`
              : 'Chưa có báo cáo kiểm thử'}
          </span>
        </article>
      </section>

      <section className="section-block" aria-label="Bắt đầu nhanh theo nghiệp vụ">
        <div className="section-head">
          <h2>Bắt đầu công việc</h2>
        </div>
        <div className="quick-grid">
          <button
            type="button"
            className="quick-card"
            onClick={() => navigate('brand', { subTab: 'brief' })}
          >
            <span className="quick-card__icon">
              <BrandIcon />
            </span>
            <div className="section-block" style={{ gap: '4px' }}>
              <div className="tag-group">
                <span className="quick-card__title">Thương hiệu &amp; Bộ câu hỏi</span>
                <UcBadge code="UC-01" />
              </div>
              <p className="quick-card__desc">
                Trích xuất hồ sơ thương hiệu từ brief, sinh danh sách câu hỏi khách hàng hay hỏi AI và quản lý giọng văn.
              </p>
            </div>
            <span className="quick-card__cta">
              <span>Mở không gian thương hiệu</span>
              <ArrowRightIcon width={14} height={14} />
            </span>
          </button>

          <button
            type="button"
            className="quick-card"
            onClick={() => navigate('research', { subTab: 'run' })}
          >
            <span className="quick-card__icon">
              <BookIcon />
            </span>
            <div className="section-block" style={{ gap: '4px' }}>
              <div className="tag-group">
                <span className="quick-card__title">Nghiên cứu nguồn tin</span>
                <UcBadge code="UC-02" />
              </div>
              <p className="quick-card__desc">
                Thu thập dữ kiện trong danh sách nguồn tin cậy (Tier A/B/C), lọc bẫy prompt và tổng hợp trích dẫn.
              </p>
            </div>
            <span className="quick-card__cta">
              <span>Bắt đầu nghiên cứu</span>
              <ArrowRightIcon width={14} height={14} />
            </span>
          </button>

          <button
            type="button"
            className="quick-card"
            onClick={() => navigate('studio', { subTab: 'write' })}
          >
            <span className="quick-card__icon">
              <PenIcon />
            </span>
            <div className="section-block" style={{ gap: '4px' }}>
              <div className="tag-group">
                <span className="quick-card__title">Soạn bài &amp; Kiểm chứng</span>
                <UcBadge code="UC-03 · UC-04" />
              </div>
              <p className="quick-card__desc">
                Viết bài tối ưu GEO theo giọng Skyveil có nguồn kèm theo và kiểm định độc lập mọi khẳng định số liệu.
              </p>
            </div>
            <span className="quick-card__cta">
              <span>Vào Tòa soạn</span>
              <ArrowRightIcon width={14} height={14} />
            </span>
          </button>

          <button
            type="button"
            className="quick-card"
            onClick={() => navigate('editorial', { subTab: 'calendar' })}
          >
            <span className="quick-card__icon">
              <CalendarIcon />
            </span>
            <div className="section-block" style={{ gap: '4px' }}>
              <div className="tag-group">
                <span className="quick-card__title">Kế hoạch biên tập 4 tuần</span>
                <UcBadge code="UC-09" />
              </div>
              <p className="quick-card__desc">
                Lập lịch tự động 8 bài viết theo tuần, tự nghiên cứu, soạn bài, fact-check và dừng chờ người duyệt.
              </p>
            </div>
            <span className="quick-card__cta">
              <span>Mở kế hoạch &amp; duyệt bài</span>
              <ArrowRightIcon width={14} height={14} />
            </span>
          </button>
        </div>
      </section>

      <section className="section-block" aria-label="Hoạt động gần đây">
        <div className="section-head">
          <h2>Hoạt động gần đây</h2>
          <button
            type="button"
            className="link"
            onClick={() => navigate('activity')}
          >
            <span>Xem toàn bộ nhật ký</span>
            <ArrowRightIcon width={14} height={14} />
          </button>
        </div>

        {recentRuns.length === 0 ? (
          <div className="empty-state">
            <p className="empty-state__title">Chưa có hoạt động nào được ghi nhận.</p>
            <p className="muted">
              Chọn một nghiệp vụ ở trên để bắt đầu phiên làm việc đầu tiên cho thương hiệu Skyveil.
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
                  <th>Thời gian</th>
                  <th>Hành động</th>
                </tr>
              </thead>
              <tbody>
                {recentRuns.map((item) => {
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
                        <code className="num">{item.run_id.slice(0, 12)}</code>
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
                      <td data-label="Thời gian" className="num">
                        {item.created_at
                          ? new Date(item.created_at).toLocaleString('vi-VN')
                          : 'Chưa ghi nhận'}
                      </td>
                      <td data-label="Hành động">
                        <button
                          type="button"
                          className="link"
                          onClick={() => openHistoricalRun(item)}
                        >
                          <span>
                            {item.status === 'awaiting_approval' ? 'Mở cổng duyệt' : 'Mở lại'}
                          </span>
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
