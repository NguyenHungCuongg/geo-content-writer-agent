import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  createBrandMemory,
  deleteBrandMemory,
  fetchBrandMemories,
  updateBrandMemory,
} from './api'
import type { BrandMemoryItem, MemoryCategory } from './api'
import { UcBadge } from './components/UcBadge'
import {
  AlertIcon,
  BookmarkIcon,
  CheckIcon,
  EditIcon,
  PlusIcon,
  RefreshIcon,
  ShieldIcon,
  TrashIcon,
} from './Icons'

const CATEGORY_LABELS: Record<MemoryCategory, string> = {
  forbidden_term: 'Từ cấm (forbidden_term)',
  style_rule: 'Quy tắc giọng văn (style_rule)',
  terminology: 'Thuật ngữ (terminology)',
  product_fact: 'Thông tin sản phẩm (product_fact)',
  editorial_note: 'Ghi chú biên tập (editorial_note)',
}

const CATEGORIES: MemoryCategory[] = [
  'forbidden_term',
  'style_rule',
  'terminology',
  'product_fact',
  'editorial_note',
]

function formatDate(iso: string | null): string {
  if (!iso) return 'Không hết hạn'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString('vi-VN')
}

function remainingTtlDays(expiresAt: string | null): number {
  if (!expiresAt) return 90
  const expMs = new Date(expiresAt).getTime()
  if (Number.isNaN(expMs)) return 90
  const diffDays = Math.ceil((expMs - Date.now()) / 86_400_000)
  return Math.min(365, Math.max(1, diffDays))
}

export function BrandMemoryPanel({ refreshKey = 0 }: { refreshKey?: number }) {
  const [items, setItems] = useState<BrandMemoryItem[]>([])
  const [loaded, setLoaded] = useState(false)
  const [reloadTick, setReloadTick] = useState(0)
  const [filterCat, setFilterCat] = useState<MemoryCategory | 'all'>('all')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // Trạng thái form thêm / sửa
  const [formOpen, setFormOpen] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [category, setCategory] = useState<MemoryCategory>('forbidden_term')
  const [keyText, setKeyText] = useState('')
  const [valueText, setValueText] = useState('')
  const [ttlInput, setTtlInput] = useState('90')
  const [saving, setSaving] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const list = await fetchBrandMemories(filterCat === 'all' ? undefined : filterCat)
        if (!cancelled) {
          setItems(list)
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
  }, [filterCat, refreshKey, reloadTick])

  function openCreate() {
    setEditingId(null)
    setCategory('forbidden_term')
    setKeyText('')
    setValueText('')
    setTtlInput('90')
    setError(null)
    setNotice(null)
    setFormOpen(true)
  }

  function openEdit(item: BrandMemoryItem) {
    setEditingId(item.id)
    setCategory(item.category)
    setKeyText(item.key)
    setValueText(item.value)
    setTtlInput(String(remainingTtlDays(item.expires_at)))
    setError(null)
    setNotice(null)
    setFormOpen(true)
  }

  function cancelForm() {
    setFormOpen(false)
    setEditingId(null)
    setError(null)
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setNotice(null)
    setSaving(true)
    const parsedTtl = Number.parseInt(ttlInput.trim(), 10)
    const resolvedTtl =
      Number.isFinite(parsedTtl) && parsedTtl >= 1 && parsedTtl <= 365 ? parsedTtl : 90
    try {
      const payload = {
        category,
        key: keyText.trim(),
        value: valueText.trim(),
        ttl_days: resolvedTtl,
      }
      if (editingId) {
        await updateBrandMemory(editingId, payload)
        setNotice(`Đã cập nhật mục bộ nhớ "${payload.key}".`)
      } else {
        await createBrandMemory(payload)
        setNotice(`Đã lưu mục bộ nhớ "${payload.key}" (TTL ${resolvedTtl} ngày).`)
      }
      setFormOpen(false)
      setEditingId(null)
      setKeyText('')
      setValueText('')
      setReloadTick((n) => n + 1)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  async function handleDelete(item: BrandMemoryItem) {
    setError(null)
    setNotice(null)
    setDeletingId(item.id)
    try {
      await deleteBrandMemory(item.id)
      setItems((prev) => prev.filter((x) => x.id !== item.id))
      setNotice(`Đã xoá mục "${item.key}". Quy tắc này sẽ không còn hiệu lực ở lần chạy tiếp theo.`)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <section className="section-block brand-memory-panel" aria-label="Bộ nhớ thương hiệu dài hạn">
      <div className="section-head">
        <div className="trace-inspector__title">
          <BookmarkIcon />
          <h2>Quy tắc &amp; Bộ nhớ thương hiệu</h2>
          <UcBadge code="UC-09" k="K4" />
          <span className="badge num">{items.length} mục đang hiệu lực</span>
        </div>
        <div className="row-actions">
          <select
            aria-label="Lọc bộ nhớ theo danh mục"
            value={filterCat}
            onChange={(e) => setFilterCat(e.target.value as MemoryCategory | 'all')}
          >
            <option value="all">Tất cả danh mục</option>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {CATEGORY_LABELS[c]}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn--quiet btn--compact"
            onClick={() => setReloadTick((n) => n + 1)}
          >
            <RefreshIcon />
            <span>Làm mới</span>
          </button>
          <button type="button" className="btn btn--primary btn--compact" onClick={openCreate}>
            <PlusIcon />
            <span>Thêm quy tắc</span>
          </button>
        </div>
      </div>

      <div className="alert alert--info" role="note">
        <div className="alert__head">
          <ShieldIcon />
          <h3>Chính sách lưu giữ &amp; bảo mật dữ liệu</h3>
        </div>
        <p className="muted">
          Mỗi quy tắc trong bộ nhớ được tự động áp dụng cho mọi bản thảo mới ở các phiên sau với thời hạn mặc định{' '}
          <strong>90 ngày</strong> (TTL). Hệ thống <strong>tự động chặn dữ liệu cá nhân (PII)</strong> như số điện
          thoại, email, CCCD/CMND, số thẻ/tài khoản ngân hàng (<code>check_no_pii</code> — HTTP 422).
          Mục đã xoá sẽ mất hiệu lực ngay ở phiên kế tiếp.
        </p>
      </div>

      {error && (
        <div className="alert alert--error" role="alert">
          <div className="alert__head">
            <AlertIcon />
            <h3>Thao tác bị từ chối</h3>
          </div>
          <p>{error}</p>
        </div>
      )}

      {notice && (
        <div className="alert alert--success" role="status">
          <div className="alert__head">
            <CheckIcon />
            <p>{notice}</p>
          </div>
        </div>
      )}

      {formOpen && (
        <form className="panel panel--ticks ticks uc-form" onSubmit={handleSubmit}>
          <div className="panel__head">
            <h3>{editingId ? `Chỉnh sửa mục bộ nhớ (${editingId})` : 'Thêm mục bộ nhớ thương hiệu mới'}</h3>
          </div>
          <div className="memory-form-grid">
            <div className="field-group">
              <label className="field-label" htmlFor="mem-category">Danh mục</label>
              <select
                id="mem-category"
                value={category}
                onChange={(e) => setCategory(e.target.value as MemoryCategory)}
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {CATEGORY_LABELS[c]}
                  </option>
                ))}
              </select>
            </div>
            <div className="field-group">
              <label className="field-label" htmlFor="mem-key">Từ khoá / Tên ngắn</label>
              <input
                id="mem-key"
                required
                maxLength={200}
                value={keyText}
                onChange={(e) => setKeyText(e.target.value)}
                placeholder="Ví dụ: giá rẻ"
              />
            </div>
            <div className="field-group">
              <label className="field-label" htmlFor="mem-ttl">Thời hạn TTL (ngày)</label>
              <input
                id="mem-ttl"
                type="number"
                min={1}
                max={365}
                value={ttlInput}
                onChange={(e) => setTtlInput(e.target.value)}
              />
            </div>
          </div>
          <div className="field-group">
            <label className="field-label" htmlFor="mem-value">Nội dung quy tắc (không nhập SĐT, email, CCCD)</label>
            <textarea
              id="mem-value"
              required
              rows={3}
              maxLength={2000}
              value={valueText}
              onChange={(e) => setValueText(e.target.value)}
              placeholder="Ví dụ: Không dùng từ 'giá rẻ', thay bằng 'chi phí hợp lý'"
            />
          </div>
          <div className="form-actions">
            <button type="submit" className="btn btn--primary" disabled={saving} aria-busy={saving}>
              <CheckIcon />
              <span>{saving ? 'Đang lưu…' : editingId ? 'Lưu thay đổi' : 'Lưu vào bộ nhớ'}</span>
            </button>
            <button type="button" className="btn btn--quiet" onClick={cancelForm} disabled={saving}>
              Huỷ
            </button>
          </div>
        </form>
      )}

      {!loaded ? (
        <div className="skeleton-list" aria-busy="true" aria-label="Đang tải bộ nhớ thương hiệu">
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      ) : items.length === 0 ? (
        <div className="empty-state">
          <p className="empty-state__title">Chưa có mục bộ nhớ thương hiệu nào đang hiệu lực.</p>
          <p className="muted">
            Bấm <strong>Thêm quy tắc</strong> ở trên hoặc gửi phản hồi biên tập qua Hàng chờ duyệt bài để hệ
            thống tự trích xuất quy tắc dài hạn.
          </p>
        </div>
      ) : (
        <div className="scroll">
          <table className="responsive-table">
            <thead>
              <tr>
                <th>Danh mục</th>
                <th>Từ khoá</th>
                <th>Nội dung quy tắc</th>
                <th>Nguồn Run</th>
                <th>Hết hạn (TTL)</th>
                <th>Hành động</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td data-label="Danh mục">
                    <span className="badge">{item.category}</span>
                  </td>
                  <td data-label="Từ khoá">
                    <strong>{item.key}</strong>
                  </td>
                  <td data-label="Nội dung quy tắc">{item.value}</td>
                  <td data-label="Nguồn Run">
                    {item.source_run_id ? (
                      <code className="num">{item.source_run_id.slice(0, 12)}</code>
                    ) : (
                      <span className="muted">Thủ công</span>
                    )}
                  </td>
                  <td data-label="Hết hạn" className="num">
                    {formatDate(item.expires_at)}
                  </td>
                  <td data-label="Hành động">
                    <div className="row-actions">
                      <button
                        type="button"
                        className="link"
                        onClick={() => openEdit(item)}
                        disabled={deletingId === item.id}
                      >
                        <EditIcon />
                        <span>Sửa</span>
                      </button>
                      <button
                        type="button"
                        className="link link--danger"
                        onClick={() => void handleDelete(item)}
                        disabled={deletingId === item.id}
                      >
                        <TrashIcon />
                        <span>{deletingId === item.id ? 'Đang xoá…' : 'Xoá'}</span>
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
