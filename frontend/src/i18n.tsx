// The screens in English, हिंदी or मराठी.
//
// Pages are written in English. When another language is chosen, a translator watches the
// page and swaps each piece of English text (and placeholders, labels, tooltips) for its
// translation from /api/translate, which uses Google Cloud Translation and keeps every
// result, so each phrase is translated once. Switching back to English restores the
// originals. Anything inside translate="no" stays as it is: the voice conversation (already
// in the speaker's language), store codes, the poster.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { apiFetch, useAuth } from './auth'

export type UiLang = 'en' | 'hi' | 'mr'
export const UI_LANGS: { value: UiLang; label: string; short: string }[] = [
  { value: 'en', label: 'English', short: 'EN' },
  { value: 'hi', label: 'हिंदी', short: 'हिं' },
  { value: 'mr', label: 'मराठी', short: 'मरा' },
]
const KEY = 'kaam-ui-lang'
const ATTRS = ['placeholder', 'aria-label', 'title'] as const
const HAS_WORDS = /[A-Za-z]{2,}/
const SKIP = 'script, style, textarea, code, pre, [translate="no"], .notranslate'

/** Which screen language someone who speaks this probably wants. */
function fromSpoken(language: string | undefined): UiLang {
  return language === 'marathi' ? 'mr' : language === 'hindi' ? 'hi' : 'en'
}

// ---------------------------------------------------------------- the translator

class Translator {
  private cache = new Map<string, string>()
  private texts = new WeakMap<Text, { src: string; shown: string }>()
  private attrs = new WeakMap<Element, Record<string, { src: string; shown: string }>>()
  private touched = new Set<WeakRef<Text | Element>>()
  private queue = new Set<string>()
  private failed = new Set<string>()
  private observer: MutationObserver | null = null
  private timer: number | undefined
  private flushing = false
  readonly lang: UiLang

  constructor(lang: UiLang) {
    this.lang = lang
    try {
      const saved = JSON.parse(localStorage.getItem(`kaam-tr2-${lang}`) ?? '{}') as Record<string, string>
      for (const [k, v] of Object.entries(saved)) this.cache.set(k, v)
    } catch {
      /* a broken cache is just empty */
    }
  }

  start() {
    this.scan()
    this.observer = new MutationObserver(() => this.schedule())
    this.observer.observe(document.body, {
      subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: [...ATTRS],
    })
  }

  stop() {
    this.observer?.disconnect()
    window.clearTimeout(this.timer)
    for (const ref of this.touched) {
      const node = ref.deref()
      if (!node) continue
      if (node instanceof Text) {
        const e = this.texts.get(node)
        if (e && node.nodeValue === e.shown) node.nodeValue = e.src
      } else {
        for (const [name, e] of Object.entries(this.attrs.get(node) ?? {})) {
          if (node.getAttribute(name) === e.shown) node.setAttribute(name, e.src)
        }
      }
    }
    this.touched.clear()
  }

  private schedule() {
    window.clearTimeout(this.timer)
    this.timer = window.setTimeout(() => this.scan(), 40)
  }

  /** Swap what we know; queue what we don't. */
  private scan() {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    for (let n = walker.nextNode(); n; n = walker.nextNode()) this.text(n as Text)
    for (const el of document.body.querySelectorAll(ATTRS.map((a) => `[${a}]`).join(','))) this.attributes(el)
    if (this.queue.size) void this.flush()
  }

  private skip(el: Element | null): boolean {
    return !el || !!el.closest(SKIP)
  }

  private lookup(src: string): string | null {
    const key = src.trim()
    if (!HAS_WORDS.test(key) || key.length > 600) return null
    const hit = this.cache.get(key)
    if (hit !== undefined) return src.replace(key, hit)
    if (!this.failed.has(key)) this.queue.add(key)
    return null
  }

  private text(node: Text) {
    if (this.skip(node.parentElement)) return
    const value = node.nodeValue ?? ''
    let e = this.texts.get(node)
    if (!e || value !== e.shown) {
      e = { src: value, shown: value } // new text, or React changed it: that's the new English
      this.texts.set(node, e)
    }
    const out = this.lookup(e.src)
    if (out !== null && out !== value) {
      e.shown = out
      node.nodeValue = out
      this.touched.add(new WeakRef(node))
    }
  }

  private attributes(el: Element) {
    if (this.skip(el)) return
    const map = this.attrs.get(el) ?? {}
    for (const name of ATTRS) {
      const value = el.getAttribute(name)
      if (value === null) continue
      let e = map[name]
      if (!e || value !== e.shown) e = map[name] = { src: value, shown: value }
      const out = this.lookup(e.src)
      if (out !== null && out !== value) {
        e.shown = out
        el.setAttribute(name, out)
        this.touched.add(new WeakRef(el))
      }
    }
    this.attrs.set(el, map)
  }

  private async flush() {
    if (this.flushing) return
    this.flushing = true
    try {
      while (this.queue.size) {
        const batch = [...this.queue].slice(0, 100)
        batch.forEach((t) => this.queue.delete(t))
        const r = await apiFetch('/api/translate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ lang: this.lang, texts: batch }),
        }).catch(() => null)
        const data = r?.ok ? ((await r.json()) as { translations: (string | null)[] }) : null
        batch.forEach((src, i) => {
          const t = data?.translations[i]
          if (t) this.cache.set(src, t)
          else this.failed.add(src) // shown in English rather than asked for again and again
        })
      }
      this.save()
      this.scan()
    } finally {
      this.flushing = false
    }
  }

  private save() {
    const entries = [...this.cache.entries()].slice(-3000)
    try {
      localStorage.setItem(`kaam-tr2-${this.lang}`, JSON.stringify(Object.fromEntries(entries)))
    } catch {
      /* storage full: the server still has them */
    }
  }
}

// ---------------------------------------------------------------- language choice

interface LangState {
  lang: UiLang
  setLang: (l: UiLang) => void
}
const LangContext = createContext<LangState>({ lang: 'en', setLang: () => {} })
export const useUiLang = () => useContext(LangContext)

export function LanguageProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const [chosen, setChosen] = useState<UiLang | null>(() => localStorage.getItem(KEY) as UiLang | null)
  // Until someone picks, the screens follow the language they speak.
  const lang: UiLang = chosen ?? fromSpoken(user?.language)

  const setLang = useCallback((l: UiLang) => {
    localStorage.setItem(KEY, l)
    setChosen(l)
  }, [])

  useEffect(() => {
    document.documentElement.lang = lang === 'en' ? 'en-IN' : lang
    if (lang === 'en') return
    const t = new Translator(lang)
    t.start()
    return () => t.stop()
  }, [lang])

  const value = useMemo(() => ({ lang, setLang }), [lang, setLang])
  return <LangContext.Provider value={value}>{children}</LangContext.Provider>
}

/** EN / हिं / मरा: a small switch for the top bar and the sign-in pages. */
export function LanguageSwitch({ className = '' }: { className?: string }) {
  const { lang, setLang } = useUiLang()
  return (
    <div translate="no" role="group" aria-label="Screen language" className={`flex rounded-full bg-paper p-0.5 text-[14px] shadow-[0_1px_0_rgb(28_36_51/0.15)] ${className}`}>
      {UI_LANGS.map((l) => (
        <button
          key={l.value}
          onClick={() => setLang(l.value)}
          aria-pressed={lang === l.value}
          title={l.label}
          lang={l.value === 'en' ? 'en' : l.value}
          className={`rounded-full px-2.5 py-1 font-semibold ${lang === l.value ? 'bg-ink text-paper' : 'text-ink-soft hover:text-ink'}`}
        >
          {l.short}
        </button>
      ))}
    </div>
  )
}
