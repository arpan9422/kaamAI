// A tiny history-based router: /login, /employee/:page, /manager/:page.
import { useEffect, useState, type MouseEvent, type ReactNode } from 'react'

const CHANGE = 'kaam-navigate'

export function navigate(to: string, replace = false): void {
  if (to === location.pathname + location.search) return
  history[replace ? 'replaceState' : 'pushState'](null, '', to)
  window.dispatchEvent(new Event(CHANGE))
  window.scrollTo(0, 0)
}

export function usePath(): string {
  const [path, setPath] = useState(location.pathname)
  useEffect(() => {
    const update = () => setPath(location.pathname)
    window.addEventListener('popstate', update)
    window.addEventListener(CHANGE, update)
    return () => {
      window.removeEventListener('popstate', update)
      window.removeEventListener(CHANGE, update)
    }
  }, [])
  return path
}

/** /employee/stock -> ['employee', 'stock'] */
export function segments(path: string): string[] {
  return path.split('/').filter(Boolean)
}

export function Link(props: { to: string; className?: string; children: ReactNode; current?: boolean; onClick?: () => void }) {
  const { to, className, children, current } = props
  const onClick = (e: MouseEvent<HTMLAnchorElement>) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return // let the browser open a new tab
    e.preventDefault()
    props.onClick?.()
    navigate(to)
  }
  return (
    <a href={to} onClick={onClick} className={className} aria-current={current ? 'page' : undefined}>
      {children}
    </a>
  )
}
