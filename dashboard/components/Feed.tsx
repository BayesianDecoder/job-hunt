"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { AppStatus, FeedJob, Place, Sort, Tab } from "@/lib/types";
import { problem } from "@/lib/api";
import { isTab, PIPELINE, PLACES, plural, SORTS, STATUS_LABEL, tabInfo } from "@/lib/labels";
import { useApp } from "./app";
import { AlertsToggle, Frame } from "./Frame";
import { JobDetailPanel } from "./JobDetail";
import { JobRow } from "./jobs";

const PAGE = 50;
const PENDING_KEY = "jobhunt.pending-apply";
const NUDGE_KEY = "jobhunt.alerts-nudge-dismissed";

interface Pending {
  id: number;
  title: string;
  company: string;
  prev: AppStatus | null;
  at: number;
}

function readPending(): Pending | null {
  try {
    const raw = localStorage.getItem(PENDING_KEY);
    return raw ? (JSON.parse(raw) as Pending) : null;
  } catch {
    return null;
  }
}

function writePending(value: Pending | null) {
  try {
    if (value) localStorage.setItem(PENDING_KEY, JSON.stringify(value));
    else localStorage.removeItem(PENDING_KEY);
  } catch {
    /* private mode: the "Did you apply?" question just won't come back after a reload */
  }
}

export function Feed() {
  const { api, me, refreshCounts, toast } = useApp();
  const router = useRouter();
  const params = useSearchParams();
  const tabParam = params.get("tab");
  const tab: Tab = isTab(tabParam) ? tabParam : "new";
  const selectedId = Number(params.get("job")) || null;
  const action = params.get("action");

  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [place, setPlace] = useState<Place>("");
  const [sorts, setSorts] = useState<Partial<Record<Tab, Sort>>>({});
  const sort = sorts[tab] ?? tabInfo(tab).sort;
  const [stage, setStage] = useState<AppStatus | null>(null);

  const [jobs, setJobs] = useState<FeedJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [hasMore, setHasMore] = useState(false);
  const [arrivals, setArrivals] = useState(0);
  const [fresh, setFresh] = useState<Set<number>>(new Set());
  const [outside, setOutside] = useState<FeedJob | null>(null);
  const [missing, setMissing] = useState(false);
  const [asking, setAsking] = useState<Pending | null>(null);
  const [nudge, setNudge] = useState(false);

  const jobsRef = useRef(jobs);
  jobsRef.current = jobs;
  const outsideRef = useRef(outside);
  outsideRef.current = outside;
  const request = useRef(0);
  const openedHere = useRef(false);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(search), 250);
    return () => clearTimeout(timer);
  }, [search]);

  const load = useCallback(async ({ append = false, markFresh = false } = {}) => {
    const id = ++request.current;
    if (!append) setLoading(true);
    setLoadError("");
    try {
      const rows = await api.list({
        tab, search: query, place, sort, app: tab === "applied" ? stage : null,
        offset: append ? jobsRef.current.length : 0, limit: PAGE,
      });
      if (id !== request.current) return;
      if (markFresh) {
        const before = new Set(jobsRef.current.map((j) => j.id));
        setFresh(new Set(rows.filter((r) => !before.has(r.id)).map((r) => r.id)));
      }
      setJobs(append ? [...jobsRef.current, ...rows] : rows);
      setHasMore(rows.length === PAGE);
    } catch (e) {
      if (id === request.current) setLoadError(problem(e, "load the jobs"));
    } finally {
      if (id === request.current) setLoading(false);
    }
  }, [api, tab, query, place, sort, stage]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    window.scrollTo({ top: 0 });
    setStage(null);
  }, [tab]);

  useEffect(() => {
    if (!fresh.size) return;
    const timer = setTimeout(() => setFresh(new Set()), 2600);
    return () => clearTimeout(timer);
  }, [fresh]);

  const patch = useCallback((id: number, changes: Partial<FeedJob>) => {
    setJobs((list) => list.map((j) => (j.id === id ? { ...j, ...changes } : j)));
    setOutside((j) => (j && j.id === id ? { ...j, ...changes } : j));
  }, []);

  const findJob = useCallback((id: number) => {
    return jobsRef.current.find((j) => j.id === id) ?? (outsideRef.current?.id === id ? outsideRef.current : null);
  }, []);

  // Live updates: new jobs wait behind a "Show them" bar so the list never jumps under a thumb.
  useEffect(() => api.live({
    onJob: (job) => {
      if (job.view === "main") setArrivals((n) => n + 1);
      refreshCounts();
    },
    onApplication: (jobId) => {
      refreshCounts();
      if (findJob(jobId)) {
        api.job(jobId).then((fresh) => fresh && patch(jobId, fresh)).catch(() => undefined);
      }
    },
  }), [api, findJob, patch, refreshCounts]);

  const selected = useMemo(
    () => (selectedId ? jobs.find((j) => j.id === selectedId) ?? (outside?.id === selectedId ? outside : null) : null),
    [jobs, outside, selectedId],
  );

  useEffect(() => {
    setMissing(false);
    if (!selectedId || findJob(selectedId)) return;
    let alive = true;
    api.job(selectedId).then((job) => {
      if (!alive) return;
      if (job) setOutside(job);
      else setMissing(true);
    }).catch(() => alive && setMissing(true));
    return () => {
      alive = false;
    };
  }, [api, selectedId, findJob]);

  // Opening a job counts as seeing it (for you only).
  useEffect(() => {
    if (!selected || selected.seen) return;
    patch(selected.id, { seen: true });
    api.markSeen([selected.id]).then(refreshCounts).catch(() => undefined);
  }, [api, patch, refreshCounts, selected]);

  const act = useCallback(async (job: FeedJob, status: AppStatus | null, message?: string) => {
    const before: Partial<FeedJob> = {
      app_status: job.app_status, claimed_by: job.claimed_by, applied_by: job.applied_by,
      applied_at: job.applied_at, app_updated_at: job.app_updated_at, app_notes: job.app_notes,
    };
    const now = new Date().toISOString();
    const after: Partial<FeedJob> = { app_status: status, app_updated_at: status ? now : null, seen: true };
    if (status === "claimed") after.claimed_by = me.email;
    if (status === "applied") Object.assign(after, { applied_by: me.email, applied_at: now });
    if (status === null) Object.assign(after, { claimed_by: null, applied_by: null, applied_at: null, app_notes: null });
    patch(job.id, after);
    try {
      await api.setStatus(job.id, status);
      if (!job.seen) await api.markSeen([job.id]).catch(() => undefined);
      refreshCounts();
      if (message) {
        toast(message, { label: "Undo", run: () => void act({ ...job, ...after }, before.app_status ?? null) });
      }
    } catch (e) {
      patch(job.id, before);
      toast(problem(e, "save that"));
    }
  }, [api, me.email, patch, refreshCounts, toast]);

  // Apply: open the posting, tell the other person you're on it, and ask when you come back.
  const startApply = useCallback((job: FeedJob) => {
    if (!job.seen) {
      patch(job.id, { seen: true });
      api.markSeen([job.id]).then(refreshCounts).catch(() => undefined);
    }
    const before = job.app_status;
    if (before !== null && before !== "shortlisted" && before !== "claimed") return;
    if (before !== "claimed" || job.claimed_by !== me.email) void act(job, "claimed");
    writePending({
      id: job.id, title: job.title, company: job.company,
      prev: before === "claimed" ? "shortlisted" : before, at: Date.now(),
    });
  }, [act, api, me.email, patch, refreshCounts]);

  useEffect(() => {
    const check = () => {
      if (document.visibilityState !== "visible") return;
      const pending = readPending();
      if (!pending) return;
      const age = Date.now() - pending.at;
      if (age > 6 * 3_600_000) writePending(null);
      else if (age > 1500) setAsking(pending);
    };
    check();
    document.addEventListener("visibilitychange", check);
    window.addEventListener("focus", check);
    return () => {
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("focus", check);
    };
  }, []);

  async function answer(applied: boolean) {
    const pending = asking;
    setAsking(null);
    writePending(null);
    if (!pending) return;
    const job = findJob(pending.id) ?? (await api.job(pending.id).catch(() => null));
    if (!job) return;
    if (applied) await act(job, "applied", "Marked applied");
    else if (job.app_status === "claimed" && job.claimed_by === me.email) await act(job, pending.prev);
  }

  // A tap on an alert's Shortlist or Skip button lands here as ?job=…&action=…
  useEffect(() => {
    if (!selectedId || (action !== "shortlist" && action !== "skip")) return;
    let alive = true;
    (async () => {
      const job = findJob(selectedId) ?? (await api.job(selectedId).catch(() => null));
      if (!alive || !job) return;
      if (job.app_status === null) {
        await act(job, action === "skip" ? "skipped" : "shortlisted", action === "skip" ? "Skipped" : "Shortlisted");
      }
      router.replace(`/?tab=${tab}&job=${selectedId}`, { scroll: false });
    })();
    return () => {
      alive = false;
    };
  }, [act, action, api, findJob, router, selectedId, tab]);

  useEffect(() => {
    let dismissed = false;
    try {
      dismissed = localStorage.getItem(NUDGE_KEY) === "1";
    } catch {
      /* ignore */
    }
    if (!dismissed && !api.demo && typeof Notification !== "undefined" && Notification.permission === "default") {
      setNudge(true);
    }
  }, [api.demo]);

  function dismissNudge() {
    setNudge(false);
    try {
      localStorage.setItem(NUDGE_KEY, "1");
    } catch {
      /* ignore */
    }
  }

  const open = useCallback((id: number) => {
    openedHere.current = true;
    router.push(`/?tab=${tab}&job=${id}`, { scroll: false });
  }, [router, tab]);

  const close = useCallback(() => {
    if (openedHere.current) {
      openedHere.current = false;
      router.back();
    } else {
      router.replace(`/?tab=${tab}`, { scroll: false });
    }
  }, [router, tab]);

  useEffect(() => {
    if (!selectedId) return;
    document.documentElement.dataset.sheet = "open";
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    window.addEventListener("keydown", onKey);
    return () => {
      delete document.documentElement.dataset.sheet;
      window.removeEventListener("keydown", onKey);
    };
  }, [close, selectedId]);

  function showArrivals() {
    setArrivals(0);
    if (tab !== "new") router.push("/?tab=new", { scroll: false });
    else void load({ markFresh: true });
  }

  async function markAllSeen() {
    try {
      const n = await api.markAllSeen();
      toast(n ? `Marked ${plural(n, "job")} as seen` : "Nothing new to mark");
      setJobs((list) => list.map((j) => ({ ...j, seen: true })));
      refreshCounts();
    } catch (e) {
      toast(problem(e, "mark the jobs as seen"));
    }
  }

  const info = tabInfo(tab);
  const filtering = Boolean(query.trim() || place || stage);

  return (
    <Frame page="feed" tab={tab}>
      <div className="feed" data-has-detail={selectedId ? "" : undefined}>
        <section className="list-pane" aria-labelledby="list-title">
          <div className="list-head">
            <h1 id="list-title" className="list-title">{info.label}</h1>
            {tab === "new" && jobs.some((j) => !j.seen) && (
              <button type="button" className="btn btn-small btn-quiet" onClick={markAllSeen}>Mark all as seen</button>
            )}
          </div>

          <div className="filters">
            <label className="field field-search">
              <span className="visually-hidden">Search role or company</span>
              <input type="search" placeholder="Search role or company" value={search}
                onChange={(e) => setSearch(e.target.value)} />
            </label>
            <label className="field field-inline">
              <span className="visually-hidden">Place</span>
              <select value={place} onChange={(e) => setPlace(e.target.value as Place)}>
                {PLACES.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
              </select>
            </label>
            <label className="field field-inline">
              <span className="visually-hidden">Order</span>
              <select value={sort} onChange={(e) => setSorts({ ...sorts, [tab]: e.target.value as Sort })}>
                {SORTS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
              </select>
            </label>
          </div>

          {tab === "applied" && (
            <div className="stages" role="group" aria-label="Stage">
              <button type="button" className="stage" aria-pressed={stage === null} onClick={() => setStage(null)}>Every stage</button>
              {PIPELINE.map((s) => (
                <button type="button" key={s} className="stage" aria-pressed={stage === s} onClick={() => setStage(s)}>
                  {STATUS_LABEL[s]}
                </button>
              ))}
            </div>
          )}

          {nudge && (
            <div className="nudge">
              <p>Get an alert on this device the moment a top match appears.</p>
              <div className="nudge-actions">
                <AlertsToggle prominent />
                <button type="button" className="btn btn-quiet" onClick={dismissNudge}>Not now</button>
              </div>
            </div>
          )}

          {arrivals > 0 && (
            <div className="arrivals" role="status">
              <p>{plural(arrivals, "new job")} found just now.</p>
              <button type="button" className="btn btn-small btn-primary" onClick={showArrivals}>
                Show {arrivals === 1 ? "it" : "them"}
              </button>
            </div>
          )}

          {loadError && (
            <div className="list-message" role="alert">
              <p>{loadError}</p>
              <button type="button" className="btn" onClick={() => void load()}>Try again</button>
            </div>
          )}

          {!loadError && !loading && jobs.length === 0 && (
            <div className="list-message">
              <p>{filtering ? "No jobs in this list match the search or place you picked." : info.empty}</p>
              {filtering && (
                <button type="button" className="btn" onClick={() => {
                  setSearch("");
                  setPlace("");
                  setStage(null);
                }}>Clear the search and place</button>
              )}
            </div>
          )}

          <ol className="rows" aria-busy={loading || undefined}>
            {jobs.map((job) => (
              <JobRow key={job.id} job={job} selected={job.id === selectedId} fresh={fresh.has(job.id)}
                onOpen={open} onStart={startApply} onAct={act} />
            ))}
          </ol>

          {loading && jobs.length === 0 && !loadError && <p className="list-message quiet-note">Loading jobs…</p>}
          {hasMore && (
            <div className="list-more">
              <button type="button" className="btn" onClick={() => void load({ append: true })}>Show {PAGE} more</button>
            </div>
          )}
        </section>

        <aside className="detail-pane" aria-label="Job details">
          {selectedId ? (
            <JobDetailPanel id={selectedId} job={selected} missing={missing} onClose={close} onStart={startApply} onAct={act} />
          ) : (
            <div className="detail-empty">
              <p>Pick a job to see why it matched, its cutoffs, the selection steps and every place it&apos;s listed.</p>
            </div>
          )}
        </aside>
      </div>

      {asking && (
        <div className="ask" role="dialog" aria-modal="false" aria-labelledby="ask-text">
          <p id="ask-text">Did you apply for <strong>{asking.title}</strong> at {asking.company}?</p>
          <div className="ask-actions">
            <button type="button" className="btn btn-primary" onClick={() => void answer(true)}>Yes, mark applied</button>
            <button type="button" className="btn" onClick={() => void answer(false)}>Not yet</button>
          </div>
        </div>
      )}
    </Frame>
  );
}
