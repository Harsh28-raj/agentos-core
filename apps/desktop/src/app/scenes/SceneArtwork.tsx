/* Line artwork for each destination (SPEC-P1.10d). Marks with a motion class come alive in scene-motion.css:
   `scene-trace` sends a bright dash along a path (pathLength 1000), `scene-pulse` breathes a dot, `scene-spin`
   turns a group about its own centre and `scene-sweep` slides a scan line. All of it is decorative. */
import type { ReactNode } from 'react'

import type { SceneMotif } from './themes'

/** A bright dash travelling along `d`; `delay` staggers several traces on one scene. */
function Trace({ d, delay }: { readonly d: string; readonly delay?: 1 | 2 | 3 }) {
  return <path className={delay ? `scene-trace scene-delay-${delay}` : 'scene-trace'} d={d} pathLength={1000} />
}

const SIGNAL = 'M20 255H111L143 212L170 284L206 150L238 325L269 204L296 255H390L427 222L461 285L495 255H700'
const HORIZON_ARC = 'M236 276a126 126 0 0 1 252 0'
const PACKET_ROUTES = [
  'M36 324h113l66-62h136l63-55h254',
  'M36 365h183l68-52h127l75-63h110',
  'M36 340h86l67-52h155l55-50h146',
] as const
const WAVE = 'M32 259h98l25-34 24 61 28-44h64l42-123 44 211 48-156 34 85h68l27-47 28 47h130'
const BANDS = [
  'M0 310c128 0 154-146 321-146s213 102 397 102',
  'M0 338c128 0 154-146 321-146s213 102 397 102',
  'M0 366c128 0 154-146 321-146s213 102 397 102',
  'M0 394c128 0 154-146 321-146s213 102 397 102',
] as const
const NETWORK = 'M83 232l141 67 113-115 114 75 108-120 92 64M224 299l137 57 90-97 127 68'

const MARKS: Record<SceneMotif, ReactNode> = {
  signal: <>
    <path d={SIGNAL} />
    <path d="M26 275H98L141 251L168 301L205 196L236 352L273 250L304 275H697" opacity=".34" />
    <Trace d={SIGNAL} />
    <circle className="scene-pulse" cx="206" cy="150" r="12" />
    <circle className="scene-pulse scene-delay-2" cx="427" cy="222" r="7" />
  </>,
  horizon: <>
    <path d="M60 277H665M60 296H665M92 314H631M120 329H610M161 345H569" />
    <path d={`${HORIZON_ARC}m-223 0a97 97 0 0 1 194 0`} />
    <Trace d={HORIZON_ARC} />
    <path className="scene-pulse" d="M360 82v38m-148 25 27 23m243 0 27-23" opacity=".55" />
  </>,
  scan: <>
    <path d="M142 167v-39h68m303 0h68v39m0 154v39h-68m-303 0h-68v-39" />
    <rect x="184" y="163" width="355" height="162" rx="20" strokeDasharray="5 8" />
    <path className="scene-sweep" d="M142 259h439" />
    <circle className="scene-pulse" cx="397" cy="215" r="25" /><path d="m416 233 46 44m-175-52h43m-30-10v20" />
  </>,
  orbit: <>
    <ellipse cx="358" cy="241" rx="247" ry="112" transform="rotate(-18 358 241)" />
    <ellipse className="scene-trace" pathLength={1000} cx="358" cy="241" rx="247" ry="112" transform="rotate(-18 358 241)" />
    <ellipse cx="358" cy="241" rx="214" ry="84" transform="rotate(-18 358 241)" strokeDasharray="7 11" />
    <ellipse cx="358" cy="241" rx="169" ry="105" transform="rotate(26 358 241)" opacity=".53" />
    <ellipse className="scene-trace scene-delay-2" pathLength={1000} cx="358" cy="241" rx="169" ry="105" transform="rotate(26 358 241)" />
    <circle className="scene-pulse" cx="358" cy="241" r="45" /><circle cx="531" cy="135" r="13" /><circle cx="185" cy="338" r="9" />
  </>,
  packets: <>
    {PACKET_ROUTES.map((d) => <path key={d} d={d} />)}
    {PACKET_ROUTES.map((d, index) => <Trace key={`t${d}`} d={d} delay={(index + 1) as 1 | 2 | 3} />)}
    <rect className="scene-pulse" x="214" y="255" width="16" height="16" rx="4" />
    <rect className="scene-pulse scene-delay-1" x="395" y="305" width="16" height="16" rx="4" />
    <rect className="scene-pulse scene-delay-2" x="526" y="199" width="16" height="16" rx="4" />
    <rect className="scene-pulse scene-delay-3" x="322" y="165" width="16" height="16" rx="4" />
  </>,
  wave: <>
    <path d={WAVE} />
    <path d="M37 205h650M37 310h650m-550-141v183m107-183v183m107-183v183m107-183v183m107-183v183" opacity=".29" />
    <Trace d={WAVE} />
    <circle className="scene-pulse" cx="313" cy="119" r="8" /><circle className="scene-pulse scene-delay-2" cx="357" cy="330" r="8" />
  </>,
  controls: <>
    <circle className="scene-spin" cx="400" cy="240" r="153" strokeDasharray="7 13" /><circle cx="400" cy="240" r="130" />
    <circle className="scene-spin scene-reverse" cx="400" cy="240" r="88" strokeDasharray="75 16 28 18" />
    <circle className="scene-pulse" cx="400" cy="240" r="58" />
    <path d="M400 87v42m153 111h-42M400 393v-42m-153-111h42m89 0h44m-22-22v44" />
    <path d="M539 146h120M157 320h112" opacity=".42" />
  </>,
  radar: <>
    <circle cx="399" cy="244" r="154" /><circle cx="399" cy="244" r="108" /><circle cx="399" cy="244" r="62" />
    <path d="M399 90v308M245 244h308m-154 0 126-89m-235-20 218 218" opacity=".53" />
    {/* The invisible full circle makes the group's box centre the radar's centre, the turning point. */}
    <g className="scene-spin scene-slow-spin">
      <circle cx="399" cy="244" r="154" stroke="none" />
      <path className="scene-radar-beam" d="M399 244V90a154 154 0 0 1 109 45z" />
    </g>
    <circle className="scene-pulse" cx="477" cy="191" r="10" />
    <circle className="scene-pulse scene-delay-1" cx="349" cy="274" r="7" />
    <circle className="scene-pulse scene-delay-2" cx="422" cy="348" r="8" />
  </>,
  bands: <>
    {BANDS.map((d) => <path key={d} d={d} />)}
    {BANDS.slice(0, 3).map((d, index) => <Trace key={`t${d}`} d={d} delay={(index + 1) as 1 | 2 | 3} />)}
    <circle className="scene-pulse" cx="321" cy="164" r="10" /><circle className="scene-pulse scene-delay-2" cx="321" cy="220" r="8" />
  </>,
  clock: <>
    <circle cx="393" cy="243" r="148" /><circle className="scene-spin scene-slow-spin" cx="393" cy="243" r="136" strokeDasharray="2 16" />
    <path d="M393 107v17m0 238v17m-136-136h17m238 0h17" />
    <g className="scene-spin">
      <circle cx="393" cy="243" r="148" stroke="none" />
      <path d="M393 243v-82" />
    </g>
    <path d="M393 243l58 28" />
    <circle cx="393" cy="243" r="12" /><path d="M148 342h99m281-198h111" opacity=".47" />
  </>,
  network: <>
    <path d={NETWORK} />
    <path d="M337 184l-38-77M451 259l37 128" />
    <Trace d={NETWORK} />
    <circle cx="83" cy="232" r="10" /><circle className="scene-pulse" cx="224" cy="299" r="14" /><circle cx="337" cy="184" r="12" />
    <circle className="scene-pulse scene-delay-2" cx="451" cy="259" r="17" /><circle cx="559" cy="139" r="10" />
    <circle cx="651" cy="203" r="8" /><circle cx="361" cy="356" r="8" /><circle className="scene-pulse scene-delay-1" cx="578" cy="327" r="13" />
  </>,
}

export function SceneArtwork({ motif }: { readonly motif: SceneMotif }) {
  return (
    <svg viewBox="0 0 720 480" fill="none" stroke="currentColor" strokeWidth="1.6" focusable="false">
      <g strokeLinecap="round" strokeLinejoin="round">{MARKS[motif]}</g>
    </svg>
  )
}
