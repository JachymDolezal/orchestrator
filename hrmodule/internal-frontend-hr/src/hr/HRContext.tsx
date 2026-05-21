import { createContext, useContext, useState, type ReactNode } from 'react'
import type { HRRole } from './types'

interface HRContextValue {
  role: HRRole
  setRole: (role: HRRole) => void
  currentEmployeeId: string
  aiEnabled: boolean
  setAiEnabled: (v: boolean) => void
}

const HRContext = createContext<HRContextValue>({
  role: 'hr_admin',
  setRole: () => {},
  currentEmployeeId: 'e1',
  aiEnabled: false,
  setAiEnabled: () => {},
})

export function HRProvider({ children }: { children: ReactNode }) {
  const [role, setRole] = useState<HRRole>('hr_admin')
  const [aiEnabled, setAiEnabledState] = useState(() => localStorage.getItem('ai-enabled') === 'true')
  const currentEmployeeId = 'e1'

  const setAiEnabled = (v: boolean) => {
    setAiEnabledState(v)
    localStorage.setItem('ai-enabled', v ? 'true' : 'false')
  }

  return (
    <HRContext.Provider value={{ role, setRole, currentEmployeeId, aiEnabled, setAiEnabled }}>
      {children}
    </HRContext.Provider>
  )
}

export function useHR() {
  return useContext(HRContext)
}

export function RoleSwitcher() {
  const { role, setRole } = useHR()

  return (
    <div className="hr-role-switcher">
      <span className="hr-role-label">Role:</span>
      <div className="hr-role-buttons">
        <button
          className={`hr-role-btn ${role === 'hr_admin' ? 'active' : ''}`}
          onClick={() => setRole('hr_admin')}
        >
          Admin
        </button>
        <button
          className={`hr-role-btn ${role === 'employee' ? 'active' : ''}`}
          onClick={() => setRole('employee')}
        >
          Employee
        </button>
      </div>
    </div>
  )
}
