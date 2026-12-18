import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import type { ApiClient, ContentResult, FileResult, SearchIntent, SearchStatus } from 'api-client'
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

const plain = (text: string): SearchIntent => ({
  query: text, types: [], exts: [], after: null, before: null, labels: [], source: 'plain', model_available: false,
})
const invoiceLastMonth: SearchIntent = {
  query: 'invoice', types: ['pdf'], exts: ['pdf'], after: '2026-03-01', before: '2026-04-01',
  labels: ['PDF', 'last month'], source: 'rules', model_available: true,
}

function fake(understood: (text: string, model: boolean) => SearchIntent = (text) => plain(text)) {
  const search = {
    understand: vi.fn(async (text: string, model = false) => understood(text, model)),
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

  it('uses the selected search mode when choosing an example', async () => {
    const { client, search } = fake()
    renderWithApi(<SearchPanel />, client)
    fireEvent.click(screen.getByRole('tab', { name: 'Contents' }))
    fireEvent.click(screen.getByRole('button', { name: 'project budget' }))

    expect(screen.getByRole('searchbox', { name: 'Search' })).toHaveValue('project budget')
    await act(async () => { await vi.advanceTimersByTimeAsync(200) })
    await waitFor(() => expect(search.content).toHaveBeenCalledWith('project budget'))
    expect(search.files).not.toHaveBeenCalled()
  })

  it('searches file names once typing settles and shows size and folder', async () => {
    const { client, search } = fake()
    renderWithApi(<SearchPanel />, client)
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search' }), { target: { value: 'inv' } })
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search' }), { target: { value: 'invoice' } })
    await act(async () => { await vi.advanceTimersByTimeAsync(200) })
    expect(await screen.findByText('invoice-2024.pdf')).toBeInTheDocument()
    expect(search.files).toHaveBeenCalledTimes(1)
    expect(search.files).toHaveBeenCalledWith('invoice', {})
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

  it('clears an Open error when the search changes', async () => {
    const { client, search } = fake()
    search.open.mockRejectedValueOnce(new Error('Programs and scripts are not opened from search: use Show in folder.'))
    renderWithApi(<SearchPanel />, client)
    await type('invoice')
    fireEvent.click(await screen.findByRole('button', { name: 'Open invoice-2024.pdf' }))
    expect(await screen.findByText(/Programs and scripts are not opened/)).toBeInTheDocument()
    await type('report')
    expect(screen.queryByText(/Programs and scripts are not opened/)).not.toBeInTheDocument()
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

  it('shows what it understood and searches with those filters', async () => {
    const { client, search } = fake(() => invoiceLastMonth)
    renderWithApi(<SearchPanel />, client)
    await type('invoice pdf from last month')
    const chips = await screen.findByRole('list', { name: 'Understood as' })
    expect(within(chips).getAllByRole('listitem').map((li) => li.textContent)).toEqual(
      ['Name: invoice', 'PDF', 'last month'])
    await waitFor(() => expect(search.files).toHaveBeenCalledTimes(1))
    expect(search.understand).toHaveBeenCalledWith('invoice pdf from last month', false)
    expect(search.files).toHaveBeenCalledWith('invoice', {
      exts: ['pdf'], after: new Date(2026, 2, 1).getTime() / 1000, before: new Date(2026, 3, 1).getTime() / 1000,
    })
    expect(screen.getByText('Press Enter to let the model read it.')).toBeInTheDocument()
  })

  it('asks the model on Enter and marks its answer', async () => {
    const byModel: SearchIntent = { ...invoiceLastMonth, query: 'board', labels: ['Presentation'], source: 'model',
                                    types: ['presentation'], exts: ['ppt', 'pptx'], after: null, before: null }
    const { client, search } = fake((_, model) => (model ? byModel : invoiceLastMonth))
    renderWithApi(<SearchPanel />, client)
    await type('the slides for the board')
    fireEvent.keyDown(screen.getByRole('searchbox', { name: 'Search' }), { key: 'Enter' })
    expect(await screen.findByText('AI')).toBeInTheDocument()
    expect(search.understand).toHaveBeenLastCalledWith('the slides for the board', true)
    await waitFor(() => expect(search.files).toHaveBeenLastCalledWith('board', { exts: ['ppt', 'pptx'] }))
    expect(screen.queryByText('Press Enter to let the model read it.')).not.toBeInTheDocument()
  })

  it('searches the exact text on request, until the text changes', async () => {
    const { client, search } = fake((text) => ({ ...invoiceLastMonth, query: text.split(' ')[0] ?? '' }))
    renderWithApi(<SearchPanel />, client)
    await type('invoice pdf')
    fireEvent.click(await screen.findByRole('button', { name: 'Search the exact text' }))
    await waitFor(() => expect(search.files).toHaveBeenLastCalledWith('invoice pdf', {}))
    expect(screen.getByText(/Searching the exact text/)).toBeInTheDocument()
    await type('report pdf')
    expect(await screen.findByRole('list', { name: 'Understood as' })).toBeInTheDocument()
    await waitFor(() => expect(search.files).toHaveBeenLastCalledWith('report', expect.objectContaining({ exts: ['pdf'] })))
  })

  it('searches the text as typed when understanding fails', async () => {
    const { client, search } = fake(() => { throw new Error('down') })
    renderWithApi(<SearchPanel />, client)
    await type('invoice')
    await waitFor(() => expect(search.files).toHaveBeenCalledWith('invoice', {}))
  })
})
