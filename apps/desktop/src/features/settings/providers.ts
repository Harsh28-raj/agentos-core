import type { Provider } from 'api-client'

/** Providers whose keys the desktop app manages, in display order. */
export const PROVIDERS: readonly { id: Provider; name: string; hint: string }[] = [
  { id: 'groq', name: 'Groq', hint: 'Used for chat today. Free keys at console.groq.com.' },
  { id: 'tavily', name: 'Tavily', hint: 'Web search for the research agent (optional).' },
  { id: 'openai', name: 'OpenAI', hint: 'Used once provider choice arrives.' },
  { id: 'anthropic', name: 'Anthropic', hint: 'Used once provider choice arrives.' },
]
