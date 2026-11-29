import { Link } from 'react-router-dom'
import type { ReactNode } from 'react'
import {
  ArrowRight,
  Bot,
  BrainCircuit,
  CalendarDays,
  Check,
  Eye,
  Globe,
  KeyRound,
  ListChecks,
  Mail,
  MessageSquare,
  Moon,
  Network,
  ScrollText,
  ShieldCheck,
  Sun,
  X,
} from 'lucide-react'
import { Logo } from '../components/common/Logo'
import { btn } from '../components/common/ui'
import { useTheme } from '../theme/useTheme'
import { BRAND } from '../brand'

const FEATURES: { icon: ReactNode; title: string; text: string }[] = [
  { icon: <Network size={20} />, title: 'Agents that coordinate', text: 'A supervisor routes each request to the right specialist and chains them for multi-step tasks.' },
  { icon: <Mail size={20} />, title: 'Gmail, done for you', text: 'Search your inbox, summarise threads and draft replies on your own account.' },
  { icon: <CalendarDays size={20} />, title: 'Calendar that keeps up', text: 'Check when you are free and schedule events, with the right time zone every time.' },
  { icon: <BrainCircuit size={20} />, title: 'Long-term memory', text: 'Remembers your preferences and the documents you upload, privately per account.' },
  { icon: <Globe size={20} />, title: 'Live web research', text: 'Current news, facts and weather, summarised with sources instead of guesses.' },
  { icon: <Eye size={20} />, title: 'Reads images and PDFs', text: 'Drop in a receipt, screenshot or report and ask questions about it.' },
]

const STEPS = [
  { icon: <MessageSquare size={18} />, title: 'Ask in plain language', text: '"Email Rahul and book a sync tomorrow at 4pm."' },
  { icon: <Bot size={18} />, title: 'Agents do the work', text: 'Drafts, availability checks and research happen in seconds.' },
  { icon: <ShieldCheck size={18} />, title: 'You approve the result', text: 'Review the exact email or event, edit it, then approve or reject.' },
]

const CONTROL = [
  { icon: <ListChecks size={18} />, text: 'Every email, event, memory and code run shows a full preview first.' },
  { icon: <ScrollText size={18} />, text: 'Each decision is written to an audit log you can review.' },
  { icon: <KeyRound size={18} />, text: 'Least-privilege Google access: no permission to delete your mail.' },
]

export default function LandingPage() {
  const { theme, toggleTheme } = useTheme()

  return (
    <div className="min-h-screen bg-canvas text-fg">
      <header className="sticky top-0 z-40 border-b border-line bg-canvas/80 backdrop-blur">
        <nav className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6" aria-label="Main">
          <Logo />
          <div className="hidden items-center gap-1 md:flex">
            <a href="#features" className={btn.ghost}>Features</a>
            <a href="#how" className={btn.ghost}>How it works</a>
            <a href="#control" className={btn.ghost}>Your control</a>
          </div>
          <div className="flex items-center gap-1 sm:gap-2">
            <button
              onClick={toggleTheme}
              className={btn.icon}
              aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
            >
              {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
            </button>
            <Link to="/login" className={`${btn.ghost} hidden sm:inline-flex`}>Sign in</Link>
            <Link to="/register" className={`${btn.primary} py-2`}>Get started</Link>
          </div>
        </nav>
      </header>

      <main>
        {/* Hero */}
        <section className="relative overflow-hidden">
          <div
            className="pointer-events-none absolute inset-x-0 top-0 h-[520px]"
            style={{ background: 'radial-gradient(700px circle at 50% 0%, rgb(var(--accent) / 0.16), transparent 70%)' }}
            aria-hidden="true"
          />
          <div className="relative mx-auto max-w-6xl px-4 pb-16 pt-16 text-center sm:px-6 sm:pt-24">
            <p className="mx-auto inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 text-xs font-semibold text-fg-muted">
              <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
              Multi-agent assistant · every action approved by you
            </p>
            <h1 className="mx-auto mt-6 max-w-3xl font-display text-4xl font-bold leading-[1.08] tracking-tight text-balance sm:text-6xl">
              Your inbox, calendar and research, handled by agents you control.
            </h1>
            <p className="mx-auto mt-6 max-w-2xl text-lg leading-relaxed text-fg-muted text-pretty">
              {BRAND.name} reads your mail, plans your schedule and looks things up, then shows you exactly what it wants
              to do before anything is sent or created.
            </p>
            <div className="mt-9 flex flex-col items-center justify-center gap-3 sm:flex-row">
              <Link to="/register" className={`${btn.primary} w-full px-6 py-3 text-base sm:w-auto`}>
                Get started free <ArrowRight size={18} aria-hidden="true" />
              </Link>
              <Link to="/login" className={`${btn.secondary} w-full px-6 py-3 text-base sm:w-auto`}>
                Sign in
              </Link>
            </div>
            <ProductPreview />
          </div>
        </section>

        {/* Features */}
        <section id="features" className="scroll-mt-20 border-t border-line bg-surface">
          <div className="mx-auto max-w-6xl px-4 py-20 sm:px-6">
            <SectionHeading eyebrow="What it does" title="Specialist agents for the work you repeat every day" />
            <ul className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map((f) => (
                <li key={f.title} className="rounded-2xl border border-line bg-canvas p-6 transition-colors hover:border-accent/40">
                  <span className="grid h-11 w-11 place-items-center rounded-xl bg-accent/12 text-accent-text" aria-hidden="true">
                    {f.icon}
                  </span>
                  <h3 className="mt-5 font-display text-lg font-bold">{f.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-fg-muted">{f.text}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* How it works */}
        <section id="how" className="scroll-mt-20">
          <div className="mx-auto max-w-6xl px-4 py-20 sm:px-6">
            <SectionHeading eyebrow="How it works" title="From request to result in three steps" />
            <ol className="mt-12 grid gap-4 md:grid-cols-3">
              {STEPS.map((s, i) => (
                <li key={s.title} className="relative rounded-2xl border border-line bg-surface p-6">
                  <span className="font-mono text-xs font-semibold text-fg-subtle">0{i + 1}</span>
                  <div className="mt-3 flex items-center gap-3">
                    <span className="grid h-9 w-9 place-items-center rounded-lg bg-accent/12 text-accent-text" aria-hidden="true">{s.icon}</span>
                    <h3 className="font-display text-lg font-bold">{s.title}</h3>
                  </div>
                  <p className="mt-3 text-sm leading-relaxed text-fg-muted">{s.text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Control */}
        <section id="control" className="scroll-mt-20 border-y border-line bg-surface">
          <div className="mx-auto grid max-w-6xl items-center gap-12 px-4 py-20 sm:px-6 lg:grid-cols-2">
            <div>
              <SectionHeading align="left" eyebrow="Your control" title="Nothing leaves without your approval" />
              <p className="mt-4 text-fg-muted leading-relaxed">
                Agents can draft and plan freely. Anything that affects the outside world, such as sending an email or
                creating an event, stops and waits for you.
              </p>
              <ul className="mt-8 space-y-4">
                {CONTROL.map((c) => (
                  <li key={c.text} className="flex gap-3">
                    <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent/12 text-accent-text" aria-hidden="true">{c.icon}</span>
                    <span className="text-sm leading-relaxed">{c.text}</span>
                  </li>
                ))}
              </ul>
            </div>
            <ApprovalPreview />
          </div>
        </section>

        {/* CTA */}
        <section className="mx-auto max-w-6xl px-4 py-20 sm:px-6">
          <div className="relative overflow-hidden rounded-3xl border border-line bg-surface px-6 py-14 text-center sm:px-12">
            <div
              className="pointer-events-none absolute inset-0"
              style={{ background: 'radial-gradient(500px circle at 50% 120%, rgb(var(--accent) / 0.18), transparent 70%)' }}
              aria-hidden="true"
            />
            <h2 className="relative font-display text-3xl font-bold tracking-tight text-balance sm:text-4xl">
              Give your busywork to agents. Keep the final say.
            </h2>
            <p className="relative mx-auto mt-3 max-w-xl text-fg-muted">Create an account in seconds and connect Google when you're ready.</p>
            <Link to="/register" className={`${btn.primary} relative mt-8 px-6 py-3 text-base`}>
              Get started free <ArrowRight size={18} aria-hidden="true" />
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-4 py-8 text-sm text-fg-muted sm:flex-row sm:px-6">
          <Logo />
          <p>Multi-agent assistant · human-approved actions</p>
        </div>
      </footer>
    </div>
  )
}

function SectionHeading({ eyebrow, title, align = 'center' }: { eyebrow: string; title: string; align?: 'center' | 'left' }) {
  return (
    <div className={align === 'center' ? 'mx-auto max-w-2xl text-center' : ''}>
      <p className="font-mono text-xs font-semibold uppercase tracking-[0.14em] text-accent-text">{eyebrow}</p>
      <h2 className="mt-3 font-display text-3xl font-bold tracking-tight text-balance sm:text-4xl">{title}</h2>
    </div>
  )
}

/** Static illustration of the chat (not interactive). */
function ProductPreview() {
  return (
    <figure className="mx-auto mt-16 max-w-4xl text-left" aria-label={`Preview of a ${BRAND.name} conversation`}>
      <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-2xl shadow-black/10">
        <div className="flex items-center gap-2 border-b border-line px-4 py-3" aria-hidden="true">
          <span className="h-3 w-3 rounded-full bg-danger/70" />
          <span className="h-3 w-3 rounded-full bg-warning/70" />
          <span className="h-3 w-3 rounded-full bg-accent/70" />
          <span className="ml-3 text-xs font-semibold text-fg-subtle">{BRAND.name} · Assistant</span>
        </div>
        <div className="space-y-5 p-5 sm:p-8" aria-hidden="true">
          <div className="flex justify-end">
            <p className="max-w-[80%] rounded-2xl rounded-br-md border border-accent/20 bg-accent/12 px-4 py-2.5 text-[15px]">
              Am I free tomorrow at 4pm? If so, invite Rahul to a 30 min sync.
            </p>
          </div>
          <div className="flex gap-3">
            <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-accent/15 text-accent-text"><Bot size={15} /></span>
            <div className="space-y-3 text-[15px] leading-relaxed">
              <p>You're free from <strong>3:30 to 6:00 pm</strong> tomorrow. I've prepared the invite:</p>
              <div className="rounded-xl border border-warning/35 bg-warning/[0.06] p-4">
                <p className="flex items-center gap-2 text-sm font-bold"><ShieldCheck size={16} className="text-warning" /> Needs your approval</p>
                <dl className="mt-3 grid grid-cols-[90px_1fr] gap-y-1.5 text-sm">
                  <dt className="text-fg-subtle">Event</dt><dd>Sync with Rahul</dd>
                  <dt className="text-fg-subtle">When</dt><dd>Tomorrow · 4:00–4:30 pm</dd>
                  <dt className="text-fg-subtle">Guests</dt><dd>rahul@example.com</dd>
                </dl>
                <div className="mt-4 flex gap-2">
                  <span className={`${btn.primary} pointer-events-none px-3 py-1.5 text-xs`}><Check size={14} /> Approve</span>
                  <span className={`${btn.secondary} pointer-events-none px-3 py-1.5 text-xs`}><X size={14} /> Reject</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </figure>
  )
}

function ApprovalPreview() {
  return (
    <figure className="rounded-2xl border border-line bg-canvas p-5 shadow-xl shadow-black/5" aria-label="Example approval card for an email">
      <div aria-hidden="true">
        <p className="flex items-center gap-2 text-sm font-bold"><Mail size={16} className="text-fg-muted" /> Send email</p>
        <dl className="mt-4 space-y-2 text-sm">
          <div className="grid grid-cols-[80px_1fr]"><dt className="text-fg-subtle">To</dt><dd>priya@example.com</dd></div>
          <div className="grid grid-cols-[80px_1fr]"><dt className="text-fg-subtle">Subject</dt><dd>Q3 report — final numbers</dd></div>
          <div className="grid grid-cols-[80px_1fr]"><dt className="text-fg-subtle">Body</dt><dd className="text-fg-muted">Hi Priya, attaching the final Q3 figures we discussed…</dd></div>
        </dl>
        <div className="mt-5 flex flex-wrap gap-2 border-t border-line pt-4">
          <span className={`${btn.primary} pointer-events-none px-3 py-2 text-xs`}><Check size={14} /> Approve</span>
          <span className={`${btn.ghost} pointer-events-none border border-line px-3 py-2 text-xs`}>Edit</span>
          <span className={`${btn.secondary} pointer-events-none px-3 py-2 text-xs`}><X size={14} /> Reject</span>
        </div>
      </div>
    </figure>
  )
}
