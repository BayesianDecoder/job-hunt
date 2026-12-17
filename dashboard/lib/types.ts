export type Tab = "new" | "top" | "all" | "shortlist" | "applied" | "other" | "filtered";
export type Sort = "newest" | "score" | "deadline" | "activity";
export type Place = "" | "bengaluru" | "chennai" | "remote" | "hybrid" | "elsewhere";
export type AppStatus = "shortlisted" | "claimed" | "applied" | "oa" | "interview" | "offer" | "rejected" | "skipped";

export interface JobLink {
  source: string;
  url: string;
}

/** One row of the `feed` view (see supabase/migrations/002_security.sql). */
export interface FeedJob {
  id: number;
  title: string;
  company: string;
  location: string | null;
  location_class: string;
  work_mode: string;
  posted_at: string | null;
  first_seen_at: string;
  last_seen_at: string;
  status: "open" | "closed" | "maybe_closed";
  apply_url: string | null;
  best_source: string | null;
  role_group: string | null;
  view: "main" | "other" | "filtered";
  flags: string[];
  filter_reasons: string[];
  screening_steps: string[];
  min_years: number | null;
  score: number | null;
  scored_by: "rules" | "llm" | "manual";
  llm_fit: number | null;
  llm_reason: string | null;
  notify_ok: boolean;
  extra: Record<string, unknown>;
  app_status: AppStatus | null;
  claimed_by: string | null;
  applied_by: string | null;
  applied_at: string | null;
  skip_reason: string | null;
  app_notes: string | null;
  seen: boolean;
  links: JobLink[];
  listed_at: string;
  deadline: string | null;
  app_updated_at: string | null;
}

export interface JobEvent {
  id: number;
  kind: string;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface JobDetail {
  description: string | null;
  events: JobEvent[];
}

export type Counts = Record<Tab, number>;

export interface ListQuery {
  tab: Tab;
  search?: string;
  place?: Place;
  sort?: Sort;
  app?: AppStatus | null;
  offset?: number;
  limit?: number;
}

export interface Health {
  last_check: string | null;
  groups: Record<string, string>;
  failing: number;
}

export interface SourceFamily {
  family: string;
  runs: number;
  failed: number;
  fetched: number;
  new_jobs: number;
  dropped_senior: number;
  last_ok: string | null;
  last_error: string | null;
}

export interface Problem {
  key: string;
  failures: number;
  paused_until: string | null;
  last_error: string | null;
  last_success_at: string | null;
}

export interface Miss {
  job_id: number | null;
  url: string | null;
  title: string | null;
  company: string | null;
  created_at: string;
}

export interface CoverageReport {
  generated_at: string;
  groups: Record<string, string>;
  sources: SourceFamily[];
  problems: Problem[];
  companies: { total: number; with_feed: number; by_ats: Record<string, number> };
  jobs: { main: number; other: number; filtered: number; closed: number; found_24h: number };
  misses: Miss[];
  notifications_24h: number;
  llm_24h: { calls: number; failed: number };
}

export interface Person {
  email: string;
  name: string;
  role: "admin" | "member";
}

export interface NewJobInput {
  url: string;
  title?: string;
  company?: string;
  text?: string;
}

export interface PushKeys {
  endpoint: string;
  p256dh: string;
  auth: string;
}

export interface LiveHandlers {
  onJob: (job: { id: number; view: string }) => void;
  onApplication: (jobId: number) => void;
}

/** Everything the screens need from the backend. Two versions: Supabase, and a demo with made-up jobs. */
export interface Api {
  demo: boolean;
  currentEmail(): Promise<string | null>;
  onAuthChange(callback: (email: string | null) => void): () => void;
  sendSignInLink(email: string): Promise<void>;
  signOut(): Promise<void>;
  isAllowed(): Promise<boolean>;
  people(): Promise<Person[]>;
  counts(): Promise<Counts>;
  list(query: ListQuery): Promise<FeedJob[]>;
  job(id: number): Promise<FeedJob | null>;
  detail(id: number): Promise<JobDetail>;
  markSeen(ids: number[]): Promise<void>;
  markAllSeen(): Promise<number>;
  setStatus(id: number, status: AppStatus | null): Promise<void>;
  saveNotes(id: number, notes: string): Promise<void>;
  findByUrl(url: string): Promise<number | null>;
  addJob(input: NewJobInput): Promise<number>;
  health(): Promise<Health>;
  coverage(): Promise<CoverageReport>;
  live(handlers: LiveHandlers): () => void;
  savePush(keys: PushKeys): Promise<void>;
  deletePush(endpoint: string): Promise<void>;
}
