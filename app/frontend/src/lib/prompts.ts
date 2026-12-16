import type { Intent, Prompt } from '../api.ts'

export const PROMPT_INTENTS: readonly Intent[] = [
  'informational',
  'navigational',
  'commercial',
  'transactional',
]

export function filterPrompts(
  prompts: readonly Prompt[],
  intent: Intent | 'all',
  query: string,
): Prompt[] {
  const needle = query.trim().toLowerCase()
  return prompts.filter((p) => {
    if (intent !== 'all' && p.intent !== intent) return false
    if (!needle) return true
    return p.text.toLowerCase().includes(needle) || p.topic.toLowerCase().includes(needle)
  })
}

export function togglePromptSelection(
  selected: readonly string[],
  id: string,
  maxCount: number,
): string[] {
  if (selected.includes(id)) {
    return selected.filter((item) => item !== id)
  }
  if (selected.length >= maxCount) {
    return [...selected]
  }
  return [...selected, id]
}

export function pickInitialPromptIds(
  prompts: readonly Prompt[],
  currentTexts: readonly string[],
  defaultCount: number,
  maxCount: number,
): string[] {
  const normalized = new Set(currentTexts.map((t) => t.trim()).filter(Boolean))
  const matched = prompts
    .filter((p) => normalized.has(p.text.trim()))
    .slice(0, maxCount)
    .map((p) => p.id)
  if (matched.length > 0) {
    return matched
  }
  return prompts.slice(0, Math.min(defaultCount, maxCount)).map((p) => p.id)
}
