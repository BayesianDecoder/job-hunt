"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { CoverageReport, SourceFamily } from "@/lib/types";
import { problem } from "@/lib/api";
import { humanize, plural } from "@/lib/labels";
import { ago, minutesSince, shortDate, timeOfDay } from "@/lib/time";
import { useApp } from "./app";
import { Frame } from "./Frame";

const CHECKS: { group: string; name: string; every: string; minutes: number }[] = [
  { group: "fast", name: "Company careers pages and Google Alerts", every: "Every 15 minutes", minutes: 15 },
  { group: "boards", name: "Job boards: LinkedIn, Naukri, Indeed, Glassdoor, Google Jobs", every: "Every hour", minutes: 60 },
  { group: "slow", name: "Web search and finding new careers pages", every: "Every 3 hours", minutes: 180 },
];

const FAMILY: Record<string, string> = {
  "careers:greenhouse": "Greenhouse careers pages",
  "careers:lever": "Lever careers pages",
  "careers:ashby": "Ashby careers pages",
  "careers:workday": "Workday careers pages",
  "board:linkedin": "LinkedIn jobs",
  "board:naukri": "Naukri",
  "board:indeed": "Indeed",
  "board:glassdoor": "Glassdoor",
  "board:google": "Google Jobs",
  alerts: "Google Alerts (LinkedIn posts, Wellfound)",
  tavily: "Tavily web search",
};

const ATS_ORDER = ["greenhouse", "lever", "ashby", "workday"];

function familyName(family: string) {
  return FAMILY[family] ?? humanize(family.replace(/:/g, " "));
}

/** "board:linkedin:ai_ml:bengaluru" → "LinkedIn search ai ml, Bengaluru" */
function searchName(key: string) {
  const [kind, a, b, c] = key.split(":");
  if (kind === "careers") return `${humanize(b ?? a ?? "")} careers page (${humanize(a ?? "")})`;
  if (kind === "board") return `${familyName(`board:${a}`)} search "${(b ?? "").replace(/_/g, " ")}"${c ? `, ${humanize(c)}` : ""}`;
  if (kind === "alerts") return "A Google Alerts feed";
  if (kind === "tavily") return `Web search "${(a ?? "").replace(/[_-]/g, " ")}"`;
  return key;
}

function checkState(lastRun: string | undefined, every: number) {
  const minutes = minutesSince(lastRun);
  if (minutes === null) return { text: "Not run yet", tone: "warn" };
  if (minutes > every * 2.5 + 10) return { text: "Late", tone: "warn" };
  return { text: "On time", tone: "ok" };
}

export function Coverage() {
  const { api } = useApp();
  const [report, setReport] = useState<CoverageReport | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const load = () => api.coverage().then((r) => {
      setReport(r);
      setError("");
    }).catch((e) => setError(problem(e, "load the coverage report")));
    load();
    const timer = setInterval(() => document.visibilityState === "visible" && load(), 60_000);
    return () => clearInterval(timer);
  }, [api]);

  return (
    <Frame page="coverage">
      <div className="page">
        <h1 className="page-title">Coverage</h1>
        <p className="page-intro">Whether every check is running on time, and what each source found in the last 24
          hours. If this page looks healthy, the lists are complete.</p>
        {error && <p className="form-error" role="alert">{error}</p>}
        {!report && !error && <p className="quiet-note">Loading…</p>}
        {report && <Report report={report} />}
      </div>
    </Frame>
  );
}

function Report({ report }: { report: CoverageReport }) {
  const sources = [...report.sources].sort((a, b) => familyName(a.family).localeCompare(familyName(b.family)));
  const totals = sources.reduce(
    (t, s) => ({ fetched: t.fetched + s.fetched, fresh: t.fresh + s.new_jobs, senior: t.senior + s.dropped_senior }),
    { fetched: 0, fresh: 0, senior: 0 },
  );
  const { companies, jobs } = report;
  const feeds = ATS_ORDER.filter((a) => companies.by_ats[a]).map((a) => `${humanize(a)} ${companies.by_ats[a]}`);
  const noFeed = companies.by_ats.unknown ?? 0;
  const unchecked = companies.by_ats.not_checked ?? 0;

  return (
    <>
      <section className="report-section">
        <h2>Checks</h2>
        <div className="table-scroll">
          <table className="table">
            <thead><tr><th scope="col">Check</th><th scope="col">Runs</th><th scope="col">Last run</th><th scope="col">State</th></tr></thead>
            <tbody>
              {CHECKS.map((c) => {
                const last = report.groups[c.group];
                const state = checkState(last, c.minutes);
                return (
                  <tr key={c.group}>
                    <th scope="row">{c.name}</th>
                    <td>{c.every}</td>
                    <td>{last ? ago(last) : "Never"}</td>
                    <td data-tone={state.tone}>{state.text}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="quiet-note">GitHub sometimes starts scheduled runs late. If a check stays late for more than an
          hour, open the repository&apos;s Actions tab and run it by hand; the next run picks up everything it missed.</p>
      </section>

      <section className="report-section">
        <h2>Sources in the last 24 hours</h2>
        {sources.length === 0 ? <p>No source has run in the last 24 hours.</p> : (
          <div className="table-scroll">
            <table className="table table-numbers">
              <thead>
                <tr><th scope="col">Source</th><th scope="col">Searches</th><th scope="col">Failed</th>
                  <th scope="col">Jobs read</th><th scope="col">New</th><th scope="col">Senior, skipped</th>
                  <th scope="col">Last success</th></tr>
              </thead>
              <tbody>
                {sources.map((s: SourceFamily) => (
                  <tr key={s.family}>
                    <th scope="row">{familyName(s.family)}</th>
                    <td>{s.runs.toLocaleString("en-IN")}</td>
                    <td data-tone={s.failed ? (s.failed === s.runs ? "bad" : "warn") : undefined}>{s.failed.toLocaleString("en-IN")}</td>
                    <td>{s.fetched.toLocaleString("en-IN")}</td>
                    <td>{s.new_jobs.toLocaleString("en-IN")}</td>
                    <td>{s.dropped_senior.toLocaleString("en-IN")}</td>
                    <td>{s.last_ok ? ago(s.last_ok) : "None today"}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr><th scope="row">All sources</th><td /><td />
                  <td>{totals.fetched.toLocaleString("en-IN")}</td><td>{totals.fresh.toLocaleString("en-IN")}</td>
                  <td>{totals.senior.toLocaleString("en-IN")}</td><td /></tr>
              </tfoot>
            </table>
          </div>
        )}
        <p className="quiet-note">Jobs read counts every posting a source returned, including ones already in the list.
          New counts postings seen for the first time anywhere.</p>
      </section>

      <section className="report-section">
        <h2>Needs attention</h2>
        {report.problems.length === 0 ? <p>Nothing. Every search succeeded on its last try.</p> : (
          <ul className="plain-list problems">
            {report.problems.map((p) => (
              <li key={p.key}>
                <strong>{searchName(p.key)}</strong> failed {plural(p.failures, "time")} in a row
                {p.paused_until && minutesSince(p.paused_until)! < 0
                  ? `, paused until ${timeOfDay(p.paused_until)} to avoid being blocked` : ""}.
                {p.last_error && <span className="quiet-note"> Last error: {p.last_error}.</span>}
                {p.last_success_at && <span className="quiet-note"> Last worked {ago(p.last_success_at)}.</span>}
              </li>
            ))}
          </ul>
        )}
        <p className="quiet-note">A search that fails pauses itself for a while and then tries again, reaching back to
          its last success so the gap is filled. Failures on one board are normal; a source failing all day is not.</p>
      </section>

      <section className="report-section">
        <h2>Companies watched</h2>
        <p>{plural(companies.total, "company", "companies")} on the watchlist. {companies.with_feed.toLocaleString("en-IN")} have
          a careers feed that&apos;s read every 15 minutes{feeds.length ? ` (${feeds.join(", ")})` : ""}.
          {noFeed + unchecked > 0 && ` For the other ${(noFeed + unchecked).toLocaleString("en-IN")}, jobs come in through the job boards and search${unchecked ? `; ${unchecked.toLocaleString("en-IN")} of them haven't been checked for a feed yet` : ""}.`}</p>
        <p className="quiet-note">New companies are added by themselves when a board lists them for a role you want.</p>
      </section>

      <section className="report-section">
        <h2>Jobs</h2>
        <p>{jobs.main.toLocaleString("en-IN")} open in your lists, {jobs.other.toLocaleString("en-IN")} other roles,
          {" "}{jobs.filtered.toLocaleString("en-IN")} filtered out with a reason, {jobs.closed.toLocaleString("en-IN")} closed.
          {" "}{plural(jobs.found_24h, "job")} found in the last 24 hours.</p>
        <p>{report.notifications_24h.toLocaleString("en-IN")} alerts sent in the last 24 hours. AI scored
          {" "}{plural(report.llm_24h.calls, "job")}{report.llm_24h.failed ? `, and ${report.llm_24h.failed} failed` : ""}.</p>
      </section>

      <section className="report-section">
        <h2>Jobs the checks missed</h2>
        {report.misses.length === 0 ? (
          <p>None so far. Every link saved by hand was already in the list.</p>
        ) : (
          <>
            <p>Links saved by hand that the checks hadn&apos;t found. Each one points at a gap, usually a company to add
              to the watchlist.</p>
            <ul className="plain-list">
              {report.misses.map((m, i) => (
                <li key={`${m.job_id}-${i}`}>
                  {m.job_id ? <Link href={`/?tab=all&job=${m.job_id}`}>{m.title ?? "Saved link"}</Link> : (m.title ?? "Saved link")}
                  {m.company && m.company !== "Company not set" ? ` at ${m.company}` : ""}
                  <span className="quiet-note">, saved {shortDate(m.created_at)}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
      <p className="quiet-note">Updated {ago(report.generated_at)}. This page refreshes every minute.</p>
    </>
  );
}
