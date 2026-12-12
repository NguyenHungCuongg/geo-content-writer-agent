import { useState } from 'react'
import type { FormEvent } from 'react'
import { startRun } from '../api'
import type { BrandProfile, PromptSet } from '../api'
import { BrandMemoryPanel } from '../BrandMemoryPanel'
import { RunProgressRail } from '../components/RunProgressRail'
import { UcBadge } from '../components/UcBadge'
import { AlertIcon, PlayIcon, SparklesIcon } from '../Icons'
import { getNavItem } from '../lib/navigation'
import { ProfileView, PromptTable } from '../Results'
import { useWorkspace } from '../state/workspaceContext'
import { TraceInspector } from '../TraceInspector'

type BrandSubTab = 'brief' | 'memory' | 'kit'

export function BrandPage() {
  const {
    subTab,
    navigate,
    config,
    configError,
    streams,
    startWorkflowRun,
    sendToResearch,
    sendToStudio,
    memoryVersion,
  } = useWorkspace()

  const activeTab: BrandSubTab =
    subTab === 'memory' || subTab === 'kit' ? subTab : 'brief'

  const [brief, setBrief] = useState('')
  const [topics, setTopics] = useState(['sơn chống nóng mái tôn', '', ''])
  const [showTrace, setShowTrace] = useState(false)

  const nav = getNavItem('brand')
  const stream = streams.brand
  const output = [...stream.events].reverse().find((e) => e.event === 'output')
  const brandProfile = output?.brand_profile as BrandProfile | undefined
  const promptSet = output?.prompt_set as PromptSet | undefined

  function selectTab(next: BrandSubTab) {
    navigate('brand', { subTab: next })
  }

  function fillSampleBrief() {
    if (config?.default_brief) {
      setBrief(config.default_brief)
    } else {
      setBrief(
        'Skyveil là xưởng sản xuất sơn và vật liệu chống nóng mái nhà đặt tại TP.HCM (khu vực Bình Dương cũ), thi công tại TP.HCM, Đồng Nai, Tây Ninh. Dòng sản phẩm chính: Sơn chống nóng mái tôn Skyveil R200, Sơn chống nóng chống thấm sân thượng D500, Sơn lót chống gỉ P100, Tấm cách nhiệt F155. Giọng văn chuyên môn, dễ hiểu, có số đo thực tế, không phóng đại.',
      )
    }
    if (!topics[0].trim()) {
      setTopics(['sơn chống nóng mái tôn', '', ''])
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setShowTrace(false)
    await startWorkflowRun('brand', () =>
      startRun(
        brief,
        topics.filter((t) => t.trim()),
      ),
    )
  }

  const kit = config?.brand_kit ?? null

  return (
    <div className="section-block">
      <div className="page-head">
        <div className="page-head__copy">
          <div className="page-head__title-row">
            <h1>{nav.title}</h1>
            <UcBadge code="UC-01" k="K1" />
            <UcBadge code="UC-09 Memory" k="K4" />
          </div>
          <p className="lead">{nav.lead}</p>
        </div>

        <div className="subtabs" role="tablist" aria-label="Phân mục thương hiệu">
          <button
            type="button"
            role="tab"
            className="subtab-btn"
            aria-selected={activeTab === 'brief'}
            onClick={() => selectTab('brief')}
          >
            Phân tích Brief &amp; Câu hỏi
          </button>
          <button
            type="button"
            role="tab"
            className="subtab-btn"
            aria-selected={activeTab === 'memory'}
            onClick={() => selectTab('memory')}
          >
            Quy tắc &amp; Bộ nhớ thương hiệu
          </button>
          <button
            type="button"
            role="tab"
            className="subtab-btn"
            aria-selected={activeTab === 'kit'}
            onClick={() => selectTab('kit')}
          >
            Hồ sơ chuẩn Skyveil
          </button>
        </div>
      </div>

      {activeTab === 'brief' && (
        <>
          <div className="workbench">
            <section className="panel">
              <form className="uc-form" onSubmit={handleSubmit}>
                <div className="field-group">
                  <div className="field-label-row">
                    <label className="field-label" htmlFor="brand-brief">
                      Brief thương hiệu
                    </label>
                    <button
                      type="button"
                      className="btn btn--quiet btn--compact"
                      onClick={fillSampleBrief}
                    >
                      <SparklesIcon width={14} height={14} />
                      <span>Nạp brief mẫu Skyveil</span>
                    </button>
                  </div>
                  <textarea
                    id="brand-brief"
                    required
                    maxLength={20000}
                    rows={10}
                    value={brief}
                    onChange={(e) => setBrief(e.target.value)}
                    placeholder="Dán brief thương hiệu dạng văn bản tự do: giới thiệu, sản phẩm, khu vực phục vụ, khách hàng mục tiêu, giọng văn..."
                  />
                </div>

                <fieldset className="field-section">
                  <legend>Chủ đề trọng tâm (1–3 chủ đề)</legend>
                  {topics.map((topic, i) => (
                    <input
                      key={i}
                      aria-label={`Chủ đề ${i + 1}`}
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
                    <PlayIcon />
                    <span>
                      {stream.status === 'running'
                        ? 'Đang phân tích brief…'
                        : 'Phân tích & Sinh bộ câu hỏi'}
                    </span>
                  </button>
                </div>
              </form>
            </section>

            <aside className="telemetry-rail">
              <RunProgressRail
                workflow="brand"
                title="Tiến độ phân tích thương hiệu"
                showingTrace={showTrace}
                onToggleTrace={() => setShowTrace((v) => !v)}
              />
            </aside>
          </div>

          {brandProfile && promptSet && (
            <div className="results-stage">
              <ProfileView profile={brandProfile} />
              <PromptTable
                promptSet={promptSet}
                onSendToResearch={(qs) =>
                  sendToResearch(topics[0]?.trim() || promptSet.prompts[0]?.topic || '', qs)
                }
                onSendToStudio={() =>
                  sendToStudio(
                    promptSet,
                    stream.runId ?? '',
                    topics[0]?.trim() || promptSet.prompts[0]?.topic || '',
                  )
                }
              />
            </div>
          )}

          {showTrace && stream.runId && (
            <div className="results-stage">
              <TraceInspector runId={stream.runId} onClose={() => setShowTrace(false)} />
            </div>
          )}
        </>
      )}

      {activeTab === 'memory' && <BrandMemoryPanel refreshKey={memoryVersion} />}

      {activeTab === 'kit' && (
        <section className="section-block">
          {configError && (
            <div className="alert alert--warning" role="alert">
              <div className="alert__head">
                <AlertIcon />
                <h3>Không tải được tệp hồ sơ chuẩn từ máy chủ</h3>
              </div>
              <p>{configError}</p>
            </div>
          )}

          {!kit ? (
            <div className="empty-state">
              <p className="empty-state__title">Chưa có dữ liệu hồ sơ chuẩn thương hiệu.</p>
              <p className="muted">
                Kiểm tra backend đang chạy và tệp <code>data/brand/brand_kit.yaml</code> tồn tại trong repo.
              </p>
            </div>
          ) : (
            <>
              <div className="panel section-block">
                <div className="section-head">
                  <h2>
                    {kit.name}
                    {kit.tagline ? ` — ${kit.tagline}` : ''}
                  </h2>
                  {kit.fictional && <span className="badge">Thương hiệu hư cấu (SE373)</span>}
                </div>
                <dl className="meta-grid">
                  <div className="meta-row">
                    <dt>Giới thiệu</dt>
                    <dd>{kit.about ?? '—'}</dd>
                  </div>
                  <div className="meta-row">
                    <dt>Sứ mệnh</dt>
                    <dd>{kit.mission ?? '—'}</dd>
                  </div>
                  <div className="meta-row">
                    <dt>Giọng văn</dt>
                    <dd>{kit.brand_voice?.tone ?? '—'}</dd>
                  </div>
                  <div className="meta-row">
                    <dt>Quy tắc câu văn</dt>
                    <dd>{kit.brand_voice?.sentence_length ?? '—'}</dd>
                  </div>
                </dl>
              </div>

              {kit.products && kit.products.length > 0 && (
                <div className="section-block">
                  <h3>Danh mục sản phẩm &amp; dịch vụ ({kit.products.length})</h3>
                  <div className="scroll">
                    <table className="responsive-table">
                      <thead>
                        <tr>
                          <th>Sản phẩm / Dịch vụ</th>
                          <th>Loại</th>
                          <th>Giá niêm yết</th>
                        </tr>
                      </thead>
                      <tbody>
                        {kit.products.map((p, idx) => (
                          <tr key={p.id ?? idx}>
                            <td data-label="Sản phẩm">
                              <strong>{p.name}</strong>
                            </td>
                            <td data-label="Loại">
                              <span className="badge">{p.type ?? 'product'}</span>
                            </td>
                            <td data-label="Giá" className="num">
                              {p.price ?? '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              <div className="card-grid-2">
                {kit.brand_voice?.banned_words && kit.brand_voice.banned_words.length > 0 && (
                  <div className="panel section-block">
                    <h3>Từ ngữ bị cấm ({kit.brand_voice.banned_words.length})</h3>
                    <div className="domain-chip-list">
                      {kit.brand_voice.banned_words.map((w) => (
                        <span key={w} className="badge badge--error">
                          {w}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {kit.competitors && kit.competitors.length > 0 && (
                  <div className="panel section-block">
                    <h3>Đối thủ cạnh tranh hư cấu ({kit.competitors.length})</h3>
                    <ul className="inline-list">
                      {kit.competitors.map((c) => (
                        <li key={c.name}>
                          <strong>{c.name}</strong>
                          {c.positioning ? ` — ${c.positioning}` : ''}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              {kit.approved_claims && kit.approved_claims.length > 0 && (
                <div className="panel section-block">
                  <h3>Khẳng định nội bộ được phép công bố ({kit.approved_claims.length})</h3>
                  <ul className="inline-list">
                    {kit.approved_claims.map((c, idx) => (
                      <li key={c.id ?? idx}>
                        <strong>{c.claim}</strong>
                        {c.evidence && <div className="evidence-quote">Căn cứ: {c.evidence}</div>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </section>
      )}
    </div>
  )
}
