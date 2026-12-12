import { UcBadge } from '../components/UcBadge'
import { AlertIcon, ArrowRightIcon, ShieldIcon } from '../Icons'
import { getConfigHealthNotice, getNavItem } from '../lib/navigation'
import type { PageId } from '../lib/navigation'
import { useWorkspace } from '../state/workspaceContext'

const UC_COVERAGE_ROWS: Array<{
  uc: string
  k: string
  businessName: string
  location: string
  page: PageId
  subTab?: string
}> = [
  {
    uc: 'UC-01',
    k: 'K1',
    businessName: 'Phân tích thương hiệu & Sinh bộ câu hỏi khách hàng',
    location: 'Thương hiệu → Phân tích Brief & Câu hỏi',
    page: 'brand',
    subTab: 'brief',
  },
  {
    uc: 'UC-02',
    k: 'K2, K3, K8',
    businessName: 'Nghiên cứu nguồn tin cậy & Kho tri thức RAG trích dẫn',
    location: 'Nghiên cứu → Nghiên cứu chủ đề',
    page: 'research',
    subTab: 'run',
  },
  {
    uc: 'UC-03',
    k: 'K1, K2',
    businessName: 'Lập dàn ý GEO & Soạn bài theo giọng thương hiệu',
    location: 'Soạn bài → Soạn bài mới',
    page: 'studio',
    subTab: 'write',
  },
  {
    uc: 'UC-04',
    k: 'K3, K6, K7',
    businessName: 'Kiểm chứng sự thật độc lập (Multi-Agent Peer Review)',
    location: 'Soạn bài → Kiểm chứng bản thảo / nút 1-click trên bài vừa viết',
    page: 'studio',
    subTab: 'check',
  },
  {
    uc: 'UC-09',
    k: 'K4, K5',
    businessName: 'Kế hoạch 4 tuần, Cổng duyệt & Bộ nhớ thương hiệu dài hạn',
    location: 'Kế hoạch & Duyệt bài + Thương hiệu → Bộ nhớ thương hiệu',
    page: 'editorial',
    subTab: 'calendar',
  },
]

export function SettingsPage() {
  const { config, configError, showUcBadges, setShowUcBadges, navigate } = useWorkspace()
  const nav = getNavItem('settings')
  const gov = config?.governance
  const allowlist = config?.allowlist ?? { A: [], B: [], C: [] }
  const healthNotice = getConfigHealthNotice(configError, allowlist)

  return (
    <div className="section-block">
      <div className="page-head">
        <div className="page-head__copy">
          <div className="page-head__title-row">
            <h1>{nav.title}</h1>
            <UcBadge code="Governance" k="K8" />
          </div>
          <p className="lead">{nav.lead}</p>
        </div>
      </div>

      <section className="panel section-block" aria-label="Chính sách bảo vệ nội dung và dữ liệu">
        <div className="section-head">
          <div className="tag-group">
            <ShieldIcon />
            <h2>Quy chuẩn vận hành &amp; Lớp bảo vệ (Guardrails)</h2>
          </div>
          {configError ? (
            <span className="badge badge--warning">Mất kết nối cấu hình</span>
          ) : (
            <span className="badge badge--success">Đang bật toàn hệ thống</span>
          )}
        </div>

        {healthNotice && (
          <div className="alert alert--warning" role="alert">
            <div className="alert__head">
              <AlertIcon />
              <h3>
                {healthNotice.kind === 'error'
                  ? 'Không tải được cấu hình từ máy chủ'
                  : 'Chưa có tên miền trong danh sách nguồn tin cậy'}
              </h3>
            </div>
            <p>{healthNotice.message}</p>
          </div>
        )}

        <dl className="meta-grid">
          <div className="meta-row">
            <dt>Trùng lặp 8-gram tối đa</dt>
            <dd className="num">
              ≤ {((gov?.max_ngram_similarity ?? 0.05) * 100).toFixed(0)}% so với tài liệu nguồn
            </dd>
          </div>
          <div className="meta-row">
            <dt>Bộ nhớ thương hiệu</dt>
            <dd>
              Thời hạn mặc định <strong>{gov?.memory_ttl_days ?? 90} ngày (TTL)</strong> · Tự động chặn dữ liệu cá nhân (PII: SĐT, email, CCCD, thẻ ngân hàng)
            </dd>
          </div>
          <div className="meta-row">
            <dt>Cổng phê duyệt xuất bản</dt>
            <dd>
              Bắt buộc biên tập viên xác nhận; <strong>tự động khoá duyệt</strong> khi bài còn khẳng định số liệu chưa đạt mức Supported
            </dd>
          </div>
          <div className="meta-row">
            <dt>Phân quyền kiểm chứng</dt>
            <dd>
              Tác nhân Fact-checker chỉ có quyền đọc (<code>{(gov?.fact_checker_tools ?? ['kb_search', 'web_search', 'fetch_url']).join(', ')}</code>), chạy trong ngữ cảnh cô lập
            </dd>
          </div>
          <div className="meta-row">
            <dt>Danh sách nguồn tin cậy</dt>
            <dd>
              Tier A: <strong className="num">{allowlist.A.length}</strong> · Tier B:{' '}
              <strong className="num">{allowlist.B.length}</strong> · Tier C:{' '}
              <strong className="num">{allowlist.C.length}</strong> tên miền{' '}
              <button
                type="button"
                className="link"
                onClick={() => navigate('research', { subTab: 'sources' })}
              >
                <span>Xem chi tiết →</span>
              </button>
            </dd>
          </div>
        </dl>
      </section>

      <section className="panel section-block" aria-label="Chế độ trình diễn và đối chiếu tiêu chí">
        <div className="section-head">
          <div>
            <h2>Chế độ đối chiếu tiêu chí học phần (SE373 Demo)</h2>
            <p className="muted" style={{ fontSize: 'var(--text-sm)' }}>
              Mặc định ứng dụng ẩn toàn bộ mã kỹ thuật UC để phục vụ người dùng doanh nghiệp. Bật tùy chọn này khi demo hoặc vấn đáp để hiển thị nhanh nhãn ánh xạ UC và mảng kiến thức K1–K8.
            </p>
          </div>
          <label className="uc-toggle" style={{ minWidth: '200px' }}>
            <span>Hiện nhãn ánh xạ UC</span>
            <input
              type="checkbox"
              checked={showUcBadges}
              onChange={(e) => setShowUcBadges(e.target.checked)}
            />
          </label>
        </div>

        <div className="scroll">
          <table className="responsive-table">
            <thead>
              <tr>
                <th>Tiêu chí UC</th>
                <th>Mảng K</th>
                <th>Nghiệp vụ đảm bảo</th>
                <th>Vị trí trên Skyveil Studio</th>
                <th>Đi tới</th>
              </tr>
            </thead>
            <tbody>
              {UC_COVERAGE_ROWS.map((row) => (
                <tr key={row.uc}>
                  <td data-label="UC">
                    <code>{row.uc}</code>
                  </td>
                  <td data-label="Mảng K">
                    <span className="badge">{row.k}</span>
                  </td>
                  <td data-label="Nghiệp vụ">
                    <strong>{row.businessName}</strong>
                  </td>
                  <td data-label="Vị trí">{row.location}</td>
                  <td data-label="Đi tới">
                    <button
                      type="button"
                      className="link"
                      onClick={() => navigate(row.page, { subTab: row.subTab })}
                    >
                      <span>Mở</span>
                      <ArrowRightIcon width={14} height={14} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
