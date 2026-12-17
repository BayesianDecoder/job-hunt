"use client";

import { useEffect, useRef, useState } from "react";
import type { AppStatus, FeedJob, JobDetail as Detail, JobEvent } from "@/lib/types";
import { problem } from "@/lib/api";
import {
  placeText, roleGroupLabel, scoreBand, sortedFlags, sourceName, STATUS_LABEL, stepLabel,
} from "@/lib/labels";
import { ago, dateTime, deadlineInfo } from "@/lib/time";
import { useApp } from "./app";
import { ApplyButton, statusLine, type Act } from "./jobs";

const STATUS_ORDER: AppStatus[] = ["shortlisted", "claimed", "applied", "oa", "interview", "offer", "rejected", "skipped"];
const LONG = 1400;

function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function host(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

function experience(minYears: number | null): string {
  if (minYears === null) return "Experience isn't stated.";
  if (minYears === 0) return "Freshers welcome.";
  return `Asks for ${minYears} year${minYears === 1 ? "" : "s"} of experience.`;
}

function eventText(e: JobEvent, who: (email: string | null) => string): string {
  const by = text(e.detail?.by);
  switch (e.kind) {
    case "new": return `Found on ${sourceName(text(e.detail?.source))}`;
    case "updated": return "The posting changed";
    case "reopened": return "Reopened after closing";
    case "closed": return "Closed on the company site";
    case "maybe_closed": return "Not seen for three weeks; may have closed";
    case "manual_add": return `${by ? who(by) : "Someone"} saved the link${e.detail?.known ? " (it was already in the list)" : ""}`;
    case "llm_scored": return "Scored by AI";
    default: return e.kind;
  }
}

export function JobDetailPanel({ id, job, missing, onClose, onStart, onAct }: {
  id: number;
  job: FeedJob | null;
  missing: boolean;
  onClose: () => void;
  onStart: (job: FeedJob) => void;
  onAct: Act;
}) {
  const { api, who, toast } = useApp();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [fullText, setFullText] = useState(false);
  const [notes, setNotes] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let alive = true;
    setDetail(null);
    setFullText(false);
    api.detail(id).then((d) => alive && setDetail(d)).catch(() => alive && setDetail({ description: null, events: [] }));
    return () => {
      alive = false;
    };
  }, [api, id]);

  useEffect(() => {
    setNotes(job?.app_notes ?? "");
  }, [job?.id, job?.app_notes]);

  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [id, Boolean(job)]);

  const back = (
    <div className="detail-bar">
      <button type="button" className="btn btn-quiet back" onClick={onClose}>
        <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16"><path d="M10 3 5 8l5 5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
        Back to the list
      </button>
    </div>
  );

  if (!job) {
    return (
      <article className="detail">
        {back}
        <div className="detail-sheet"><div className="detail-margin" /><div className="detail-main">
          <p className="quiet-note" ref={heading} tabIndex={-1}>{missing ? "This job isn't in the list anymore." : "Opening the job…"}</p>
        </div></div>
      </article>
    );
  }

  const extra = job.extra ?? {};
  const skills = Array.isArray(extra.skills_matched) ? (extra.skills_matched as string[]) : [];
  const cgpa = num(extra.cgpa_cutoff);
  const school = num(extra.school_percent_cutoff);
  const degree = num(extra.graduation_percent_cutoff);
  const howToApply = text(extra.how_to_apply);
  const deadline = deadlineInfo(job.deadline);
  const group = roleGroupLabel(job.role_group);
  const flags = sortedFlags(job.flags);
  const status = statusLine(job, who);
  const description = detail?.description?.trim() ?? "";
  const longText = description.length > LONG;

  async function saveNotes() {
    if (!job || notes.trim() === (job.app_notes ?? "").trim()) return;
    try {
      await api.saveNotes(job.id, notes);
      toast("Note saved");
    } catch (e) {
      toast(problem(e, "save the note"));
    }
  }

  return (
    <article className="detail" aria-labelledby="detail-title">
      {back}
      <div className="detail-sheet">
        <div className="detail-margin">
          <span className="score score-large" data-band={scoreBand(job.score)}>
            {job.score === null ? "–" : Math.round(job.score)}
          </span>
          <span className="margin-note">{job.score === null ? "not scored" : "match"}</span>
        </div>
        <div className="detail-main">
          {job.view === "filtered" && (
            <p className="detail-alert">Filtered out: {job.filter_reasons.join("; ") || "no reason recorded"}. You can still
              apply or shortlist it.</p>
          )}
          {job.status !== "open" && (
            <p className="detail-alert">{job.status === "closed"
              ? `The posting closed. It was last seen ${ago(job.last_seen_at)}.`
              : `Not seen for three weeks (last seen ${ago(job.last_seen_at)}); it may have closed.`}</p>
          )}

          <header className="detail-head">
            <h2 id="detail-title" className="detail-title" ref={heading} tabIndex={-1}>
              <span className="title-text" data-unseen={!job.seen || undefined}>{job.title}</span>
            </h2>
            <p className="detail-company">{job.company}</p>
            <p className="detail-place">
              {placeText(job)}. {job.posted_at ? `Posted ${ago(job.posted_at)}` : `Found ${ago(job.first_seen_at)}`}.
            </p>
          </header>

          <div className="detail-actions">
            <ApplyButton job={job} onStart={onStart} />
            {job.app_status === null && (
              <>
                <button type="button" className="btn" onClick={() => onAct(job, "shortlisted", "Shortlisted")}>Shortlist</button>
                <button type="button" className="btn btn-quiet" onClick={() => onAct(job, "skipped", "Skipped")}>Skip</button>
              </>
            )}
          </div>

          <div className="detail-status">
            {status && <p className="row-status" data-status={job.app_status}>{status}</p>}
            <label className="field field-inline">
              <span className="field-label">Stage</span>
              <select value={job.app_status ?? ""} onChange={(e) => {
                const value = (e.target.value || null) as AppStatus | null;
                onAct(job, value, value ? `Moved to ${STATUS_LABEL[value]}` : "Moved back to the list");
              }}>
                <option value="">Not started</option>
                {STATUS_ORDER.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
              </select>
            </label>
          </div>

          {job.app_status && (
            <label className="field">
              <span className="field-label">Notes for both of you</span>
              <textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} onBlur={saveNotes}
                placeholder="Referral asked, test date, login used…" />
            </label>
          )}

          <section className="detail-section">
            <h3>Why it&apos;s on the list</h3>
            {job.llm_reason && <p>{job.llm_reason}</p>}
            {group && <p>Role group: {group}.</p>}
            {skills.length > 0 && <p>Skills it asks for that you have: {skills.join(", ")}.</p>}
            <p className="quiet-note">{job.score === null
              ? "Saved by hand, so it hasn't been scored."
              : `Scored ${Math.round(job.score)} of 100 by ${job.scored_by === "llm" ? "AI" : "keyword rules"}, adjusted for location and how fresh the posting is.`}</p>
          </section>

          <section className="detail-section">
            <h3>Eligibility</h3>
            <ul className="plain-list">
              <li>{experience(job.min_years)}</li>
              {cgpa !== null && <li>CGPA {cgpa} or above.</li>}
              {school !== null && <li>{school}% or above in 10th and 12th.</li>}
              {degree !== null && <li>{degree}% or above in the degree. Check this one against your transcript.</li>}
              {flags.filter((f) => f.tone !== "plain" && f.label !== "Freshers welcome")
                .map((f) => <li key={f.label} data-tone={f.tone}>{f.label === "2027 batch" ? "Open to the 2027 batch" : f.label}.</li>)}
              {deadline && <li data-tone={deadline.urgent ? "bad" : undefined}>{deadline.text}.</li>}
            </ul>
          </section>

          {(job.screening_steps.length > 0 || howToApply) && (
            <section className="detail-section">
              <h3>How the selection works</h3>
              {job.screening_steps.length > 0 && (
                <ol className="steps">{job.screening_steps.map((s) => <li key={s}>{stepLabel(s)}</li>)}</ol>
              )}
              {howToApply && <p>How to apply: {howToApply}</p>}
            </section>
          )}

          <section className="detail-section">
            <h3>Where it&apos;s listed</h3>
            <ul className="plain-list links">
              {job.links.map((l) => (
                <li key={l.url}>
                  <a href={l.url} target="_blank" rel="noopener noreferrer">{capitalize(sourceName(l.source).replace(/^(the|a) /, ""))}</a>
                  <span className="quiet-note"> {host(l.url)}</span>
                </li>
              ))}
            </ul>
          </section>

          <section className="detail-section">
            <h3>Description</h3>
            {detail === null && <p className="quiet-note">Loading…</p>}
            {detail !== null && !description && <p className="quiet-note">No description was saved. Open the posting to read it.</p>}
            {description && (
              <>
                <div className="description">{longText && !fullText ? `${description.slice(0, LONG).trimEnd()}…` : description}</div>
                {longText && (
                  <button type="button" className="btn btn-quiet" onClick={() => setFullText(!fullText)}>
                    {fullText ? "Show less" : "Show the full description"}
                  </button>
                )}
              </>
            )}
          </section>

          {detail && detail.events.length > 0 && (
            <section className="detail-section">
              <h3>History</h3>
              <ol className="history">
                {detail.events.map((e) => (
                  <li key={e.id}><time dateTime={e.created_at}>{dateTime(e.created_at)}</time> {eventText(e, who)}</li>
                ))}
              </ol>
            </section>
          )}
        </div>
      </div>
    </article>
  );
}
