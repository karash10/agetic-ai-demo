"use client";

import * as React from "react";
import { api, ApiError } from "@/lib/api";

type Query = Record<string, string | number | boolean | undefined>;

export interface ApiResult<T> {
  data: T | undefined;
  error: ApiError | null;
  loading: boolean;
  refetch: () => Promise<void>;
}

/** Small fetch hook: loads on mount / when path or query change, optional polling. */
export function useApi<T>(
  path: string | null,
  opts: { query?: Query; refreshMs?: number | ((data: T | undefined) => number | false) } = {},
): ApiResult<T> {
  const queryKey = JSON.stringify(opts.query ?? {});
  const [state, setState] = React.useState<{ key: string; data?: T; error: ApiError | null; done: boolean }>({
    key: "",
    error: null,
    done: false,
  });
  const [tick, setTick] = React.useState(0);
  const dataRef = React.useRef<T | undefined>(undefined);
  const refreshRef = React.useRef(opts.refreshMs);
  refreshRef.current = opts.refreshMs;
  const key = `${path}|${queryKey}`;

  React.useEffect(() => {
    if (!path) return;
    const ctrl = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const query = JSON.parse(queryKey) as Query;
    async function run() {
      try {
        const d = await api<T>(path as string, { query, signal: ctrl.signal });
        dataRef.current = d;
        setState({ key, data: d, error: null, done: true });
      } catch (e) {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setState((s) => ({ key, data: s.key === key ? s.data : undefined, error: e as ApiError, done: true }));
      }
      const r = refreshRef.current;
      const ms = typeof r === "function" ? r(dataRef.current) : r;
      if (ms && !ctrl.signal.aborted) timer = setTimeout(run, ms);
    }
    dataRef.current = undefined;
    void run();
    return () => {
      ctrl.abort();
      if (timer) clearTimeout(timer);
    };
  }, [path, queryKey, key, tick]);

  const refetch = React.useCallback(async () => {
    setTick((t) => t + 1);
  }, []);

  const current = state.key === key;
  return {
    data: current ? state.data : undefined,
    error: current ? state.error : null,
    loading: !path ? false : !(current && state.done),
    refetch,
  };
}
