import { FolderPlus, X } from 'lucide-react'
import { useState } from 'react'

import { cx, ui } from '../../components/ui'
import { pickFolder } from '../../lib/tauri'

interface Props {
  folders: string[]
  onChange: (folders: string[]) => void
  pick?: (title: string) => Promise<string | null>
}

/** Editable list of folders: the native picker in the desktop shell, a path field as fallback. */
export function FolderList({ folders, onChange, pick = pickFolder }: Props) {
  const [typed, setTyped] = useState('')

  const add = (folder: string) => {
    const clean = folder.trim()
    if (clean && !folders.includes(clean)) onChange([...folders, clean])
  }
  const browse = async () => {
    const chosen = await pick('Choose a folder to search')
    if (chosen) add(chosen)
  }

  return (
    <div className="flex flex-col gap-2">
      {folders.length === 0 && <p className={ui.hint}>No folders yet.</p>}
      <ul className="flex flex-col gap-1">
        {folders.map((folder) => (
          <li key={folder} className="flex items-center justify-between gap-2 rounded-md bg-subtle px-2 py-1">
            <span className="selectable truncate font-mono text-xs text-fg">{folder}</span>
            <button
              type="button"
              aria-label={`Remove ${folder}`}
              className="cursor-pointer rounded p-1 text-fg-muted hover:text-danger"
              onClick={() => onChange(folders.filter((f) => f !== folder))}
            >
              <X aria-hidden size={14} />
            </button>
          </li>
        ))}
      </ul>
      <div className="flex gap-2">
        <input
          aria-label="Folder path"
          placeholder="C:\Users\you\Documents"
          className={ui.input}
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              add(typed)
              setTyped('')
            }
          }}
        />
        <button type="button" className={cx(ui.button, ui.secondary)} onClick={browse}>
          <FolderPlus aria-hidden size={14} /> Browse…
        </button>
      </div>
    </div>
  )
}
