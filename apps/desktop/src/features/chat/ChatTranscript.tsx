import { ApprovalCard, ChatMessage, Typing, type useChatSession } from 'chat-ui'

type ChatSession = ReturnType<typeof useChatSession>

/** The messages of a chat session, its pending approval card and the typing line. Shared by the Chat panel and the
 *  orb's quick chat (SPEC-P6.2), so both show and approve actions the same way. */
export function ChatTranscript({ session, className }: { session: ChatSession; className?: string }) {
  return (
    <div className={className}>
      {session.messages.map((m) => (
        <ChatMessage key={m.id} message={m} />
      ))}
      {session.pending && (
        <ApprovalCard
          key={JSON.stringify(session.pending)}
          actions={session.pending}
          busy={session.busy}
          onDecide={(decision) => void session.decide(decision)}
        />
      )}
      {session.status && <Typing status={session.status} />}
    </div>
  )
}
