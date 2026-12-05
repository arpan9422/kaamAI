// Light or dark screens. "Auto" follows the phone or laptop setting; a choice is kept on
// this device. The colours themselves are CSS variables in index.css ([data-theme]).
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export type ThemeChoice = 'auto' | 'light' | 'dark'
const KEY = 'kaam-theme'
const query = () => window.matchMedia('(prefers-color-scheme: dark)')

function resolve(choice: ThemeChoice): 'light' | 'dark' {
  return choice === 'auto' ? (query().matches ? 'dark' : 'light') : choice
}

const ThemeContext = createContext<{ choice: ThemeChoice; theme: 'light' | 'dark'; setChoice: (c: ThemeChoice) => void }>({
  choice: 'auto',
  theme: 'light',
  setChoice: () => {},
})
export const useTheme = () => useContext(ThemeContext)

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [choice, setChoiceState] = useState<ThemeChoice>(() => {
    const saved = localStorage.getItem(KEY)
    return saved === 'light' || saved === 'dark' ? saved : 'auto'
  })
  const [theme, setTheme] = useState(() => resolve(choice))

  useEffect(() => {
    const apply = () => {
      const t = resolve(choice)
      setTheme(t)
      document.documentElement.dataset.theme = t
    }
    apply()
    if (choice !== 'auto') return
    const q = query()
    q.addEventListener('change', apply)
    return () => q.removeEventListener('change', apply)
  }, [choice])

  const setChoice = useCallback((c: ThemeChoice) => {
    if (c === 'auto') localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, c)
    setChoiceState(c)
  }, [])

  const value = useMemo(() => ({ choice, theme, setChoice }), [choice, theme, setChoice])
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

const ICONS: Record<ThemeChoice, ReactNode> = {
  light: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
    </>
  ),
  dark: <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" />,
  auto: (
    <>
      <rect x="3" y="4" width="18" height="12" rx="2" />
      <path d="M8 20h8M12 16v4" />
    </>
  ),
}
const LABELS: Record<ThemeChoice, string> = { light: 'Light', dark: 'Dark', auto: 'Same as this device' }

/** Sun / moon / screen: a small switch beside the language switch. */
export function ThemeSwitch({ className = '' }: { className?: string }) {
  const { choice, setChoice } = useTheme()
  return (
    <div role="group" aria-label="Light or dark screen" className={`flex rounded-full bg-paper p-0.5 shadow-[0_1px_0_rgb(28_36_51/0.15)] ${className}`}>
      {(['light', 'dark', 'auto'] as ThemeChoice[]).map((c) => (
        <button
          key={c}
          onClick={() => setChoice(c)}
          aria-pressed={choice === c}
          title={LABELS[c]}
          aria-label={LABELS[c]}
          className={`grid size-7 place-items-center rounded-full ${choice === c ? 'bg-ink text-paper' : 'text-ink-soft hover:text-ink'}`}
        >
          <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
            {ICONS[c]}
          </svg>
        </button>
      ))}
    </div>
  )
}
