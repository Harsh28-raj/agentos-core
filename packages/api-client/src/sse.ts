/** Reads a Server-Sent Events body and calls `onData` with each `data:` payload parsed as JSON.
 *  Malformed frames are skipped rather than aborting the stream. */
export async function readSse<T>(body: ReadableStream<Uint8Array>, onData: (data: T) => void): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const frames = buffer.split('\n\n')
    buffer = frames.pop() ?? ''
    for (const frame of frames) emit(frame, onData)
  }
  buffer += decoder.decode()
  if (buffer.trim()) emit(buffer, onData)
}

function emit<T>(frame: string, onData: (data: T) => void): void {
  const line = frame.split('\n').find((l) => l.startsWith('data: '))
  if (!line) return
  try {
    onData(JSON.parse(line.slice(6)) as T)
  } catch {
    // Ignore a malformed frame
  }
}
