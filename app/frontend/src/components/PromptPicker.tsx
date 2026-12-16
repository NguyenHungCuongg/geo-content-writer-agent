import { useMemo, useState } from 'react'
import type { Intent, Prompt } from '../api'
import { filterPrompts, PROMPT_INTENTS, togglePromptSelection } from '../lib/prompts'

export function PromptPicker({
  prompts,
  selectedIds,
  maxCount,
  idPrefix,
  onChange,
}: {
  prompts: Prompt[]
  selectedIds: string[]
  maxCount: number
  idPrefix: string
  onChange: (nextIds: string[]) => void
}) {
  const [intent, setIntent] = useState<Intent | 'all'>('all')
  const [query, setQuery] = useState('')

  const visible = useMemo(
    () => filterPrompts(prompts, intent, query),
    [prompts, intent, query],
  )

  return (
    <div className="section-block" style={{ gap: 'var(--space-sm)' }}>
      <div className="row-actions" style={{ flexWrap: 'wrap', justifyContent: 'space-between' }}>
        <div className="row-actions" style={{ flexWrap: 'wrap', flex: 1 }}>
          <select
            aria-label="Lọc câu hỏi theo ý định"
            value={intent}
            onChange={(e) => setIntent(e.target.value as Intent | 'all')}
            style={{ width: 'auto', minWidth: '130px' }}
          >
            <option value="all">Tất cả ({prompts.length})</option>
            {PROMPT_INTENTS.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
          <input
            type="search"
            aria-label="Tìm nhanh trong bộ câu hỏi"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Tìm trong danh sách câu hỏi…"
            style={{ flex: 1, minWidth: '160px' }}
          />
        </div>
        <button
          type="button"
          className="btn btn--quiet btn--compact"
          disabled={selectedIds.length === 0}
          onClick={() => onChange([])}
        >
          Bỏ chọn hết
        </button>
      </div>

      <div className="scroll table-scroll-cap">
        <table>
          <tbody>
            {visible.length === 0 ? (
              <tr>
                <td colSpan={3} className="muted" style={{ textAlign: 'center', padding: 'var(--space-md)' }}>
                  Không có câu hỏi nào khớp bộ lọc hiện tại.
                </td>
              </tr>
            ) : (
              visible.map((p) => {
                const checked = selectedIds.includes(p.id)
                const disabled = !checked && selectedIds.length >= maxCount
                return (
                  <tr key={p.id}>
                    <td style={{ width: '32px' }}>
                      <input
                        type="checkbox"
                        id={`${idPrefix}-${p.id}`}
                        checked={checked}
                        disabled={disabled}
                        onChange={() => onChange(togglePromptSelection(selectedIds, p.id, maxCount))}
                      />
                    </td>
                    <td>
                      <label htmlFor={`${idPrefix}-${p.id}`} style={{ cursor: disabled ? 'not-allowed' : 'pointer' }}>
                        {p.text}
                      </label>
                    </td>
                    <td>
                      <span className="badge">{p.intent}</span>
                    </td>
                  </tr>
                )
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
