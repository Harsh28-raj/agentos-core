import type { ReactNode } from 'react'

/**
 * Minimal markdown for agent replies: code blocks, inline code, **bold**, *italic*, headings,
 * bullet / numbered lists and [links](https://...). Builds React elements only (never raw HTML),
 * so text quoted from emails or web pages cannot inject markup or `javascript:` links.
 */

const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\*[^*\s][^*\n]*\*|_[^_\s][^_\n]*_)|(\[[^\]\n]+\]\([^)\s]+\))/g

function safeHref(url: string): string | null {
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' || parsed.protocol === 'mailto:' ? parsed.href : null
  } catch {
    return null
  }
}

function inline(text: string, keyBase: string): ReactNode[] {
  const out: ReactNode[] = []
  let last = 0
  let i = 0
  for (const match of text.matchAll(INLINE)) {
    const [token] = match
    const start = match.index ?? 0
    if (start > last) out.push(text.slice(last, start))
    const key = `${keyBase}-${i++}`
    if (match[1]) {
      out.push(
        <code key={key} className="rounded-md border border-line bg-subtle px-1.5 py-0.5 font-mono text-[0.85em]">
          {token.slice(1, -1)}
        </code>,
      )
    } else if (match[2]) {
      out.push(<strong key={key} className="font-bold text-fg">{inline(token.slice(2, -2), key)}</strong>)
    } else if (match[3]) {
      out.push(<em key={key}>{inline(token.slice(1, -1), key)}</em>)
    } else if (match[4]) {
      const label = token.slice(1, token.indexOf(']'))
      const href = safeHref(token.slice(token.indexOf('](') + 2, -1))
      out.push(
        href ? (
          <a key={key} href={href} target="_blank" rel="noopener noreferrer" className="font-semibold text-accent-text underline decoration-accent/40 underline-offset-2 hover:decoration-accent">
            {label}
          </a>
        ) : (
          label
        ),
      )
    }
    last = start + token.length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

type Block =
  | { kind: 'code'; text: string }
  | { kind: 'heading'; level: number; text: string }
  | { kind: 'list'; ordered: boolean; items: string[] }
  | { kind: 'paragraph'; lines: string[] }

function parse(source: string): Block[] {
  const blocks: Block[] = []
  const lines = source.replace(/\r\n/g, '\n').split('\n')
  const at = (k: number): string => lines[k] ?? '' // loop guards keep k in range; this makes it explicit
  for (let i = 0; i < lines.length; ) {
    const line = at(i)
    if (line.trimStart().startsWith('```')) {
      const body: string[] = []
      i++
      while (i < lines.length && !at(i).trimStart().startsWith('```')) body.push(at(i++))
      i++ // closing fence (or end of text while streaming)
      blocks.push({ kind: 'code', text: body.join('\n') })
      continue
    }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line)
    if (heading) {
      blocks.push({ kind: 'heading', level: (heading[1] ?? '').length, text: heading[2] ?? '' })
      i++
      continue
    }
    const bullet = /^\s*[-*•]\s+(.*)$/
    const numbered = /^\s*\d+[.)]\s+(.*)$/
    if (bullet.test(line) || numbered.test(line)) {
      const ordered = numbered.test(line)
      const pattern = ordered ? numbered : bullet
      const items: string[] = []
      while (i < lines.length && pattern.test(at(i))) items.push(pattern.exec(at(i++))?.[1] ?? '')
      blocks.push({ kind: 'list', ordered, items })
      continue
    }
    if (!line.trim()) {
      i++
      continue
    }
    const para: string[] = []
    while (i < lines.length && at(i).trim() && !/^(#{1,4}\s|\s*[-*•]\s|\s*\d+[.)]\s|\s*```)/.test(at(i))) para.push(at(i++))
    if (para.length === 0) para.push(at(i++)) // never stall on an unexpected line
    blocks.push({ kind: 'paragraph', lines: para })
  }
  return blocks
}

export function Markdown({ text }: { text: string }) {
  return (
    <div className="space-y-3 break-words">
      {parse(text).map((block, b) => {
        const key = `b${b}`
        switch (block.kind) {
          case 'code':
            return (
              <pre key={key} className="overflow-x-auto rounded-xl border border-line bg-canvas p-3.5 font-mono text-[13px] leading-relaxed">
                <code>{block.text}</code>
              </pre>
            )
          case 'heading':
            return (
              <div key={key} className={`font-display font-bold text-fg ${block.level <= 2 ? 'text-lg' : 'text-base'}`}>
                {inline(block.text, key)}
              </div>
            )
          case 'list': {
            const Tag = block.ordered ? 'ol' : 'ul'
            return (
              <Tag key={key} className={`${block.ordered ? 'list-decimal' : 'list-disc'} pl-5 space-y-1 marker:text-fg-subtle`}>
                {block.items.map((item, n) => (
                  <li key={`${key}-${n}`}>{inline(item, `${key}-${n}`)}</li>
                ))}
              </Tag>
            )
          }
          default:
            return (
              <p key={key} className="whitespace-pre-wrap">
                {inline(block.lines.join('\n'), key)}
              </p>
            )
        }
      })}
    </div>
  )
}
