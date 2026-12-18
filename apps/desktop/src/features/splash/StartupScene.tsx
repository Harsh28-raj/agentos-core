/* Layers for the processor flyover (SPEC-P1.10c). The camera and projections move independently. */
import { Activity, AudioLines, BrainCircuit, CircuitBoard, Database, Network, Radar } from 'lucide-react'
import type { CSSProperties } from 'react'

const MODULES = [
  { id: 'network', x: 22, y: 25, hue: '190', Icon: Network },
  { id: 'memory', x: 76, y: 19, hue: '265', Icon: Database },
  { id: 'telemetry', x: 85, y: 55, hue: '191', Icon: Activity },
  { id: 'audio', x: 72, y: 77, hue: '288', Icon: AudioLines },
  { id: 'radar', x: 24, y: 76, hue: '211', Icon: Radar },
  { id: 'control', x: 12, y: 54, hue: '271', Icon: CircuitBoard },
] as const

const SIDES = ['north', 'east', 'south', 'west'] as const

/** The camera animates a single circuit board with raised chips and six optical modules. */
export function StartupScene() {
  return (
    <div className="boot-stage" aria-hidden="true">
      <div className="boot-world" data-testid="startup-camera">
        <div className="boot-board" />
        {SIDES.map((side) => <div key={side} className={`boot-traces boot-traces-${side}`} />)}
        <div className="boot-processor">
          <div className="boot-socket" />
          <div className="boot-chip">
            <div className="boot-chip-grid" />
            <div className="boot-projection boot-brain"><BrainCircuit strokeWidth={1.35} /></div>
          </div>
        </div>
        {MODULES.map(({ id, x, y, hue, Icon }, index) => (
          <div key={id} className="boot-module" data-testid="startup-hologram" style={{
            '--module-x': `${x}%`, '--module-y': `${y}%`, '--module-hue': hue,
            '--module-delay': `${350 + index * 85}ms`,
          } as CSSProperties}>
            <div className="boot-module-pad" />
            <div className="boot-projection"><Icon strokeWidth={1.3} /></div>
          </div>
        ))}
      </div>
    </div>
  )
}
