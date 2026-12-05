// The public homepage at / for people who aren't signed in. Built from the app's own
// materials: concrete floor, carton-navy print, safety tape, challan paper and the office
// rubber stamp. The hero is the worker's phone in front of the manager's laptop, with the
// dispatch playing through once; things sit at different depths and drift as you scroll.
// With reduced motion, the dispatch shows finished and nothing drifts.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { DeskDemo } from './DeskDemo'
import { LanguageSwitch } from './i18n'
import { Link } from './router'
import { ThemeSwitch } from './theme'
import { Stamp } from './ui'

const cta =
  'inline-flex items-center justify-center rounded-lg px-6 py-3.5 text-[18px] font-semibold focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard'
const primary = `${cta} bg-hazard text-on-hazard hover:bg-hazard-deep`
const secondary = `${cta} border-2 border-ink/25 text-ink hover:border-ink`

export default function Home() {
  useEffect(() => {
    document.title = 'KaamAI · Run your warehouse by voice'
  }, [])
  useParallax()
  return (
    <div className="min-h-dvh overflow-x-clip">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-paper focus:px-3 focus:py-2">
        Skip to content
      </a>
      <Header />
      <main id="main">
        <Hero />
        <PhotoBand />
        <FloorWords words={['DISPATCH', 'STOCK AAYA', 'PAYMENT MILA', 'HAAN']} speed={0.45} />
        <OneShipment />
        <Guardrails />
        <GeminiWorks />
        <FloorWords words={['DEKH KE GINO', 'KYA MANGWANA HAI', 'AAJ KA PROFIT']} speed={-0.4} />
        <TheDesk />
        <ManyStores />
        <Measured />
        <Closing />
      </main>
      <footer className="border-t border-ink/10 px-5 py-8 text-[15px] text-ink-soft sm:px-8">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3">
          <span>
            <span translate="no" className="font-stencil text-[22px] text-ink">KaamAI</span> · voice operations for Indian warehouses and wholesalers
          </span>
          <span>
            Built on Gemini Live, Gemini vision and Google Cloud · Photos by{' '}
            <a className="underline underline-offset-2 hover:text-ink" href="https://unsplash.com/@ajiths10?utm_source=kaamai&utm_medium=referral" target="_blank" rel="noreferrer">AJITH S</a>{' '}
            on <a className="underline underline-offset-2 hover:text-ink" href="https://unsplash.com/?utm_source=kaamai&utm_medium=referral" target="_blank" rel="noreferrer">Unsplash</a>
          </span>
        </div>
      </footer>
    </div>
  )
}

function Header() {
  return (
    <header className="sticky top-0 z-30 bg-floor/90 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-5 py-3 sm:px-8">
        <span translate="no" className="font-stencil text-[30px] leading-none tracking-wide sm:text-[34px]">KaamAI</span>
        <nav aria-label="Account" className="flex items-center gap-2 sm:gap-3">
          <LanguageSwitch className="hidden sm:flex" />
          <ThemeSwitch className="hidden sm:flex" />
          <Link to="/login" className="whitespace-nowrap rounded-lg px-3 py-2 text-[17px] font-semibold hover:bg-ink/5 focus-visible:outline-4 focus-visible:outline-hazard">
            Sign in
          </Link>
          <Link to="/start" className="whitespace-nowrap rounded-lg bg-ink px-4 py-2 text-[17px] font-semibold text-paper focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard">
            <span className="sm:hidden">Start a store</span>
            <span className="hidden sm:inline">Start your store</span>
          </Link>
        </nav>
      </div>
      <div className="hazard-tape h-1.5" aria-hidden />
    </header>
  )
}

// ---------------------------------------------------------------- hero

function Hero() {
  return (
    <section aria-labelledby="hero-title" className="relative overflow-x-clip px-5 pt-10 pb-10 sm:px-8 lg:pt-14 lg:pb-16">
      {/* Floor marking behind everything, drifting slower than the page. */}
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-24">
        <div data-speed="0.25" className="font-stencil text-[38vw] leading-none tracking-tight text-transparent opacity-[0.07] [-webkit-text-stroke:3px_var(--color-ink)] lg:text-[26vw]">
          BOLO
        </div>
      </div>
      <div className="relative mx-auto grid max-w-6xl items-center gap-10 lg:grid-cols-[1.05fr_1fr]">
        <div>
          <h1 id="hero-title" className="font-stencil text-[64px] leading-[0.92] tracking-wide sm:text-[92px] lg:text-[100px]">
            Bolo, aur kaam ho jaye.
          </h1>
          <p className="mt-6 max-w-xl text-[21px] leading-snug text-ink-soft sm:text-[23px]">
            Your loading dock runs by voice. Workers speak Hindi, Marathi or Hinglish over the forklifts; KaamAI dispatches,
            receives and collects, and reads every change back. Nothing is saved until someone says <b className="text-ink">haan</b>.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/start" className={primary}>Start your store</Link>
            <Link to="/login" className={secondary}>Sign in</Link>
          </div>
          <div className="mt-6 flex items-center gap-3 sm:hidden">
            <LanguageSwitch />
            <ThemeSwitch />
          </div>
        </div>
        <HeroDevices />
      </div>
    </section>
  )
}

/** The worker's phone in front, the manager's laptop behind it, and a few loose slips
 *  floating at different depths. */
function HeroDevices() {
  return (
    <figure aria-label="Example: a dispatch by voice on the floor phone, seen live on the manager's desk" className="relative mx-auto h-[650px] w-full max-w-[340px] sm:max-w-[520px]">
      <div aria-hidden className="absolute top-10 left-36 hidden w-[560px] sm:block lg:left-40">
        <div data-speed="0.1">
          <Laptop>
            <DeskMini />
          </Laptop>
        </div>
      </div>
      <div className="absolute top-0 left-1/2 -translate-x-1/2 sm:left-0 sm:translate-x-0">
        <div data-speed="-0.05">
          <Phone>
            <CallVideo />
          </Phone>
        </div>
      </div>
      <Floating className="-top-6 hidden sm:left-[340px] sm:block" speed={0.12}>
        <span className="rounded-full bg-ink px-3.5 py-1.5 text-[15px] font-semibold text-paper" translate="no">हिंदी · मराठी · Hinglish</span>
      </Floating>
      <Floating className="top-[360px] hidden sm:left-[270px] sm:block" speed={-0.18}>
        <span className="flex items-center gap-2 rounded-lg bg-paper px-3 py-2 text-[15px] shadow-[0_10px_24px_-12px_rgb(0_0_0/0.45)]">
          <span className="size-2 rounded-full bg-go" /> Desk sees it in under a second
        </span>
      </Floating>
      <Floating className="bottom-16 -left-2 sm:-left-8" speed={0.3}>
        <span className="block rotate-[-6deg] rounded-md bg-paper px-3 py-2 shadow-[0_10px_24px_-12px_rgb(0_0_0/0.45)]">
          <Stamp text="HOLD" tone="hold" animate={false} />
          <span className="mt-1 block text-[13px] text-ink-soft">Duplicate caught</span>
        </span>
      </Floating>
      <figcaption className="sr-only">
        A real recorded call: Ramesh asks for 40 cartons and corrects himself to 45; Gemini reads the dispatch back, he says haan
        and it is stamped dispatched. When he asks for the same dispatch again, it is held as a duplicate.
      </figcaption>
    </figure>
  )
}

function Floating(props: { className: string; speed: number; children: ReactNode }) {
  return (
    <div aria-hidden className={`absolute z-10 ${props.className}`}>
      <div data-speed={props.speed}>{props.children}</div>
    </div>
  )
}

function Phone({ children }: { children: ReactNode }) {
  return (
    <div className="w-[300px] rounded-[46px] bg-[#0e1218] p-[10px] shadow-[0_40px_70px_-25px_rgb(0_0_0/0.55)] ring-1 ring-white/10">
      <div className="relative h-[600px] overflow-hidden rounded-[36px] bg-floor">
        <div aria-hidden className="absolute top-2.5 left-1/2 z-10 h-[22px] w-24 -translate-x-1/2 rounded-full bg-[#0e1218]" />
        {children}
      </div>
    </div>
  )
}

function Laptop({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <div className={className}>
      <div className="rounded-t-[18px] bg-[#0e1218] p-2.5 pb-3 shadow-[0_40px_70px_-30px_rgb(0_0_0/0.5)] ring-1 ring-white/10">
        <div className="overflow-hidden rounded-md bg-floor">{children}</div>
      </div>
      <div className="relative -mx-[6%] h-3.5 rounded-b-2xl bg-gradient-to-b from-[#cfd3d8] to-[#878e98]">
        <span className="absolute top-0 left-1/2 h-1.5 w-24 -translate-x-1/2 rounded-b-md bg-[#a8aeb6]" />
      </div>
    </div>
  )
}

function DeskMini() {
  return (
    <div className="grid h-[330px] grid-cols-[110px_1fr] text-[11px]">
      <div className="border-r border-ink/10 bg-paper p-3">
        <span translate="no" className="font-stencil text-[16px]">KaamAI</span>
        <ul className="mt-3 space-y-1">
          {['Overview', 'Money', 'Stock', 'Reorder', 'From paper', 'Insights', 'Team'].map((p, i) => (
            <li key={p} className={`rounded px-2 py-1 ${i === 0 ? 'bg-floor font-semibold' : 'text-ink-soft'}`}>{p}</li>
          ))}
        </ul>
      </div>
      <div className="p-3">
        <div className="grid grid-cols-3 gap-2">
          {[['12', 'shipments'], ['Rs 1.8 L', 'dispatched'], ['3', 'stopped']].map(([v, l]) => (
            <div key={l} className="rounded bg-paper p-2">
              <p className="text-[15px] font-semibold">{v}</p>
              <p className="text-ink-soft">{l}</p>
            </div>
          ))}
        </div>
        <div className="mt-2 rounded border-l-4 border-hazard bg-paper p-2">
          <p className="font-semibold">Waiting for you</p>
          <p className="text-ink-soft">Rs 61,500 to Nashik, above the limit</p>
          <div className="mt-1.5 flex gap-1.5">
            <span className="rounded bg-go px-2 py-0.5 font-semibold text-paper">Approve</span>
            <span className="rounded border border-ink/20 px-2 py-0.5">Reject</span>
          </div>
        </div>
        <div className="mt-2 flex h-20 items-end gap-1 rounded bg-paper p-2">
          {[5, 7, 4, 8, 6, 9, 7, 10, 8, 11, 9, 12].map((h, i) => (
            <span key={i} className="flex-1 rounded-t-sm bg-go" style={{ height: `${h * 7}%` }} />
          ))}
        </div>
        <ul className="mt-2 space-y-1">
          {['Ramesh dispatched 45 cartons', 'Sunita: 20 bag Toor Dal in'].map((t) => (
            <li key={t} className="flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-go" />{t}</li>
          ))}
        </ul>
      </div>
    </div>
  )
}

/** A real call recorded against the app (media/floor-demo), playing on the phone. Muted
 *  until someone taps Sound; then it starts again from the top so the whole call is heard.
 *  Falls back to the drawn version if the video can't play. */
function CallVideo() {
  const ref = useRef<HTMLVideoElement>(null)
  const [failed, setFailed] = useState(false)
  const [sound, setSound] = useState(false)
  const [playing, setPlaying] = useState(false)
  const reduced = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (failed) return <ChallanDemo />
  const toggle = () => {
    const v = ref.current
    if (!v) return
    if (!sound || v.paused) {
      v.muted = false
      v.currentTime = 0
      void v.play()
      setSound(true)
    } else {
      v.muted = true
      setSound(false)
    }
  }
  return (
    <div className="relative size-full bg-[#e2e4e3]">
      <video
        ref={ref}
        className="size-full object-contain"
        src="/home/floor-call.mp4"
        poster="/home/floor-call.webp"
        autoPlay={!reduced}
        muted
        loop
        playsInline
        preload={reduced ? 'none' : 'auto'}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onError={() => setFailed(true)}
        aria-label="Recorded call on the floor phone"
      />
      <button
        type="button"
        onClick={toggle}
        aria-pressed={sound && playing}
        className="absolute right-3 bottom-5 flex items-center gap-1.5 rounded-full bg-[#1c2433] px-3 py-1.5 text-[13px] font-semibold text-[#fcfbf8] shadow-md hover:bg-black"
      >
        <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="M4 9v6h4l5 4V5L8 9H4z" />
          {sound && playing ? <path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11" /> : <path d="M16 9l5 6M21 9l-5 6" />}
        </svg>
        {sound && playing ? 'Mute' : !playing && reduced ? 'Play' : 'Sound'}
      </button>
    </div>
  )
}

const STEPS = 4

/** The floor screen inside the phone: the dispatch plays through once. */
function ChallanDemo() {
  const reduced = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const [step, setStep] = useState(reduced ? STEPS : 0)
  useEffect(() => {
    if (reduced) return
    const timers = [900, 2400, 3900, 4800].map((ms, i) => window.setTimeout(() => setStep(i + 1), ms))
    return () => timers.forEach(clearTimeout)
  }, [reduced])
  const show = (n: number) => `transition-all duration-500 ${step >= n ? 'opacity-100 translate-y-0' : 'opacity-0 translate-y-2'}`

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-end justify-between px-4 pt-10 pb-2">
        <span translate="no" className="font-stencil text-[22px] leading-none">KaamAI</span>
        <span className="flex items-center gap-1.5 text-[12px] text-ink-soft">
          <span className={`size-1.5 rounded-full bg-go ${step < STEPS ? 'waiting' : ''}`} /> Live
        </span>
      </div>
      <div className="hazard-tape h-1" aria-hidden />
      <div className="flex-1 space-y-3 px-3 pt-3">
        <p translate="no" lang="hi-Latn" className={`rounded-xl rounded-bl-sm bg-paper px-3 py-2 text-[14px] ${show(1)}`}>
          “Order 4521 ke chaalis cartons Pune dispatch karo… nahi nahi, paintaalis.”
        </p>
        <div className={show(2)}>
          <div className="perforated h-2" aria-hidden />
          <div className="rounded-b-lg bg-paper px-3 pt-2 pb-3">
            <p className="text-[11px] text-ink-soft">Read back for you to confirm</p>
            <p className="mt-0.5 text-[15px] leading-snug">
              Dispatch <b>45 cartons</b> Glucose Biscuits for order 4521 (Sharma Traders) to Pune
            </p>
            <div className="mt-1 flex min-h-11 items-end justify-between gap-2">
              <p className="text-[14px] font-semibold whitespace-nowrap tabular-nums">Rs 21,600</p>
              <div className="relative h-9 w-32 shrink-0">
                <div className="absolute right-0 bottom-0 origin-bottom-right scale-[0.7]">
                  {step >= 4 && <Stamp text="DISPATCHED" tone="stamp" animate={!reduced} />}
                </div>
              </div>
            </div>
          </div>
        </div>
        <p translate="no" lang="hi-Latn" className={`ml-auto w-fit rounded-xl rounded-br-sm bg-ink px-3 py-1.5 text-[14px] text-paper ${show(3)}`}>
          “Haan, dispatch kar do.”
        </p>
      </div>
      <div className="flex items-center justify-center pb-6">
        <span className={`grid size-[72px] place-items-center rounded-full bg-hazard text-on-hazard shadow-[0_0_0_6px_rgb(255_196_0/0.25)] ${step < 3 ? 'waiting' : ''}`}>
          <svg viewBox="0 0 24 24" className="size-8" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden>
            <rect x="9" y="3" width="6" height="11" rx="3" />
            <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
          </svg>
        </span>
      </div>
    </div>
  )
}

/** Big stencil floor markings that slide sideways as you scroll. */
function FloorWords({ words, speed }: { words: string[]; speed: number }) {
  const line = [...words, ...words, ...words]
  return (
    <div aria-hidden className="pointer-events-none overflow-hidden py-4 select-none">
      <div
        data-speed={speed}
        data-axis="x"
        className="-ml-[30%] flex gap-14 font-stencil text-[84px] leading-none whitespace-nowrap text-transparent opacity-20 [-webkit-text-stroke:2px_var(--color-ink)] sm:text-[130px]"
      >
        {line.map((w, i) => (
          <span key={i} className={i % 2 ? '' : 'text-hazard [-webkit-text-stroke:0]'}>{w}</span>
        ))}
      </div>
    </div>
  )
}

/** Moves every [data-speed] element against the scroll, measured from its (unmoved)
 *  parent, so nearer things pass faster. Off when someone prefers less motion. */
function useParallax() {
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const els = Array.from(document.querySelectorAll<HTMLElement>('[data-speed]'))
    let frame = 0
    const update = () => {
      frame = 0
      const vh = window.innerHeight
      for (const el of els) {
        const r = (el.parentElement ?? el).getBoundingClientRect()
        if (r.bottom < -400 || r.top > vh + 400) continue
        const v = -(r.top + r.height / 2 - vh / 2) * Number(el.dataset.speed)
        el.style.transform = el.dataset.axis === 'x' ? `translate3d(${v.toFixed(1)}px,0,0)` : `translate3d(0,${v.toFixed(1)}px,0)`
        el.style.willChange = 'transform'
      }
    }
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(update)
    }
    update()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
    }
  }, [])
}

/** A real godown, full width, the photo drifting slower than the page. */
function PhotoBand() {
  return (
    <section aria-label="Where KaamAI works" className="relative z-20 h-[440px] overflow-hidden sm:h-[540px]">
      <div className="absolute inset-x-0 -top-[18%] -bottom-[18%]">
        <img data-speed="0.18" src="/home/dock-sacks.webp" alt="A worker carries a sack past a wall of stacked grain sacks in a godown"
          loading="lazy" className="size-full object-cover object-[40%_60%]" />
      </div>
      <div aria-hidden className="absolute inset-0 bg-gradient-to-t from-[#0e1218]/90 via-[#0e1218]/30 to-transparent sm:bg-gradient-to-tl" />
      <div className="hazard-tape absolute inset-x-0 top-0 h-1.5" aria-hidden />
      <div className="absolute inset-x-0 bottom-0 px-5 pb-10 sm:px-8 sm:pb-14">
        <div className="mx-auto flex max-w-6xl flex-col text-white sm:items-end sm:text-right">
          <p className="max-w-xl font-stencil text-[38px] leading-[0.95] tracking-wide sm:text-[56px]">
            Made for godowns like this one.
          </p>
          <p className="mt-3 max-w-xl text-[18px] leading-snug text-white/85 sm:text-[20px]">
            Sacks to the roof, hands full, and the count kept in someone’s head. Now it’s said out loud and kept for you.
          </p>
        </div>
      </div>
    </section>
  )
}

// ---------------------------------------------------------------- sections

function Section(props: { id: string; title: string; lead?: ReactNode; children: ReactNode; tone?: 'paper' | 'floor' }) {
  return (
    <section aria-labelledby={props.id} className={`px-5 py-16 sm:px-8 lg:py-24 ${props.tone === 'paper' ? 'bg-paper' : ''}`}>
      <div className="mx-auto max-w-6xl">
        <h2 id={props.id} className="max-w-3xl font-stencil text-[44px] leading-[0.95] tracking-wide sm:text-[60px]">
          {props.title}
        </h2>
        {props.lead && <p className="mt-4 max-w-2xl text-[19px] leading-snug text-ink-soft sm:text-[21px]">{props.lead}</p>}
        <div className="mt-10">{props.children}</div>
      </div>
    </section>
  )
}

function OneShipment() {
  const steps: [string, string][] = [
    ['Say it', 'Hold the mic or talk hands-free, in the words you already use: “bees bag basmati Nashik bhejo”.'],
    ['Hear it back', 'KaamAI reads the order, quantity, party and value back in your language, and shows the challan.'],
    ['Rules check', 'Stock, duplicates and rupee limits are checked by code before anything is offered for a yes.'],
    ['Haan, and it’s done', 'Only a spoken yes, or a tap on Confirm, saves it. The manager’s desk shows it within a second.'],
  ]
  return (
    <Section id="flow" tone="paper" title="One shipment, start to finish"
      lead="The same four steps for a dispatch, goods coming in, a payment received or an expense.">
      <ol className="grid gap-8 md:grid-cols-4 md:gap-0">
        {steps.map(([title, body], i) => (
          <li key={title} className="relative md:pr-8">
            <div className="flex items-center gap-3">
              <span className="grid size-11 shrink-0 place-items-center rounded-full bg-ink font-stencil text-[24px] text-paper">{i + 1}</span>
              {i < steps.length - 1 && <span aria-hidden className="hidden h-0.5 flex-1 border-t-2 border-dashed border-ink/25 md:block" />}
            </div>
            <h3 className="mt-4 text-[22px] font-semibold">{title}</h3>
            <p className="mt-1.5 text-[17px] leading-snug text-ink-soft">{body}</p>
          </li>
        ))}
      </ol>
    </Section>
  )
}

function Guardrails() {
  const rows: { said: string; result: string; stamp: string; tone: 'stamp' | 'hold' }[] = [
    { said: '“Order 4521 ke paintaalis cartons Pune bhejo.” (again)', result: 'Looks like a duplicate: shipment 31 went just now.', stamp: 'HOLD', tone: 'hold' },
    { said: '“Bees bag basmati aur das tin tel Nashik bhejo.”', result: 'Rs 61,500 is above the Rs 50,000 limit, so it went to the manager, who approved it from the desk.', stamp: 'APPROVED', tone: 'stamp' },
    { said: '“तूर डाळ वीस बॅग आली, तीन हजार रुपये दराने.”', result: '11% costlier than the last purchase (Rs 2,706). Flagged before saving.', stamp: 'CHECK', tone: 'hold' },
  ]
  return (
    <Section id="guard" title="Mistakes stop in code, not on trust"
      lead="Gemini understands the words. Whether something may happen is decided by your rules and your people: duplicates, stock, price jumps and rupee limits for each position.">
      <ul className="divide-y divide-ink/10 overflow-hidden rounded-2xl bg-paper">
        {rows.map((r) => (
          <li key={r.said} className="grid items-center gap-3 px-5 py-5 sm:grid-cols-[1fr_auto] sm:px-6">
            <div>
              <p translate="no" className="text-[19px]">{r.said}</p>
              <p className="mt-1 text-[17px] text-ink-soft">{r.result}</p>
            </div>
            <div className="justify-self-start sm:justify-self-end">
              <Stamp text={r.stamp} tone={r.tone} animate={false} />
            </div>
          </li>
        ))}
      </ul>
      <p className="mt-5 max-w-2xl text-[17px] text-ink-soft">
        When a manager decides, the worker hears it on the floor phone at once: “Manager ne approve kar diya.” If someone’s access is
        removed, their phone signs out on its next tap.
      </p>
    </Section>
  )
}

function GeminiWorks() {
  return (
    <Section id="gemini" tone="paper" title="It sees, reads and plans"
      lead="Three jobs that used to take a person with a notebook. Each one only proposes; a person checks and saves.">
      <div className="grid gap-10 lg:grid-cols-3 lg:gap-8">
        <Feature title="Count with the camera" body="Turn the camera on during a call and say “dekh ke gino”. Two Gemini models count the same photo; if they disagree, it asks you to count again. The photo is kept as proof.">
          <div className="relative aspect-[4/3] overflow-hidden rounded-xl bg-[#3a4038]">
            <img src="/home/godown-carry.webp" alt="Stacks of cement bags in a godown, seen through the phone camera" loading="lazy"
              className="absolute inset-0 size-full scale-[1.35] object-cover object-[62%_62%]" />
            <span aria-hidden className="absolute top-3 left-3 flex items-center gap-1.5 rounded-full bg-black/55 px-2.5 py-1 text-[13px] font-semibold text-white">
              <span className="size-2 rounded-full bg-hold" /> Camera on
            </span>
            {[['top-2 left-2', 'border-t-4 border-l-4'], ['top-2 right-2', 'border-t-4 border-r-4'], ['bottom-2 left-2', 'border-b-4 border-l-4'], ['bottom-2 right-2', 'border-b-4 border-r-4']].map(([pos, b]) => (
              <span key={pos} aria-hidden className={`absolute size-7 border-hazard ${pos} ${b}`} />
            ))}
            <span className="absolute bottom-3 left-1/2 -translate-x-1/2 whitespace-nowrap rounded-full bg-on-hazard/85 px-3 py-1 text-[15px] font-semibold text-white">
              Camera: 43 · order says 60
            </span>
          </div>
        </Feature>
        <Feature title="Move off the paper register" body="Photograph the old stock register or khata book, in Hindi, Marathi or English handwriting. Pages are read side by side and matched to your products; unclear rows are marked for you to check.">
          <div className="relative grid aspect-[4/3] place-items-center overflow-hidden rounded-xl bg-[#5b4632] bg-[radial-gradient(circle_at_30%_20%,#7a5f44,#4a3826)]">
          <div className="w-[86%] rotate-[-3deg] rounded-sm bg-[#fbf6e4] bg-[repeating-linear-gradient(180deg,transparent_0_31px,#b9cbd6_31px_32px)] p-4 pt-3 text-[#2b3550] shadow-[0_14px_28px_-8px_rgb(0_0_0/0.6)] always-light">
            <div className="grid grid-cols-[1fr_auto] gap-x-4 border-b-2 border-[#d66] pb-1 text-[14px] font-semibold">
              <span>सामान</span><span>नग</span>
            </div>
            {[['चावल', '42 बोरी', 'Rice 25 kg bag'], ['ग्लूकोज बिस्किट', '75', 'Glucose Biscuits'], ['मोदक पीठ', '12 bag', 'New item']].map(([a, b, m]) => (
              <div key={a} className="grid grid-cols-[1fr_auto] items-baseline gap-x-4 border-b border-[#9bb] py-1.5" translate="no">
                <span className="text-[18px]" style={{ fontFamily: 'cursive' }}>{a}</span>
                <span className="text-[18px] tabular-nums" style={{ fontFamily: 'cursive' }}>{b}</span>
                <span className="col-span-2 text-[13px] font-semibold text-[#1f7a4d]">→ {m}</span>
              </div>
            ))}
          </div>
          </div>
        </Feature>
        <Feature title="Order before the rush" body="Reorder works out what will run short from your own sales, stock and supplier lead time. Gemini then adjusts for what’s coming (Makar Sankranti, wedding season) and says why. You approve and send the order.">
          <div className="aspect-[4/3] rounded-xl bg-floor p-4">
            {[['Cow Ghee 15 kg tin', 32, 50, 'Sankranti in 40 days: ghee and til sell more'], ['Milk Powder 1 kg', 19, 28, 'New Year baking and tea'], ['Sugar 50 kg bag', 2, 4, 'Christmas sweets']].map(([n, base, q, why]) => (
              <div key={n as string} className="border-b border-ink/10 py-2 last:border-0">
                <div className="flex items-baseline justify-between gap-2 text-[17px]">
                  <span className="font-semibold">{n}</span>
                  <span className="tabular-nums"><s className="text-ink-soft">{base}</s> → <b>{q}</b></span>
                </div>
                <p className="text-[14px] text-stamp">{why}</p>
              </div>
            ))}
          </div>
        </Feature>
      </div>
    </Section>
  )
}

function Feature(props: { title: string; body: string; children: ReactNode }) {
  return (
    <article>
      {props.children}
      <h3 className="mt-5 text-[24px] font-semibold">{props.title}</h3>
      <p className="mt-1.5 text-[17px] leading-snug text-ink-soft">{props.body}</p>
    </article>
  )
}

function TheDesk() {
  return (
    <Section id="desk" title="The manager’s desk, live"
      lead="Everything the floor does shows up as it happens, with the approvals waiting for you on top. Money owed, profit and loss, stock running low and where the rules stepped in, on a laptop or a phone. Try it: this one runs on sample data.">
      <div data-speed="0.06">
        <Laptop className="mx-auto max-w-5xl">
          <DeskDemo />
        </Laptop>
      </div>
    </Section>
  )
}

function ManyStores() {
  return (
    <Section id="stores" tone="paper" title="Your stores, your people, their language">
      <div className="grid gap-10 md:grid-cols-3 md:gap-8">
        <div>
          <div className="always-light mx-auto w-40 rounded-lg bg-paper p-3 text-center shadow-[0_1px_0_rgb(28_36_51/0.15),0_10px_24px_-12px_rgb(28_36_51/0.35)]">
            <QrMark />
            <p className="mt-2 text-[13px] text-ink-soft">Join with code</p>
            <p translate="no" className="font-stencil text-[30px] leading-none tracking-wider text-ink">PUNE01</p>
          </div>
          <h3 className="mt-5 text-[22px] font-semibold">Join by scanning a poster</h3>
          <p className="mt-1.5 text-[17px] leading-snug text-ink-soft">
            Print the store’s QR poster. New people scan it, sign in, and wait until a manager lets them in.
          </p>
        </div>
        <div>
          <p className="rounded-lg border-l-4 border-stamp bg-floor px-4 py-3 text-[18px] leading-snug">
            A <b>Supervisor</b> can dispatch, receive and approve up to <b>Rs 1,00,000</b>; can’t see costs and profit.
          </p>
          <h3 className="mt-5 text-[22px] font-semibold">Positions with rupee limits</h3>
          <p className="mt-1.5 text-[17px] leading-snug text-ink-soft">
            The owner decides who can do what, in plain words. Run several stores from one account; each sees only its own stock,
            parties and orders.
          </p>
        </div>
        <div>
          <div className="flex flex-wrap gap-2" translate="no">
            {[['English', 'en'], ['हिंदी', 'hi'], ['मराठी', 'mr'], ['Hinglish', 'en']].map(([l, code]) => (
              <span key={l} lang={code} className="rounded-full bg-ink px-4 py-1.5 text-[18px] font-semibold text-paper">{l}</span>
            ))}
          </div>
          <h3 className="mt-5 text-[22px] font-semibold">Spoken and on screen</h3>
          <p className="mt-1.5 text-[17px] leading-snug text-ink-soft">
            Each worker talks in their own language and hears replies in it. Screens switch between English, हिंदी and मराठी, and
            between day and night mode for the late shift.
          </p>
        </div>
      </div>
    </Section>
  )
}

function Measured() {
  const facts: [string, string][] = [
    ['30 / 32', 'commands exactly right in loud dock noise, hands-free'],
    ['2.1 s', 'from the end of what you said to the reply starting (median)'],
    ['0.3 s', 'to go quiet when you talk over it'],
    ['Rs 6.50', 'about what a shipment costs to run by voice, AI and cloud together'],
  ]
  return (
    <section aria-labelledby="measured" className="bg-ink px-5 py-16 text-floor sm:px-8 lg:py-24">
      <div className="mx-auto max-w-6xl">
        <h2 id="measured" className="font-stencil text-[44px] leading-[0.95] tracking-wide sm:text-[60px]">Measured, not promised</h2>
        <p className="mt-4 max-w-2xl text-[19px] leading-snug opacity-80">
          Tested through the real voice pipeline with Hindi, Marathi, Hinglish and English commands, mixed with forklift engines,
          reversing alarms and pallet bangs. When it misheard, the read-back caught it: nothing wrong was ever saved.
        </p>
        <dl className="mt-10 grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
          {facts.map(([v, l]) => (
            <div key={v} className="border-t-4 border-hazard pt-4">
              <dt className="sr-only">{l}</dt>
              <dd className="font-stencil text-[56px] leading-none tracking-wide tabular-nums">{v}</dd>
              <dd className="mt-2 text-[17px] leading-snug opacity-80">{l}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  )
}

function Closing() {
  return (
    <section aria-labelledby="closing" className="px-5 py-16 sm:px-8 lg:py-24">
      <div className="mx-auto flex max-w-6xl flex-col items-start gap-6 rounded-2xl bg-hazard px-6 py-10 text-on-hazard sm:px-10 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 id="closing" className="font-stencil text-[44px] leading-[0.95] tracking-wide sm:text-[56px]">Set up your store in minutes</h2>
          <p className="mt-3 max-w-xl text-[19px] leading-snug">
            Add your products by hand or from a photo of your register, invite your people, and hand them the phone.
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <Link to="/start" className={`${cta} bg-on-hazard text-hazard hover:opacity-90`}>Start your store</Link>
          <Link to="/login" className={`${cta} border-2 border-on-hazard/40 hover:border-on-hazard`}>Sign in</Link>
        </div>
      </div>
    </section>
  )
}

/** A QR-looking mark for the poster picture (not a real code). */
function QrMark() {
  const n = 21
  const finder = (x: number, y: number) =>
    [[0, 0], [n - 7, 0], [0, n - 7]].some(([fx, fy]) => x >= fx && x < fx + 7 && y >= fy && y < fy + 7)
  const cells: ReactNode[] = []
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      if (finder(x, y)) continue
      const h = Math.imul(x * 73856093 ^ y * 19349663, 2654435761) >>> 0
      if (h % 100 < 46) cells.push(<rect key={`${x}-${y}`} x={x} y={y} width={1} height={1} />)
    }
  }
  const eye = (x: number, y: number) => (
    <g key={`e${x}${y}`}>
      <rect x={x} y={y} width={7} height={7} />
      <rect x={x + 1} y={y + 1} width={5} height={5} fill="var(--color-paper)" />
      <rect x={x + 2} y={y + 2} width={3} height={3} />
    </g>
  )
  return (
    <svg viewBox={`-1 -1 ${n + 2} ${n + 2}`} className="mx-auto size-28 fill-ink" shapeRendering="crispEdges" aria-hidden>
      {cells}
      {eye(0, 0)}
      {eye(n - 7, 0)}
      {eye(0, n - 7)}
    </svg>
  )
}
