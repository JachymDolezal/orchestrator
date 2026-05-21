import { useState, useEffect } from 'react'
import { Outlet, useNavigate, useLocation } from 'react-router-dom'
import { HRProvider, RoleSwitcher, useHR } from './HRContext'
import './hr.css'

function AiLink({ isActive, navigate }: { isActive: (p: string) => boolean; navigate: (p: string) => void }) {
  const { aiEnabled } = useHR()
  if (!aiEnabled) return null
  return (
    <button
      className={`hr-sidebar-link ${isActive('/hr/ai') ? 'active' : ''}`}
      onClick={() => navigate('/hr/ai')}
    >
      AI Assistant
    </button>
  )
}

function useTheme() {
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    const stored = localStorage.getItem('hr-theme')
    if (stored === 'light' || stored === 'dark') return stored
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  })

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    localStorage.setItem('hr-theme', theme)
  }, [theme])

  const toggle = () => setTheme(t => t === 'dark' ? 'light' : 'dark')
  return { theme, toggle }
}

export default function HRLayout() {
  const navigate = useNavigate()
  const location = useLocation()
  const { theme, toggle } = useTheme()

  const [importOpen, setImportOpen] = useState(() => {
    // Auto-open if user is on an import page
    return ['/hr/toggl', '/hr/projects', '/hr/project-revenue', '/hr/project-mapping'].some(p => location.pathname.startsWith(p))
  })

  const isActive = (path: string) => {
    if (path === '/hr') return location.pathname === '/hr'
    return location.pathname.startsWith(path)
  }

  return (
    <HRProvider>
      <div className="hr-layout">
        <aside className="hr-sidebar">
          <h1 className="hr-logo" onClick={() => navigate('/hr')}>Workforce HUB</h1>

          <nav className="hr-sidebar-nav">
            <button
              className={`hr-sidebar-link ${isActive('/hr') && !isActive('/hr/') ? 'active' : ''}`}
              onClick={() => navigate('/hr')}
            >
              Dashboard
            </button>
            <AiLink isActive={isActive} navigate={navigate} />

            <div className="hr-sidebar-divider" />

            <button
              className={`hr-sidebar-link ${isActive('/hr/onboarding') ? 'active' : ''}`}
              onClick={() => navigate('/hr/onboarding')}
            >
              Onboarding
            </button>
            <button
              className={`hr-sidebar-link ${isActive('/hr/employee') || isActive('/hr/employees') || location.pathname === '/hr/new' ? 'active' : ''}`}
              onClick={() => navigate('/hr/employees')}
            >
              Employees
            </button>
            <button
              className={`hr-sidebar-link ${isActive('/hr/compensation') ? 'active' : ''}`}
              onClick={() => navigate('/hr/compensation')}
            >
              Compensation
            </button>
            <button
              className={`hr-sidebar-link ${isActive('/hr/contract-timeline') ? 'active' : ''}`}
              onClick={() => navigate('/hr/contract-timeline')}
            >
              Contracts
            </button>
            <div className="hr-sidebar-divider" />
            <button
              className={`hr-sidebar-link ${isActive('/hr/team-allocation') ? 'active' : ''}`}
              onClick={() => navigate('/hr/team-allocation')}
            >
              Team Allocation
            </button>
            <button
              className={`hr-sidebar-link ${isActive('/hr/team-payrolls') ? 'active' : ''}`}
              onClick={() => navigate('/hr/team-payrolls')}
            >
              Team Payrolls
            </button>

            <div className="hr-sidebar-divider" />

            <button
              className={`hr-sidebar-link ${isActive('/hr/resource-allocation') ? 'active' : ''}`}
              onClick={() => navigate('/hr/resource-allocation')}
            >
              Project Allocation
            </button>
            <button
              className={`hr-sidebar-link ${isActive('/hr/project-costs') ? 'active' : ''}`}
              onClick={() => navigate('/hr/project-costs')}
            >
              Project Costs
            </button>
            <button
              className={`hr-sidebar-link ${isActive('/hr/profitability') ? 'active' : ''}`}
              onClick={() => navigate('/hr/profitability')}
            >
              Profitability
            </button>

            <div className="hr-sidebar-divider" />

            <button
              className="hr-sidebar-folder"
              onClick={() => setImportOpen(o => !o)}
            >
              <span className="hr-folder-arrow">{importOpen ? '▾' : '▸'}</span>
              Data Import
            </button>
            {importOpen && (
              <>
                <button
                  className={`hr-sidebar-link hr-sidebar-child ${isActive('/hr/toggl') ? 'active' : ''}`}
                  onClick={() => navigate('/hr/toggl')}
                >
                  Timesheets
                </button>
                <button
                  className={`hr-sidebar-link hr-sidebar-child ${isActive('/hr/projects') ? 'active' : ''}`}
                  onClick={() => navigate('/hr/projects')}
                >
                  Projects
                </button>
                <button
                  className={`hr-sidebar-link hr-sidebar-child ${isActive('/hr/project-revenue') ? 'active' : ''}`}
                  onClick={() => navigate('/hr/project-revenue')}
                >
                  Revenue
                </button>
                <button
                  className={`hr-sidebar-link hr-sidebar-child ${isActive('/hr/project-mapping') ? 'active' : ''}`}
                  onClick={() => navigate('/hr/project-mapping')}
                >
                  Project Mapping
                </button>
                <button
                  className={`hr-sidebar-link hr-sidebar-child ${isActive('/hr/chat-logs') ? 'active' : ''}`}
                  onClick={() => navigate('/hr/chat-logs')}
                >
                  Chat Logs
                </button>
              </>
            )}

            <div className="hr-sidebar-divider" />

            <button
              className={`hr-sidebar-link ${isActive('/hr/readme') ? 'active' : ''}`}
              onClick={() => navigate('/hr/readme')}
            >
              README
            </button>
            <button
              className={`hr-sidebar-link ${isActive('/hr/settings') ? 'active' : ''}`}
              onClick={() => navigate('/hr/settings')}
            >
              Settings
            </button>
          </nav>

          <div className="hr-sidebar-bottom">
            <RoleSwitcher />
            <div className="hr-theme-toggle">
              <button
                className={`hr-theme-btn ${theme === 'light' ? 'active' : ''}`}
                onClick={() => theme !== 'light' && toggle()}
              >
                Light
              </button>
              <button
                className={`hr-theme-btn ${theme === 'dark' ? 'active' : ''}`}
                onClick={() => theme !== 'dark' && toggle()}
              >
                Dark
              </button>
            </div>
          </div>
        </aside>
        <main className="hr-main">
          <Outlet />
        </main>
      </div>
    </HRProvider>
  )
}
