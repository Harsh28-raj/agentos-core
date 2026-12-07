import type { FileSearchOptions, SearchIntent } from 'api-client'

/** What the Files list asks the backend for: the name words plus the filters (SPEC-P4.4). */
export interface FileRequest {
  text: string
  options: FileSearchOptions
}

/** A local ISO date ("2026-03-01") → epoch seconds at local midnight, the way the user means "March". */
export function localMidnight(iso: string): number {
  const [year, month, day] = iso.split('-').map(Number)
  return new Date(year ?? 0, (month ?? 1) - 1, day ?? 1).getTime() / 1000
}

/** The request for the typed text: as typed when there is no understanding, otherwise the intent's words and
 * filters. */
export function fileRequest(text: string, intent: SearchIntent | null): FileRequest {
  if (!intent || intent.source === 'plain') return { text, options: {} }
  const options: FileSearchOptions = {}
  if (intent.exts.length > 0) options.exts = intent.exts
  if (intent.after) options.after = localMidnight(intent.after)
  if (intent.before) options.before = localMidnight(intent.before)
  const empty = !intent.query && Object.keys(options).length === 0
  return empty ? { text, options: {} } : { text: intent.query, options }
}
