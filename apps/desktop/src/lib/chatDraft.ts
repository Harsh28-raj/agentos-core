/** Text handed to the Chat panel by another screen (the palette's "Ask the agent", SPEC-P6.3). Read once, then
 *  cleared, so it fills the composer for the user to send; it is never sent automatically. */
let pending = ''

export function setChatDraft(text: string): void {
  pending = text
}

export function takeChatDraft(): string {
  const text = pending
  pending = ''
  return text
}
