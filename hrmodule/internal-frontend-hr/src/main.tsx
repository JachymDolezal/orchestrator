import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import HRLayout from './hr/HRLayout'
import HRDashboard from './hr/HRDashboard'
import EmployeeList from './hr/EmployeeList'
import EmployeeDetail from './hr/EmployeeDetail'
import NewEmployee from './hr/NewEmployee'
import Compensation from './hr/Compensation'
import Settings from './hr/Settings'
import TogglSync from './hr/TogglSync'
import TogglProjects from './hr/TogglProjects'
import ResourceAllocation from './hr/ResourceAllocation'
import TeamAllocation from './hr/TeamAllocation'
import TeamPayrolls from './hr/TeamPayrolls'
import ProjectCost from './hr/ProjectCost'
import ProjectRevenueImport from './hr/ProjectRevenueImport'
import ProjectMappingPage from './hr/ProjectMappingPage'
import ProjectProfitability from './hr/ProjectProfitability'
import ContractTimeline from './hr/ContractTimeline'
import ReadmePage from './hr/ReadmePage'
import OnboardingPage from './hr/OnboardingPage'
import AiChatPage from './hr/AiChatPage'
import ChatLogsPage from './hr/ChatLogsPage'
import './i18n'
import './index.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/hr" element={<HRLayout />}>
          <Route index element={<HRDashboard />} />
          <Route path="employees" element={<EmployeeList />} />
          <Route path="employee/:id" element={<EmployeeDetail />} />
          <Route path="compensation" element={<Compensation />} />
          <Route path="new" element={<NewEmployee />} />
          <Route path="toggl" element={<TogglSync />} />
          <Route path="projects" element={<TogglProjects />} />
          <Route path="resource-allocation" element={<ResourceAllocation />} />
          <Route path="project-costs" element={<ProjectCost />} />
          <Route path="project-revenue" element={<ProjectRevenueImport />} />
          <Route path="project-mapping" element={<ProjectMappingPage />} />
          <Route path="profitability" element={<ProjectProfitability />} />
          <Route path="contract-timeline" element={<ContractTimeline />} />
          <Route path="team-allocation" element={<TeamAllocation />} />
          <Route path="team-payrolls" element={<TeamPayrolls />} />
          <Route path="onboarding" element={<OnboardingPage />} />
          <Route path="ai" element={<AiChatPage />} />
          <Route path="chat-logs" element={<ChatLogsPage />} />
          <Route path="readme" element={<ReadmePage />} />
          <Route path="settings" element={<Settings />} />
        </Route>
        <Route path="*" element={<Navigate to="/hr" replace />} />
      </Routes>
    </BrowserRouter>
  </StrictMode>,
)
