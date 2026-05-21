export default function ReadmePage() {
  return (
    <div className="hr-page" style={{ maxWidth: '960px' }}>
      <div className="hr-page-header">
        <h2>README</h2>
      </div>

      <div style={{ fontSize: '14px', lineHeight: '1.7', color: 'var(--text)' }}>

        <h3 style={{ marginTop: '32px' }}>Overview</h3>
        <p>
          <strong>Workforce HUB</strong> is a people operations, project analytics, and financial management platform.
          It connects employee data, time tracking (Toggl), contracts, and revenue to provide a complete picture of
          team allocation, project costs, and profitability.
        </p>

        <h3 style={{ marginTop: '32px' }}>Getting Started</h3>
        <ol>
          <li><strong>Employees</strong> — add employees manually or import via CSV. Fill in work email (used for Toggl matching).</li>
          <li><strong>Contracts</strong> — for each employee, create contracts with employer (from Settings → Companies), type (B2B/DPP/HPP), hourly rate, and validity period. Use "Generate Document" to create contract PDF from a markdown template.</li>
          <li><strong>Timesheets Import</strong> — fetch hours from Toggl. Select month range, click "Fetch from Toggl", then "Calculate Payrolls" to compute wages, then "Sync to DB" to save.</li>
          <li><strong>Projects Import</strong> — fetch per-project hours from Toggl. Click "Fetch from Toggl" to preview, "Sync to DB" to save weekly project hours.</li>
          <li><strong>Revenue Import</strong> — upload CSV with project revenues (columns: label, YYYY-MM, YYYY-MM, ...). Each import replaces all revenue data.</li>
          <li><strong>Project Mapping</strong> — map each Toggl project to a revenue customer, or mark as "internal" / "product" / "none".</li>
        </ol>

        <h3 style={{ marginTop: '32px' }}>Pages</h3>

        <h4 style={{ borderLeft: '3px solid var(--h-orange)', paddingLeft: '10px', marginTop: '24px' }}>People</h4>
        <table className="hr-table" style={{ fontSize: '13px' }}>
          <thead><tr><th>Page</th><th>Description</th></tr></thead>
          <tbody>
            <tr><td className="hr-td-name">Dashboard</td><td>Previous Month KPIs (hours, revenue, cost, profit, margin), Year-to-Date summary, Revenue vs Cost chart (6 months), Project Mix donut, Top 5 by Profit, Team Utilization. Employee headcount and payroll below.</td></tr>
            <tr><td className="hr-td-name">Employees</td><td>Browse, search, filter, create/edit/delete employees. CSV bulk import with duplicate detection.</td></tr>
            <tr><td className="hr-td-name">Compensation</td><td>Overview of all employees with active contract rates. Shows hourly/monthly rate per contract type.</td></tr>
            <tr><td className="hr-td-name">Contracts</td><td>Gantt chart of all contracts grouped by employee. Colors: B2B (orange), DPP (blue), HPP (green). Hover tooltip shows type, employer, dates, rate. Click on a bar navigates to employee detail with the contract highlighted. Filters: date range, employer, type, employees (checkbox dropdown). Red dashed line = today.</td></tr>
            <tr><td className="hr-td-name">Team Allocation</td><td>Bubble chart: X = weeks, Y = employees. Bubble size = hours, color = project. Shows who works on what and when.</td></tr>
            <tr><td className="hr-td-name">Team Payrolls</td><td>Pivot table of payroll amounts per employee per month.</td></tr>
          </tbody>
        </table>

        <h4 style={{ borderLeft: '3px solid var(--h-orange)', paddingLeft: '10px', marginTop: '24px' }}>Projects</h4>
        <table className="hr-table" style={{ fontSize: '13px' }}>
          <thead><tr><th>Page</th><th>Description</th></tr></thead>
          <tbody>
            <tr><td className="hr-td-name">Project Allocation</td><td>Stream graph (ThemeRiver) showing project workload distribution over time with weekly resolution. Filters: date range, projects, employees.</td></tr>
            <tr><td className="hr-td-name">Project Costs</td><td>Stream graph + pivot table of project costs (hours x rates) per week or month. Toggle between Weeks/Months view. Filters: date range, projects, employees.</td></tr>
            <tr><td className="hr-td-name">Profitability</td><td>Revenue vs Cost per customer. Stream graph (revenue above, cost below), table with Monthly/Cumulative toggle and sparklines, dual-axis bar chart (profit bars + margin % line). Includes Internal and Product cost categories.</td></tr>
          </tbody>
        </table>

        <h4 style={{ borderLeft: '3px solid var(--h-orange)', paddingLeft: '10px', marginTop: '24px' }}>Data Import (collapsible in sidebar)</h4>
        <table className="hr-table" style={{ fontSize: '13px' }}>
          <thead><tr><th>Page</th><th>Description</th></tr></thead>
          <tbody>
            <tr><td className="hr-td-name">Timesheets Import</td><td>Fetch time entries from Toggl API. 3-step workflow: Fetch → Calculate Payrolls → Sync to DB. Computes gross/net salary with CZ tax rules. Supports CSV export/import.</td></tr>
            <tr><td className="hr-td-name">Projects Import</td><td>Fetch per-project hours from Toggl. Saves weekly data (ISO week granularity) to DB. Supports CSV export/import.</td></tr>
            <tr><td className="hr-td-name">Revenue Import</td><td>Upload CSV with revenues per customer per month. Format: label, YYYY-MM columns. Replaces all existing revenue data on each import.</td></tr>
            <tr><td className="hr-td-name">Project Mapping</td><td>Map Toggl projects to revenue customers. Options: customer name, internal, product, none. Auto-matches by name on first load.</td></tr>
          </tbody>
        </table>

        <h4 style={{ borderLeft: '3px solid var(--h-orange)', paddingLeft: '10px', marginTop: '24px' }}>System</h4>
        <table className="hr-table" style={{ fontSize: '13px' }}>
          <thead><tr><th>Page</th><th>Description</th></tr></thead>
          <tbody>
            <tr><td className="hr-td-name">AI Assistant</td><td>Claude-powered chat agent with 15 tools (11 read + 4 write). Can query employees, contracts, payroll, project hours, and KPIs. Write operations (create/update/delete employee, contract) require confirmation. Knows today's date, verifies writes by re-reading DB. 20-message rolling context window.</td></tr>
            <tr><td className="hr-td-name">Chat Logs</td><td>3-level log viewer: sessions → Q&A pairs → detail. Shows tools used, errors, input/output tokens, duration. TXT export per session.</td></tr>
            <tr><td className="hr-td-name">Onboarding</td><td>Template editor with customizable sections and fields. Enhanced invite with contract details (start date, rate, position, supervisor). Generates public token-based form link for new hires. Submitted form auto-creates employee record. Forms visible on employee's Forms tab with PDF preview.</td></tr>
            <tr><td className="hr-td-name">Settings</td><td>Enable/disable AI assistant. <strong>Companies</strong> — manage employer entities (name, short code, IČO, address, contacts) used across the app. <strong>Contract Templates</strong> — markdown editor with variable substitution ({`{{JMENO}}`}, {`{{ZAMESTNAVATEL_NAZEV}}`}, etc.) for generating contract documents. Database export/import (ZIP). Anonymized DB export.</td></tr>
          </tbody>
        </table>

        <h3 style={{ marginTop: '32px' }}>How Metrics Work</h3>

        <h4 style={{ borderLeft: '3px solid var(--h-orange)', paddingLeft: '10px', marginTop: '24px' }}>Cost Calculation (Project Costs page)</h4>
        <ul>
          <li><strong>Hourly rate contracts</strong>: cost = hours &times; hourly_rate from the contract valid in that month.</li>
          <li><strong>B2B with monthly fix fee</strong>: effective rate = monthly_rate / total employee hours in that month. Cost distributed proportionally across projects.</li>
          <li><strong>Fallback</strong>: if the project's client doesn't match any employer, the system tries any contract of that employee.</li>
          <li><strong>Contract validity</strong>: the system finds the contract valid in each month (valid_from &le; month_end AND valid_to &ge; month_start). If multiple contracts with the same type + employer overlap, the one with the latest valid_from wins (deduplication).</li>
          <li><strong>Employer mapping</strong>: Toggl project &rarr; client (short code from Companies) &rarr; employer name &rarr; matching contract.</li>
        </ul>

        <h4 style={{ borderLeft: '3px solid var(--h-orange)', paddingLeft: '10px', marginTop: '24px' }}>Payroll Calculation (Calculate Payrolls)</h4>
        <p>Applies to B2B and DPP contracts only. HPP payroll is managed manually via the employee Payroll tab.</p>
        <ul>
          <li><strong>Matching</strong>: Toggl hours are matched to contracts by employee email + company (WD/LA) + contract type (B2B/DPP).</li>
          <li><strong>Hourly rate</strong>: gross = hours &times; hourly_rate.</li>
          <li><strong>DPP without rate</strong>: if the employee has DPP hours but no hourly_rate set, a flat 10,000 CZK is applied.</li>
          <li><strong>Contract validity</strong>: only contracts valid in the given month are used (valid_from &le; month_end AND valid_to &ge; month_start). Dedup: same type + employer &rarr; keep latest valid_from.</li>
          <li><strong>Payment date</strong>: automatically set to the 15th of the following month.</li>
        </ul>

        <h4 style={{ borderLeft: '3px solid var(--h-orange)', paddingLeft: '10px', marginTop: '24px' }}>CZ Tax Rules</h4>
        <ul>
          <li><strong>B2B</strong>: no deductions, gross = net (invoice-based).</li>
          <li><strong>DPP &le; 10,000 CZK</strong>: 15% withholding tax only, no SI/HI.</li>
          <li><strong>DPP &gt; 10,000 CZK</strong>: full deductions &mdash; SI employee 7.1%, SI employer 24.8%, HI employee 4.5%, HI employer 9%, tax advance 15%.</li>
          <li><strong>HPP</strong> (manual entry): SI employee 7.1%, SI employer 24.8%, HI employee 4.5%, HI employer 9%, tax advance 15%. Auto-calculated in the New Payroll form.</li>
        </ul>

        <h4 style={{ borderLeft: '3px solid var(--h-orange)', paddingLeft: '10px', marginTop: '24px' }}>Profitability</h4>
        <ul>
          <li><strong>Revenue</strong>: from imported CSV, per customer per month.</li>
          <li><strong>Cost</strong>: sum of project costs for all Toggl projects mapped to that customer (via Project Mapping).</li>
          <li><strong>Profit</strong>: Revenue - Cost.</li>
          <li><strong>Margin</strong>: Profit / Revenue x 100%.</li>
          <li><strong>Internal / Product</strong>: projects mapped as "__internal__" or "__product__" appear as cost-only categories.</li>
          <li><strong>Cumulative view</strong>: running totals from start — smooths out irregular invoicing.</li>
        </ul>

        <h4 style={{ borderLeft: '3px solid var(--h-orange)', paddingLeft: '10px', marginTop: '24px' }}>Employee Matching</h4>
        <ul>
          <li>Toggl users are matched to HR employees by <strong>email</strong> (work email first, then personal email as fallback).</li>
          <li>Unmatched Toggl users are shown but cannot generate payroll records.</li>
        </ul>

        <h3 style={{ marginTop: '32px' }}>Data Flow</h3>
        <pre style={{ background: 'var(--surface2)', padding: '16px', fontSize: '12px', overflow: 'auto', border: '1px solid var(--border)' }}>
{`Toggl Track API
    │
    ├── Timesheets Import ──→ PayrollRecords (employee card → Payroll tab)
    │       └── hours × rate = gross salary → CZ tax rules → net salary
    │
    ├── Projects Import ───→ EmployeeProjectHours (weekly, per project)
    │       ├── Employee card → Projects tab (monthly aggregation + charts)
    │       ├── Project Allocation (stream graph)
    │       ├── Team Allocation (bubble chart)
    │       └── Project Costs (hours × rate from contracts)
    │
Revenue CSV ──→ ProjectRevenue (per customer per month)
    │
Project Mapping ──→ Toggl project → Revenue customer
    │
    └── Profitability = Revenue - Cost (per customer, monthly/cumulative)`}
        </pre>

        <h3 style={{ marginTop: '32px' }}>AI Assistant</h3>
        <p>The AI Assistant is a Claude-powered chat agent that can read and write HR data through natural language.</p>
        <ul>
          <li><strong>Read tools (11)</strong>: list/search employees, get employee detail, list contracts, list payroll, salary changes, documents, project hours, dashboard KPIs, run SQL queries.</li>
          <li><strong>Write tools (4)</strong>: create/update/delete employee, create/delete contract. All writes require user confirmation before execution.</li>
          <li><strong>Safety</strong>: agent always verifies writes by re-reading from DB (never trusts chat context). Sequential writes only (one at a time). SQL as last resort.</li>
          <li><strong>Context</strong>: 20-message rolling window, dynamic date injection, 8192 max output tokens, 120s timeout.</li>
          <li><strong>Logging</strong>: every Q&A pair logged with session ID, tools used, errors, token counts, duration. Viewable in Chat Logs page.</li>
          <li><strong>Toggle</strong>: can be enabled/disabled in Settings.</li>
        </ul>

        <h3 style={{ marginTop: '32px' }}>Employee Detail</h3>
        <p>Each employee has 10 tabs:</p>
        <ul>
          <li><strong>Identification</strong> — personal data, title, birth place, photo.</li>
          <li><strong>Contact</strong> — emails, phones, permanent address, work address, Discord, emergency contact.</li>
          <li><strong>Work Assignment</strong> — department, position, manager, employment type, seniority, work location.</li>
          <li><strong>Financial &amp; Tax</strong> — bank account, tax residence, insurance, IBAN, SWIFT, ICO, EPC.</li>
          <li><strong>Contracts</strong> — list with filters (employer, type), create/edit/delete, <strong>Generate Document</strong> from markdown templates, PDF upload, date validation.</li>
          <li><strong>Payroll</strong> — records with text filters (period, company, contract, payment date), auto-calculation per CZ law.</li>
          <li><strong>Salary Changes</strong> — history with approver lookup.</li>
          <li><strong>Projects</strong> — pivot table (months x projects) + pie chart + bar chart.</li>
          <li><strong>Documents</strong> — upload, preview, delete PDFs. Linked to contracts.</li>
          <li><strong>Forms</strong> — list of submitted onboarding forms with PDF preview.</li>
        </ul>

        <h3 style={{ marginTop: '32px' }}>Tech Stack</h3>
        <ul>
          <li><strong>Backend</strong>: Python 3.12, FastAPI, SQLAlchemy (async), PostgreSQL</li>
          <li><strong>Frontend</strong>: TypeScript, React 18, Vite 5, pure SVG charts</li>
          <li><strong>AI</strong>: Claude API (claude-sonnet-4-6) with tool use</li>
          <li><strong>Storage</strong>: MinIO (object storage for documents)</li>
          <li><strong>Platform</strong>: BitSwan Automation (live-dev hot reload, secrets management, one-click deploy)</li>
          <li><strong>Time Tracking</strong>: Toggl Track API v9 with caching and quota management</li>
          <li><strong>Auth</strong>: OAuth2 / Keycloak</li>
        </ul>
      </div>
    </div>
  )
}
