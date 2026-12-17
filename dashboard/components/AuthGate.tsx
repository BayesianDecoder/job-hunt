"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { getApi, problem } from "@/lib/api";
import { SITE_TITLE } from "@/lib/labels";
import type { Person } from "@/lib/types";
import { AppProvider } from "./app";

type State = "loading" | "misconfigured" | "signed-out" | "not-allowed" | "error" | "ready";

export function AuthGate({ children }: { children: ReactNode }) {
  const api = getApi();
  const [state, setState] = useState<State>(api ? "loading" : "misconfigured");
  const [email, setEmail] = useState<string | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [error, setError] = useState("");
  const current = useRef<string | null | undefined>(undefined);

  useEffect(() => {
    if (!api) return;
    let alive = true;
    const settle = async (address: string | null) => {
      if (address === current.current) return; // token refreshes fire too; only a new person matters
      current.current = address;
      setEmail(address);
      if (!address) {
        setState("signed-out");
        return;
      }
      setState("loading");
      try {
        if (!(await api.isAllowed())) {
          if (alive) setState("not-allowed");
          return;
        }
        const list = await api.people();
        if (!alive) return;
        setPeople(list);
        setState("ready");
      } catch (e) {
        if (!alive) return;
        setError(problem(e, "load your account"));
        setState("error");
      }
    };
    api.currentEmail().then(settle).catch((e) => {
      setError(problem(e, "check your sign-in"));
      setState("error");
    });
    const stop = api.onAuthChange((address) => void settle(address));
    return () => {
      alive = false;
      stop();
    };
  }, [api]);

  if (state === "ready" && api && email) {
    return <AppProvider api={api} email={email} people={people}>{children}</AppProvider>;
  }

  return (
    <main className="gate">
      <h1 className="wordmark gate-mark"><span className="mark-ink">{SITE_TITLE}</span></h1>
      {state === "loading" && <p className="gate-note" aria-busy="true">Opening your list…</p>}
      {state === "misconfigured" && (
        <div className="gate-note">
          <p>This dashboard isn&apos;t connected to its database yet.</p>
          <p>Set <code>NEXT_PUBLIC_SUPABASE_URL</code> and <code>NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY</code> in
            the Vercel project&apos;s environment variables, then redeploy. To look around with made-up
            jobs first, run <code>npm run demo</code>.</p>
        </div>
      )}
      {state === "signed-out" && api && <SignIn send={(address) => api.sendSignInLink(address)} />}
      {state === "not-allowed" && api && (
        <div className="gate-note">
          <p>You&apos;re signed in as {email}, but this email can&apos;t see the jobs. Only the two invited
            emails can.</p>
          <button type="button" className="btn" onClick={() => api.signOut()}>Sign out</button>
        </div>
      )}
      {state === "error" && (
        <div className="gate-note">
          <p role="alert">{error}</p>
          <button type="button" className="btn" onClick={() => window.location.reload()}>Reload</button>
        </div>
      )}
    </main>
  );
}

function SignIn({ send }: { send: (email: string) => Promise<void> }) {
  const [address, setAddress] = useState("");
  const [status, setStatus] = useState<"idle" | "sending" | "sent">("idle");
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setStatus("sending");
    setError("");
    try {
      await send(address);
      setStatus("sent");
    } catch (err) {
      setError(problem(err, "send the sign-in link"));
      setStatus("idle");
    }
  }

  if (status === "sent") {
    return (
      <div className="gate-note" role="status">
        <p>Check your inbox. A sign-in link is on its way to <strong>{address}</strong>; open it on the device
          you want to use. It can take a minute, and it sometimes lands in spam.</p>
        <button type="button" className="btn btn-quiet" onClick={() => setStatus("idle")}>Use a different email</button>
      </div>
    );
  }

  return (
    <form className="gate-form" onSubmit={submit}>
      <p className="gate-note">Sign in with the email address you were invited with. You&apos;ll get a link;
        there&apos;s no password.</p>
      <label className="field">
        <span className="field-label">Email</span>
        <input type="email" required autoComplete="email" inputMode="email" value={address}
          onChange={(e) => setAddress(e.target.value)} />
      </label>
      {error && <p className="form-error" role="alert">{error}</p>}
      <button type="submit" className="btn btn-primary" disabled={status === "sending"}>
        {status === "sending" ? "Sending…" : "Email me a sign-in link"}
      </button>
    </form>
  );
}
