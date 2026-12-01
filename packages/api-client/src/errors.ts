/** An HTTP error with the server's own message (FastAPI `detail`) and status. */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/** FastAPI errors look like {detail: "..."} or, for validation errors, {detail: [{msg: "..."}]}. */
export async function errorMessage(response: Response): Promise<string> {
  try {
    const data: unknown = await response.json()
    const detail = (data as { detail?: unknown } | null)?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail.map((d: { msg?: string }) => (d.msg ?? '').replace(/^Value error, /, '')).join('; ')
    }
  } catch {
    // Not JSON
  }
  return `Request failed (${response.status})`
}
