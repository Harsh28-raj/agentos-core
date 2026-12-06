import type { Watch } from 'api-client'

/** The request handed to Chat: the agent writes the text and calls `watch_followup_draft`, which the user approves. */
export function followupRequest(watch: Watch): string {
  const to = watch.rules.contact ? ` to ${watch.rules.contact}` : ''
  return `Write a short, polite follow-up email${to} for my watch #${watch.id} "${watch.label}" and create it as a Gmail draft with watch_followup_draft.`
}
