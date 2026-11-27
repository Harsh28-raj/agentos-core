import { NavLink, Outlet } from 'react-router-dom'
import { LogOut, Moon, Sun } from 'lucide-react'
import { Logo } from '../components/common/Logo'
import { btn } from '../components/common/ui'
import { SystemStatusBar } from '../components/system/SystemStatusBar'
import { useAuth } from '../hooks/useAuth'
import { useTheme } from '../theme/useTheme'

export function AppShell() {
  const { user, logout } = useAuth()
  const { theme, toggleTheme } = useTheme()

  return (
    <div className="min-h-screen lg:h-screen flex flex-col bg-canvas text-fg">
      <header className="shrink-0 border-b border-line bg-surface/80 backdrop-blur">
        <div className="flex items-center justify-between gap-3 px-4 sm:px-6 h-14">
          <div className="flex items-center gap-4 min-w-0">
            <Logo to="/dashboard" />
            <nav className="flex items-center rounded-lg border border-line bg-canvas p-0.5" aria-label="Sections">
              {[
                { to: '/dashboard', label: 'Assistant' },
                { to: '/insights', label: 'Insights' },
              ].map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) =>
                    `rounded-md px-3 py-1 text-sm font-semibold transition-colors ${isActive ? 'bg-surface text-fg shadow-sm' : 'text-fg-muted hover:text-fg'}`
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
            <SystemStatusBar />
          </div>
          <div className="flex items-center gap-1 sm:gap-2 shrink-0">
            {user?.email && (
              <span className="hidden md:block max-w-[220px] truncate text-sm text-fg-muted" title={user.email}>
                {user.email}
              </span>
            )}
            <button
              onClick={toggleTheme}
              className={btn.icon}
              aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
              title={theme === 'dark' ? 'Light theme' : 'Dark theme'}
            >
              {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
            </button>
            <button onClick={logout} className={btn.ghost}>
              <LogOut size={16} aria-hidden="true" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </div>
      </header>
      <main className="flex-1 min-h-0 p-3 sm:p-4">
        <Outlet />
      </main>
    </div>
  )
}
