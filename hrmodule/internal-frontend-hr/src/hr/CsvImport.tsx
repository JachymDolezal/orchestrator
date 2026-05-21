import { useState, useRef } from 'react'
import { backend } from '../api'

interface ImportRowError {
  row: number
  field: string
  message: string
}

interface ImportResult {
  imported: number
  errors: ImportRowError[]
}

export default function CsvImport({ onDone }: { onDone: () => void }) {
  const [uploading, setUploading] = useState(false)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [error, setError] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return

    setUploading(true)
    setError('')
    setResult(null)

    try {
      const data = await backend.uploadFile<ImportResult>('/hr/import-csv', file)
      setResult(data)
      if (data.imported > 0) {
        onDone()
      }
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  return (
    <div className="hr-csv-import">
      <div className="hr-csv-upload-row">
        <label className="hr-btn" style={{ cursor: 'pointer' }}>
          <input
            ref={fileRef}
            type="file"
            accept=".csv"
            onChange={handleUpload}
            disabled={uploading}
            style={{ display: 'none' }}
          />
          {uploading ? 'Importing...' : 'Import from CSV'}
        </label>
        <span className="hr-hint">CSV with header row, comma or semicolon delimiter</span>
      </div>

      {error && (
        <div className="hr-errors" style={{ marginTop: '12px' }}>
          <p>{error}</p>
        </div>
      )}

      {result && result.imported > 0 && (
        <div className="hr-import-success" style={{ marginTop: '12px' }}>
          Imported {result.imported} employees.
        </div>
      )}

      {result && result.errors.length > 0 && (
        <div style={{ marginTop: '12px' }}>
          <div className="hr-errors">
            <p>Import failed — errors found:</p>
          </div>
          <div className="hr-table-wrap" style={{ marginTop: '8px' }}>
            <table className="hr-table">
              <thead>
                <tr>
                  <th>Row</th>
                  <th>Field</th>
                  <th>Error</th>
                </tr>
              </thead>
              <tbody>
                {result.errors.map((err, i) => (
                  <tr key={i}>
                    <td>{err.row}</td>
                    <td><code>{err.field}</code></td>
                    <td>{err.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
