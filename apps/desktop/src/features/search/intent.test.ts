import type { SearchIntent } from 'api-client'

import { fileRequest, localMidnight } from './intent'

const base: SearchIntent = {
  query: '', types: [], exts: [], after: null, before: null, labels: [], source: 'rules', model_available: false,
}

describe('fileRequest', () => {
  it('uses the text as typed without an understanding', () => {
    expect(fileRequest('report.pdf', null)).toEqual({ text: 'report.pdf', options: {} })
    expect(fileRequest('budget', { ...base, query: 'budget', source: 'plain' })).toEqual({ text: 'budget', options: {} })
  })

  it('turns dates into local midnights and keeps only the filters given', () => {
    expect(fileRequest('pdfs since march', { ...base, exts: ['pdf'], after: '2026-03-01' })).toEqual({
      text: '', options: { exts: ['pdf'], after: new Date(2026, 2, 1).getTime() / 1000 },
    })
    expect(localMidnight('2026-12-31')).toBe(new Date(2026, 11, 31).getTime() / 1000)
  })

  it('falls back to the text when an answer has neither words nor filters', () => {
    expect(fileRequest('stuff', { ...base, source: 'model' })).toEqual({ text: 'stuff', options: {} })
  })
})
