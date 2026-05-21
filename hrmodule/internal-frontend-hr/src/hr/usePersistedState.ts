import { useState, useEffect } from 'react'

export function usePersistedState<T>(key: string, initial: T): [T, React.Dispatch<React.SetStateAction<T>>] {
  const [value, setValue] = useState<T>(() => {
    try {
      const stored = sessionStorage.getItem(key)
      if (stored !== null) return JSON.parse(stored)
    } catch { /* ignore */ }
    return initial
  })

  useEffect(() => {
    sessionStorage.setItem(key, JSON.stringify(value))
  }, [key, value])

  return [value, setValue]
}

export function usePersistedSet(key: string): [Set<string>, React.Dispatch<React.SetStateAction<Set<string>>>] {
  const [value, setValue] = useState<Set<string>>(() => {
    try {
      const stored = sessionStorage.getItem(key)
      if (stored !== null) return new Set(JSON.parse(stored))
    } catch { /* ignore */ }
    return new Set()
  })

  useEffect(() => {
    sessionStorage.setItem(key, JSON.stringify([...value]))
  }, [key, value])

  return [value, setValue]
}
