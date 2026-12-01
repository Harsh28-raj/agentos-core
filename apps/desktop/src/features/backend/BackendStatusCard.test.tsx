import { fireEvent, render, screen, waitFor } from '@testing-library/react'

import { BackendStatusCard } from './BackendStatusCard'

describe('BackendStatusCard', () => {
  it('renders nothing outside the desktop shell', () => {
    const { container } = render(<BackendStatusCard status={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('shows the state as text', () => {
    render(<BackendStatusCard status={{ state: 'ready', baseUrl: 'http://127.0.0.1:1', token: 't' }} />)
    expect(screen.getByRole('status')).toHaveTextContent('Connected')
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })

  it('shows the attempt while restarting', () => {
    render(<BackendStatusCard status={{ state: 'restarting', attempt: 2 }} />)
    expect(screen.getByRole('status')).toHaveTextContent('Restarting the assistant… (attempt 2)')
  })

  it('shows the reason, details and a working Retry when it failed', async () => {
    const onRetry = vi.fn().mockResolvedValue(undefined)
    render(
      <BackendStatusCard
        status={{ state: 'failed', reason: 'backend exited during startup (exit code: 3)', stderrTail: 'Traceback' }}
        onRetry={onRetry}
      />,
    )
    expect(screen.getByText('backend exited during startup (exit code: 3)')).toBeInTheDocument()
    expect(screen.getByText('Traceback')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(onRetry).toHaveBeenCalledOnce())
    expect(await screen.findByRole('button', { name: 'Retry' })).toBeEnabled()
  })
})
