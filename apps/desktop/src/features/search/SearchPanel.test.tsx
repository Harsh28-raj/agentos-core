import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import type { ApiClient, ContentResult, FileResult, SearchStatus } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { SearchPanel } from './SearchPanel'

const file: FileResult = {
  path: 'C:/Docs/invoice-2024.pdf', name: 'invoice-2024.pdf', folder: 'C:/Docs', ext: 'pdf', is_dir: false,
  size: 1536, modified: 1_733_000_000, highlights: [[8, 15]],
}
const doc: ContentResult = {
  path: 'C:/Notes/plan.md', name: 'plan.md', folder: 'C:/Notes', snippet: 'Quarterly budget review',
  score: 0.03, matched_by: ['keyword'],
}
const status: SearchStatus = {
  available: true, reason: null,
  files: { files: 120_000, folders: 9000, scanning: true, roots: [{ path: 'C:/', last_scan_at: null }] },
  content: { documents: 12, chunks: 40, vectors: 0, folders: ['C:/Notes'], last_indexed_at: null,
             embeddings_available: false },
}

function fake() {
  const search = {
    files: vi.fn(async () => ({ available: true, reason: null, results: [file] })),
    content: vi.fn(async () => ({ available: true, reason: null, results: [doc], keyword_only: true })),
    status: vi.fn(async () => status),
    open: vi.fn(async () => undefined),
  }
  return { client: { search } as unknown as ApiClient, search }
}

describe('SearchPanel', () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
  afterEach(() => vi.useRealTimers())

  const type = async (text: string) => {
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search' }), { target: { value: text } })
    await act(async () => { await vi.advanceTimersByTimeAsync(200) })
  }

  it('searches file names once typing settles and shows size and folder', async () => {
    const { client, search } = fake()
    renderWithApi(<SearchPanel />, client)
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search' }), { target: { value: 'inv' } })
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search' }), { target: { value: 'invoice' } })
    await act(async () => { await vi.advanceTimersByTimeAsync(200) })
    expect(await screen.findByText('invoice-2024.pdf')).toBeInTheDocument()
    expect(search.files).toHaveBeenCalledTimes(1)
    expect(search.files).toHaveBeenCalledWith('invoice')
    expect(screen.getByText(/1\.5 KB/)).toBeInTheDocument()
    expect(await screen.findByText(/^Indexing your drives… [\d,.\s]+ files indexed so far$/)).toBeInTheDocument()
  })

  it('switches to contents and says when meaning search is off', async () => {
    const { client, search } = fake()
    renderWithApi(<SearchPanel />, client)
    fireEvent.click(screen.getByRole('tab', { name: 'Contents' }))
    await type('budget')
    expect(await screen.findByText('Quarterly budget review')).toBeInTheDocument()
    expect(search.content).toHaveBeenCalledWith('budget')
    expect(await screen.findByText(/keyword search only: start Ollama/)).toBeInTheDocument()
  })

  it('opens a result or shows it in its folder', async () => {
    const { client, search } = fake()
    renderWithApi(<SearchPanel />, client)
    await type('invoice')
    fireEvent.click(await screen.findByRole('button', { name: 'Open invoice-2024.pdf' }))
    fireEvent.click(screen.getByRole('button', { name: 'Show invoice-2024.pdf in folder' }))
    await waitFor(() => expect(search.open).toHaveBeenCalledTimes(2))
    expect(search.open).toHaveBeenNthCalledWith(1, file.path, 'open')
    expect(search.open).toHaveBeenNthCalledWith(2, file.path, 'reveal')
  })

  it('does not search an empty box and clears with Escape', async () => {
    const { client, search } = fake()
    renderWithApi(<SearchPanel />, client)
    await type('   ')
    expect(search.files).not.toHaveBeenCalled()
    await type('invoice')
    fireEvent.keyDown(screen.getByRole('searchbox', { name: 'Search' }), { key: 'Escape' })
    expect(screen.getByRole('searchbox', { name: 'Search' })).toHaveValue('')
  })
})
