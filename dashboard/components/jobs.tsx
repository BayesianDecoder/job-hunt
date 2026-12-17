"use client";

import { useState, type MouseEvent } from "react";
import type { FeedJob } from "@/lib/types";
import { applyLabel, placeText, scoreBand, sortedFlags, STATUS_LABEL } from "@/lib/labels";
import { ago, dateTime, deadlineInfo } from "@/lib/time";
import { useApp } from "./app";

export type Act = (job: FeedJob, status: FeedJob["app_status"], message?: string) => void;

const AFTER_APPLYING = new Set(["applied", "oa", "interview", "offer", "rejected"]);

/** The main button: opens the real application page and tells the other person you're on it. */
export function ApplyButton({ job, onStart }: { job: FeedJob; onStart: (job: FeedJob) => void }) {
  const { me, who } = useApp();
  const [confirming, setConfirming] = useState(false);
  const url = job.apply_url || job.links[0]?.url;
  if (!url) return <span className="quiet-note">No link saved</span>;

  const done = job.app_status !== null && AFTER_APPLYING.has(job.app_status);
  const othersClaim = job.app_status === "claimed" && job.claimed_by && job.claimed_by !== me.email;

  if (confirming) {
    return (
      <span className="confirm" role="group" aria-label="Someone else is applying">
        <span className="confirm-text">{who(job.claimed_by)} started applying {ago(job.app_updated_at)}.</span>
        <a className="btn btn-primary" href={url} target="_blank" rel="noopener noreferrer"
          onClick={() => {
            setConfirming(false);
            onStart(job);
          }}>Open anyway</a>
        <button type="button" className="btn btn-quiet" onClick={() => setConfirming(false)}>Cancel</button>
      </span>
    );
  }

  const click = (e: MouseEvent) => {
    if (othersClaim) {
      e.preventDefault();
      setConfirming(true);
      return;
    }
    onStart(job);
  };
  return (
    <a className={done ? "btn" : "btn btn-primary"} href={url} target="_blank" rel="noopener noreferrer" onClick={click}>
      {done ? "Open the posting" : applyLabel(job.best_source)}
    </a>
  );
}

/** One sentence about where this job stands between the two of you. */
export function statusLine(job: FeedJob, who: (email: string | null) => string): string | null {
  const s = job.app_status;
  if (!s) return null;
  if (s === "claimed") {
    const name = who(job.claimed_by);
    return `${name === "You" ? "You" : name} started applying ${ago(job.app_updated_at)}.`;
  }
  if (s === "applied") {
    const name = who(job.applied_by);
    return `${name === "You" ? "You" : name} applied ${ago(job.applied_at)}.`;
  }
  if (s === "shortlisted") return "Shortlisted.";
  if (s === "skipped") return "Skipped.";
  return `${STATUS_LABEL[s]}, updated ${ago(job.app_updated_at)}.`;
}

export function JobRow({ job, selected, fresh, onOpen, onStart, onAct }: {
  job: FeedJob;
  selected: boolean;
  fresh: boolean;
  onOpen: (id: number) => void;
  onStart: (job: FeedJob) => void;
  onAct: Act;
}) {
  const { who } = useApp();
  const band = scoreBand(job.score);
  const flags = sortedFlags(job.flags).slice(0, 4);
  const deadline = deadlineInfo(job.deadline);
  const status = statusLine(job, who);
  const when = job.posted_at ? `Posted ${dateTime(job.posted_at)}` : `Found ${dateTime(job.first_seen_at)}; the posting has no date`;

  const openRow = (e: MouseEvent<HTMLLIElement>) => {
    const target = e.target as HTMLElement;
    if (target.closest("a, button, select, input, textarea")) return;
    if (window.getSelection()?.toString()) return;
    onOpen(job.id);
  };

  return (
    <li className="row" onClick={openRow} data-unseen={!job.seen || undefined} data-fresh={fresh || undefined}
      data-done={job.app_status === "skipped" || job.status === "closed" || undefined}
      aria-current={selected || undefined}>
      <div className="margin">
        <span className="score" data-band={band} title={job.score === null ? "Not scored yet" : `Match ${Math.round(job.score)} of 100`}>
          {job.score === null ? "–" : Math.round(job.score)}
        </span>
      </div>
      <div className="row-body">
        <div className="row-head">
          <h3 className="row-title">
            <a href={`/?job=${job.id}`} onClick={(e) => {
              e.preventDefault();
              onOpen(job.id);
            }}><span className="title-text">{job.title}</span></a>
          </h3>
          <time className="row-when" dateTime={job.listed_at} title={when}>{ago(job.listed_at)}</time>
        </div>
        <p className="row-company">{job.company}</p>
        <p className="row-place">{placeText(job)}</p>
        {job.view === "filtered" && job.filter_reasons.length > 0 && (
          <p className="row-reason">Filtered out: {job.filter_reasons.join("; ")}.</p>
        )}
        {job.status !== "open" && (
          <p className="row-reason">{job.status === "closed" ? "The posting has closed." : "Not seen for three weeks; it may have closed."}</p>
        )}
        {(flags.length > 0 || deadline) && (
          <ul className="flags" aria-label="Notes on this job">
            {deadline && <li className="flag" data-tone={deadline.urgent ? "bad" : "plain"}>{deadline.text}</li>}
            {flags.map((f) => <li key={f.label} className="flag" data-tone={f.tone}>{f.label}</li>)}
          </ul>
        )}
        {status && <p className="row-status" data-status={job.app_status}>{status}</p>}
        <div className="row-actions">
          {!(job.app_status && AFTER_APPLYING.has(job.app_status)) && <ApplyButton job={job} onStart={onStart} />}
          {job.app_status === null && (
            <>
              <button type="button" className="btn" onClick={() => onAct(job, "shortlisted", "Shortlisted")}>Shortlist</button>
              <button type="button" className="btn btn-quiet" onClick={() => onAct(job, "skipped", "Skipped")}>Skip</button>
            </>
          )}
        </div>
      </div>
    </li>
  );
}
