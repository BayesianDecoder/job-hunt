"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import type { Health, Tab } from "@/lib/types";
import { problem } from "@/lib/api";
import { plural, SITE_TITLE, TABS } from "@/lib/labels";
import { pushState, registerServiceWorker, turnOffAlerts, turnOnAlerts, type PushState } from "@/lib/push";
import { ago, minutesSince } from "@/lib/time";
import { useApp } from "./app";

type Page = "feed" | "coverage" | "add";

export function Frame({ page, tab, children }: { page: Page; tab?: Tab; children: ReactNode }) {
  const { api, me, counts } = useApp();
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => registerServiceWorker(), []);
  useEffect(() => {
    // On phones the tab strip scrolls sideways: keep the open list's tab in view.
    document.querySelector(".tab[aria-current='page']")?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [tab, page]);

  return (
    <div className="frame" data-page={page}>
      <div className="side">
        <header className="masthead">
          <div className="masthead-top">
            <Link href="/" className="wordmark"><span className="mark-ink">{SITE_TITLE}</span></Link>
            <div className="masthead-buttons">
              <Link href="/add/" className="btn btn-small">Add a job</Link>
              <button type="button" className="btn btn-small btn-quiet menu-button" aria-expanded={menuOpen}
                aria-controls="more-menu" onClick={() => setMenuOpen(!menuOpen)}>Menu</button>
            </div>
          </div>
          <HealthLine />
        </header>
        <nav className="tabs" aria-label="Job lists">
          {TABS.map((t) => (
            <Link key={t.id} href={`/?tab=${t.id}`} scroll={false} className="tab"
              aria-current={page === "feed" && tab === t.id ? "page" : undefined}>
              <span className="tab-label">{t.label}</span>
              {counts && <span className="tab-count">{counts[t.id].toLocaleString("en-IN")}</span>}
            </Link>
          ))}
        </nav>
        <div id="more-menu" className="more" data-open={menuOpen || undefined}>
          <Link href="/add/" className="more-link" aria-current={page === "add" ? "page" : undefined}>Add a job</Link>
          <Link href="/coverage/" className="more-link" aria-current={page === "coverage" ? "page" : undefined}>Coverage</Link>
          <AlertsToggle />
          <p className="more-note">Signed in as {me.name}{api.demo ? " (demo with made-up jobs)" : ""}.</p>
          {!api.demo && <button type="button" className="more-link" onClick={() => api.signOut()}>Sign out</button>}
        </div>
      </div>
      <div className="frame-body">{children}</div>
    </div>
  );
}

function HealthLine() {
  const { api } = useApp();
  const [health, setHealth] = useState<Health | null>(null);
  const [, setTick] = useState(0);

  useEffect(() => {
    const load = () => api.health().then(setHealth).catch(() => undefined);
    load();
    const onVisible = () => document.visibilityState === "visible" && load();
    document.addEventListener("visibilitychange", onVisible);
    const timer = setInterval(() => {
      setTick((n) => n + 1);
      if (document.visibilityState === "visible") load();
    }, 60_000);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      clearInterval(timer);
    };
  }, [api]);

  if (!health) return <p className="health" aria-hidden="true">&nbsp;</p>;
  const minutes = minutesSince(health.last_check);
  let sentence: string;
  let late = false;
  if (minutes === null) {
    sentence = "No checks have run yet.";
    late = true;
  } else if (minutes > 45) {
    sentence = `Last check ${ago(health.last_check)}, so checks are running late.`;
    late = true;
  } else {
    sentence = `Checked ${ago(health.last_check)}.`;
  }
  if (health.failing > 0) sentence += ` ${plural(health.failing, "search")} failing.`;
  else if (!late) sentence += " All sources working.";
  return (
    <Link href="/coverage/" className="health" data-tone={late || health.failing > 0 ? "warn" : "ok"}>
      <span className="health-dot" aria-hidden="true" />{sentence}
    </Link>
  );
}

const PUSH_NOTES: Partial<Record<PushState, string>> = {
  unsupported: "This browser can't show alerts.",
  "not-configured": "Alerts aren't set up for this site yet.",
  "install-first": "For alerts on iPhone, add this site to your Home Screen (Share, then Add to Home Screen) and open it from there.",
  blocked: "Alerts are blocked for this site. Allow notifications in the browser's site settings, then reload.",
};

export function AlertsToggle({ prominent = false }: { prominent?: boolean }) {
  const { api, toast } = useApp();
  const [state, setState] = useState<PushState | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    pushState().then(setState).catch(() => setState("unsupported"));
  }, []);

  if (!state) return null;
  const note = PUSH_NOTES[state];
  if (note) return prominent ? null : <p className="more-note">{note}</p>;
  const on = state === "on";
  if (prominent && on) return null;

  async function toggle() {
    setBusy(true);
    try {
      const next = on ? await turnOffAlerts(api) : await turnOnAlerts(api);
      setState(next);
      if (next === "on") toast("Alerts are on for this device.");
      else if (next === "off") toast(on ? "Alerts are off for this device." : "Alerts stay off: the browser didn't get permission.");
      else if (PUSH_NOTES[next]) toast(PUSH_NOTES[next]!);
    } catch (e) {
      toast(problem(e, on ? "turn alerts off" : "turn alerts on"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <button type="button" className={prominent ? "btn btn-primary" : "more-link"} disabled={busy} onClick={toggle}>
      {on ? "Turn off alerts on this device" : "Turn on alerts on this device"}
    </button>
  );
}
