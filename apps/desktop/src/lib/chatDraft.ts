/** Text handed to the Chat panel by another screen (the palette's "Ask the agent", SPEC-P6.3; a radial menu slice,
 *  SPEC-P6.1). Read once, then cleared, so it fills the composer for the user to send; it is never sent
 *  automatically. A Chat panel that is already open is told through `onChatDraft`. */
let pending = ''
const listeners = new Set<() => void>()

export function setChatDraft(text: string): void {
  pending = text
  listeners.forEach((listener) => listener())
}

export function takeChatDraft(): string {
  const text = pending
  pending = ''
  return text
}

/** Calls `listener` whenever a new draft is set; returns the unsubscribe function. */
export function onChatDraft(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}
