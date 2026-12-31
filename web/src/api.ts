/** Asking the server, without ever showing a number that belongs to other inputs. */

import { useEffect, useState, useSyncExternalStore } from "react";
import starting from "./start/index.json";

/** Answers for the starting contract come with the site, so a visitor never waits for a server. */
const START = starting as Record<string, string>;
const files = import.meta.glob<{ default: unknown }>(["./start/*.json", "!./start/index.json"]);

const LIVE = ["asset?", "strikes?", "market?", "chain?"];
const isLive = (path: string) => LIVE.some((route) => path.startsWith(route)) && !(path in START);

const PAUSE = 140; // Milliseconds to wait for the reader to finish typing or dragging.
const MOST = 200;
const memory = new Map<string, unknown>();

export function remember(path: string, answer: unknown) {
  memory.delete(path);
  memory.set(path, answer);
  if (memory.size > MOST) memory.delete(memory.keys().next().value!);
}

let version = 0;
const listeners = new Set<() => void>();
const listen = (tell: () => void) => { listeners.add(tell); return () => listeners.delete(tell); };

/** Forget the market data and ask again for what is on screen. */
export function refreshMarket() {
  for (const path of [...memory.keys()]) if (isLive(path)) memory.delete(path);
  version += 1;
  listeners.forEach((tell) => tell());
}

const UNREACHABLE = "The server did not answer. Check your connection and try again.";

/** An error whose message is written for the reader. */
export class Refusal extends Error {}

export async function ask(path: string, options: RequestInit = {}): Promise<Response> {
  let answer: Response;
  try {
    answer = await fetch(`/api/${path}`, options);
  } catch (error) {
    if (options.signal?.aborted) throw error;
    console.error(path, error);
    throw new Refusal(UNREACHABLE);
  }
  if (answer.ok) return answer;
  const body = await answer.json().catch(() => null);
  console.error(path, answer.status, body);
  throw new Refusal(typeof body?.message === "string" ? body.message : UNREACHABLE);
}

async function find(path: string, signal: AbortSignal): Promise<unknown> {
  const file = START[path];
  if (file) return (await files[`./start/${file}.json`]!()).default;
  return (await ask(path, { signal, cache: isLive(path) ? "no-cache" : "default" })).json();
}

export interface Result<T> {
  data?: T;
  error?: string;
  /** True while `data` belongs to earlier inputs. */
  stale: boolean;
  retry: () => void;
}

/** The answer for a path such as "price?spot=100", or nothing while the path is null. */
export function useData<T>(path: string | null): Result<T> {
  const [state, setState] = useState<{ path?: string; data?: T; error?: string }>(() =>
    path && memory.has(path) ? { path, data: memory.get(path) as T } : {},
  );
  const [attempt, setAttempt] = useState(0);
  const current = useSyncExternalStore(listen, () => version);

  useEffect(() => {
    if (path === null) return setState({});
    if (memory.has(path)) return setState({ path, data: memory.get(path) as T });
    const control = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const data = await find(path, control.signal);
        if (control.signal.aborted) return;
        remember(path, data);
        setState({ path, data: data as T });
      } catch (error) {
        if (control.signal.aborted) return;
        if (!(error instanceof Refusal)) console.error(path, error);
        setState({ path, error: error instanceof Refusal ? error.message : UNREACHABLE });
      }
    }, path in START ? 0 : PAUSE);
    return () => { clearTimeout(timer); control.abort(); };
  }, [path, attempt, current]);

  const stale = state.path !== path;
  return {
    data: path === null ? undefined : state.data,
    error: stale ? undefined : state.error,
    stale,
    retry: () => { setState({}); setAttempt((n) => n + 1); },
  };
}

/** Wake the server while the visitor reads the first numbers. */
export const wake = () => void fetch("/api/ready").catch(() => {});

export async function download(path: string, name: string) {
  const file = await (await ask(path)).blob();
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}
