"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Api, Counts, Person } from "@/lib/types";
import { nameFromEmail } from "@/lib/labels";

interface ToastAction {
  label: string;
  run: () => void;
}

interface Toast {
  id: number;
  message: string;
  action?: ToastAction;
}

interface AppValue {
  api: Api;
  me: Person;
  /** "You" for the signed-in person, otherwise their name. */
  who: (email: string | null | undefined) => string;
  counts: Counts | null;
  refreshCounts: () => void;
  toast: (message: string, action?: ToastAction) => void;
}

const AppContext = createContext<AppValue | null>(null);

export function useApp(): AppValue {
  const value = useContext(AppContext);
  if (!value) throw new Error("useApp must be used inside <AuthGate>");
  return value;
}

export function AppProvider({ api, email, people, children }: {
  api: Api; email: string; people: Person[]; children: ReactNode;
}) {
  const me = useMemo<Person>(
    () => people.find((p) => p.email === email) ?? { email, name: nameFromEmail(email), role: "member" },
    [people, email],
  );
  const who = useCallback((address: string | null | undefined) => {
    if (!address) return "Someone";
    if (address.toLowerCase() === email) return "You";
    return people.find((p) => p.email === address.toLowerCase())?.name ?? nameFromEmail(address);
  }, [people, email]);

  const [counts, setCounts] = useState<Counts | null>(null);
  const pending = useRef<ReturnType<typeof setTimeout> | null>(null);
  const refreshCounts = useCallback(() => {
    if (pending.current) clearTimeout(pending.current);
    pending.current = setTimeout(() => {
      api.counts().then(setCounts).catch(() => undefined);
    }, 150);
  }, [api]);
  useEffect(() => {
    refreshCounts();
    const onVisible = () => document.visibilityState === "visible" && refreshCounts();
    document.addEventListener("visibilitychange", onVisible);
    const timer = setInterval(() => document.visibilityState === "visible" && refreshCounts(), 120_000);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      clearInterval(timer);
    };
  }, [refreshCounts]);

  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextToast = useRef(1);
  const toast = useCallback((message: string, action?: ToastAction) => {
    const id = nextToast.current++;
    setToasts([{ id, message, action }]);
    setTimeout(() => setToasts((all) => all.filter((t) => t.id !== id)), action ? 8000 : 5000);
  }, []);

  const value = useMemo(() => ({ api, me, who, counts, refreshCounts, toast }), [api, me, who, counts, refreshCounts, toast]);

  return (
    <AppContext.Provider value={value}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div className="toast" key={t.id}>
            <span>{t.message}</span>
            {t.action && (
              <button type="button" className="toast-action" onClick={() => {
                t.action?.run();
                setToasts([]);
              }}>{t.action.label}</button>
            )}
          </div>
        ))}
      </div>
    </AppContext.Provider>
  );
}
