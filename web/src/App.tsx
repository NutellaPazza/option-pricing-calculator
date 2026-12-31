import { Component, lazy, Suspense, useEffect, useState, type MouseEvent, type ReactNode } from "react";
import { toAddress } from "./contract.ts";
import { Inputs, useSummary } from "./Inputs.tsx";
import { Price } from "./pages/Price.tsx";
import { AppState, useApp, useAppState } from "./state.ts";
import { Notice } from "./ui.tsx";

const page = <K extends string>(load: () => Promise<Record<K, () => ReactNode>>, name: K) =>
  lazy(async () => ({ default: (await load())[name] }));

const PAGES = [
  { path: "/", title: "Price", View: Price },
  { path: "/market", title: "Market", View: page(() => import("./pages/Market.tsx"), "Market") },
  { path: "/greeks", title: "Greeks", View: page(() => import("./pages/Greeks.tsx"), "Greeks") },
  { path: "/scenarios", title: "Scenarios", View: page(() => import("./pages/Scenarios.tsx"), "Scenarios") },
  { path: "/strategies", title: "Strategies", View: page(() => import("./pages/Strategies.tsx"), "Strategies") },
  { path: "/volatility", title: "Volatility", View: page(() => import("./pages/Volatility.tsx"), "Volatility") },
  { path: "/early-exercise", title: "Early exercise", View: page(() => import("./pages/Exercise.tsx"), "Exercise") },
  { path: "/exotics", title: "Exotics", View: page(() => import("./pages/Exotics.tsx"), "Exotics") },
  { path: "/method", title: "Method", View: page(() => import("./pages/Method.tsx"), "Method") },
];
const PRIVACY = { path: "/privacy", title: "Privacy", View: page(() => import("./pages/Privacy.tsx"), "Privacy") };

/** A link inside the site. It carries the contract, and still opens in a new tab when asked. */
export function Link({ to, children, current }: { to: string; children: ReactNode; current?: boolean }) {
  const { c, go } = useApp();
  return (
    <a
      href={to + toAddress(c)} aria-current={current ? "page" : undefined}
      onClick={(e: MouseEvent) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        go(to);
      }}
    >
      {children}
    </a>
  );
}

class Safe extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error: unknown) { console.error(error); }
  render() {
    if (!this.state.failed) return this.props.children;
    return <Notice retry={() => location.reload()}>This page could not be shown. Load it again, or go to another page.</Notice>;
  }
}

function Shell() {
  const { path } = useApp();
  const [open, setOpen] = useState(false);
  const summary = useSummary();
  const clean = path.replace(/\/+$/, "") || "/";
  const now = [...PAGES, PRIVACY].find((p) => p.path === clean);

  useEffect(() => {
    document.title = now && now.path !== "/" ? `${now.title} · Option Pricing Calculator` : "Option Pricing Calculator";
    document.querySelector("nav [aria-current]")?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [now]);

  return (
    <>
      <a className="skip" href="#main">Skip to the results</a>
      <header className="top">
        <strong>Option pricing</strong>
        <nav aria-label="Pages">
          {PAGES.map((p) => <Link key={p.path} to={p.path} current={p === now}>{p.title}</Link>)}
        </nav>
      </header>
      <div className="frame">
        <aside aria-label="Contract" data-open={open || undefined}>
          <button type="button" className="toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
            <span>{summary}</span><b>{open ? "Close" : "Change"}</b>
          </button>
          <div className="panel"><Inputs /></div>
        </aside>
        <main id="main" tabIndex={-1}>
          <Safe key={clean}>
            {now ? (
              <Suspense fallback={<div className="skeleton" style={{ height: 480 }} />}><now.View /></Suspense>
            ) : (
              <><h1>This page does not exist</h1><p>Go to <Link to="/">the price of the option</Link>.</p></>
            )}
          </Safe>
          <footer>For learning, not investment advice. <Link to={PRIVACY.path} current={now === PRIVACY}>Privacy</Link></footer>
        </main>
      </div>
    </>
  );
}

export function App() {
  return <AppState value={useAppState()}><Shell /></AppState>;
}
