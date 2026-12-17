/* Made-up jobs at made-up companies, so the dashboard can be tried with no database (npm run demo). */
import type {
  Api, AppStatus, CoverageReport, Counts, FeedJob, Health, JobDetail, ListQuery, LiveHandlers, NewJobInput,
  Person, Tab,
} from "./types";
import { PIPELINE, TOP_SCORE } from "./labels";

const ME = "vijay@example.com";
const PARTNER = "partner@example.com";
const H = 3_600_000;
const at = (hoursAgo: number) => new Date(Date.now() - hoursAgo * H).toISOString();
const inDays = (days: number) => new Date(Date.now() + days * 24 * H).toISOString().slice(0, 10);

let nextId = 1;
function job(p: Partial<FeedJob> & { title: string; company: string; hours: number; source: string }): FeedJob {
  const id = nextId++;
  const slug = p.company.toLowerCase().replace(/[^a-z]+/g, "-");
  const url = ["greenhouse", "lever", "ashby", "workday"].includes(p.source)
    ? `https://example.com/${slug}/careers/${id}`
    : `https://example.com/${p.source}/jobs/${id}`;
  const { hours, source, ...rest } = p;
  return {
    id, location: null, location_class: "bengaluru", work_mode: "onsite", posted_at: at(hours),
    first_seen_at: at(Math.max(0, hours - 0.2)), last_seen_at: at(0.3), status: "open", apply_url: url,
    best_source: source, role_group: "ai_ml_engineering", view: "main", flags: [], filter_reasons: [],
    screening_steps: [], min_years: 0, score: 70, scored_by: "llm", llm_fit: null, llm_reason: null,
    notify_ok: false, extra: {}, app_status: null, claimed_by: null, applied_by: null, applied_at: null,
    skip_reason: null, app_notes: null, seen: true, links: [{ source, url }], listed_at: at(hours),
    deadline: null, app_updated_at: null, ...rest,
  };
}

const JOBS: FeedJob[] = [
  job({ title: "Machine Learning Engineer", company: "Kaveri Labs", hours: 1.6, source: "greenhouse",
    location: "Bengaluru", work_mode: "hybrid", score: 88, seen: false, flags: ["fresher_friendly", "batch_2027"],
    screening_steps: ["online_assessment", "interview_rounds"],
    llm_reason: "Entry-level ML role on PyTorch and LLM fine-tuning; close to your multi-agent and RAG work.",
    links: [{ source: "greenhouse", url: "https://example.com/kaveri-labs/careers/1" },
      { source: "linkedin", url: "https://example.com/linkedin/jobs/1" }] }),
  job({ title: "AI Engineer, LLM Agents", company: "Tessellate AI", hours: 4.5, source: "linkedin",
    location: "Bengaluru, Karnataka, India", score: 84, seen: false, role_group: "genai_llm_agents",
    flags: ["fresher_friendly"], screening_steps: ["take_home_assignment"],
    llm_reason: "Builds LangGraph agents for enterprise workflows; asks for exactly the agent and evaluation skills you have." }),
  job({ title: "Member of Technical Staff", company: "Pallavi Systems", hours: 3, source: "ashby",
    location: "Remote", location_class: "remote_india", work_mode: "remote", score: 81, seen: false,
    role_group: "sde", flags: ["batch_2027"], app_status: "claimed", claimed_by: PARTNER, app_updated_at: at(0.4),
    llm_reason: "Generalist engineering role on an AI developer platform, hiring 2027 graduates." }),
  job({ title: "Forward Deployed Engineer", company: "Ashwin Analytics", hours: 8.7, source: "lever",
    location: "Bengaluru", score: 79, seen: false, role_group: "fde_solutions", screening_steps: ["coding_test", "interview_rounds"],
    llm_reason: "Customer-facing build role deploying their AI platform; your client internship work is relevant." }),
  job({ title: "Data Scientist, Manufacturing", company: "Nilgiri Robotics", hours: 27, source: "naukri",
    location: "Chennai", location_class: "chennai", score: 77, role_group: "industrial_physical_ai",
    flags: ["asks_1_year"], min_years: 1, screening_steps: ["aptitude_test"], deadline: inDays(2),
    extra: { deadline: inDays(2) },
    llm_reason: "Predictive maintenance on factory sensor data; mechanical background is a plus here." }),
  job({ title: "Software Engineer, AI Platform", company: "Konark Fintech", hours: 6, source: "linkedin",
    location: "Bengaluru", work_mode: "hybrid", score: 68, seen: false, role_group: "sde", flags: ["branch_cs_only"],
    llm_reason: "Backend role on model serving; the posting asks for CS/IT branches." }),
  job({ title: "Hiring freshers for GenAI roles", company: "Deccan AI Studio", hours: 3.8, source: "linkedin_post",
    location: null, location_class: "india_unspecified", score: 66, seen: false, role_group: "genai_llm_agents",
    flags: ["recruiter_post", "fresher_friendly"], posted_at: null, scored_by: "llm",
    extra: { how_to_apply: "Email your resume to the address in the post, subject line 'GenAI Fresher'." },
    llm_reason: "Recruiter post for GenAI freshers; no location given." }),
  job({ title: "MLOps Engineer", company: "Sahyadri Cloud", hours: 30, source: "greenhouse",
    location: "Bengaluru", work_mode: "hybrid", score: 72, role_group: "mlops_ai_infra", app_status: "shortlisted",
    app_updated_at: at(20), deadline: inDays(3), extra: { deadline: inDays(3) },
    llm_reason: "Kubernetes and model monitoring; matches your AWS Bedrock deployment experience." }),
  job({ title: "Graduate Engineer Trainee, Computer Vision", company: "Coromandel Motors", hours: 50,
    source: "workday", location: "Chennai", location_class: "chennai", score: 74, role_group: "industrial_physical_ai",
    flags: ["service_bond", "batch_2027"], screening_steps: ["aptitude_test", "interview_rounds"],
    llm_reason: "Vision inspection on the assembly line; trainee programme with a two-year bond." }),
  job({ title: "AI Product Analyst", company: "Marina Health", hours: 52, source: "indeed",
    location: "Chennai", location_class: "chennai", work_mode: "hybrid", score: 63, role_group: "ai_product" }),
  job({ title: "Prompt Engineer", company: "Vindhya Media", hours: 60, source: "glassdoor",
    location: "Mumbai", location_class: "other_india", score: 52, role_group: "genai_llm_agents" }),
  job({ title: "Applied Scientist I", company: "Hampi Research", hours: 80, source: "lever", score: 74,
    role_group: "research", app_status: "oa", applied_by: PARTNER, applied_at: at(70), app_updated_at: at(10),
    app_notes: "Online test link came by email, due Friday.", screening_steps: ["online_assessment"] }),
  job({ title: "AI Research Engineer", company: "Godavari Robotics", hours: 140, source: "ashby", score: 80,
    role_group: "research", app_status: "interview", applied_by: ME, applied_at: at(130), app_updated_at: at(30) }),
  job({ title: "Data Engineer", company: "Tapti Logistics", hours: 200, source: "naukri", score: 61,
    role_group: "data_engineering_analytics", app_status: "rejected", applied_by: PARTNER, applied_at: at(190),
    app_updated_at: at(48) }),
  job({ title: "QA Engineer, ML Systems", company: "Konark Fintech", hours: 9, source: "linkedin", score: 48,
    view: "other", role_group: "qa_testing", seen: false }),
  job({ title: "AI Data Annotation Specialist", company: "Sindhu Data Works", hours: 20, source: "naukri",
    score: 39, view: "other", role_group: "ai_data_ops" }),
  job({ title: "Data Scientist", company: "Godavari Bank", hours: 12, source: "linkedin", location: "Hyderabad",
    location_class: "other_india", score: 58, view: "filtered", role_group: "data_science",
    filter_reasons: ["CGPA cutoff 8"] }),
  job({ title: "ML Engineer", company: "Narmada Labs", hours: 15, source: "lever", location: "San Francisco, CA",
    location_class: "outside_india", score: 70, view: "filtered", filter_reasons: ["Outside India (on-site)"] }),
];

const DESCRIPTION = "This is a made-up posting for trying the dashboard. A real job shows the first part of " +
  "its description here.\n\nWhat you'll do: build and ship models, write evaluation pipelines, and work " +
  "with the people who use them.\n\nWho we're looking for: 2026 or 2027 graduates with Python, one ML " +
  "framework and a project you can talk about in depth.";

const PEOPLE: Person[] = [
  { email: ME, name: "Vijay", role: "admin" },
  { email: PARTNER, name: "Partner", role: "member" },
];

function inTab(tab: Tab, j: FeedJob): boolean {
  const open = j.status !== "closed";
  switch (tab) {
    case "new": return j.view === "main" && open && !j.seen && j.app_status !== "skipped";
    case "top": return j.view === "main" && open && (j.score ?? 0) >= TOP_SCORE
      && (j.app_status === null || j.app_status === "shortlisted" || j.app_status === "claimed");
    case "all": return j.view === "main" && open;
    case "shortlist": return j.app_status === "shortlisted" || j.app_status === "claimed";
    case "applied": return j.app_status !== null && PIPELINE.includes(j.app_status);
    case "other": return j.view === "other" && open;
    case "filtered": return j.view === "filtered";
  }
}

function matchesPlace(j: FeedJob, place: string | undefined) {
  switch (place) {
    case "bengaluru": return ["bengaluru", "pan_india_incl"].includes(j.location_class);
    case "chennai": return ["chennai", "pan_india_incl"].includes(j.location_class);
    case "remote": return j.work_mode === "remote" || j.location_class.startsWith("remote");
    case "hybrid": return j.work_mode === "hybrid";
    case "elsewhere": return ["other_india", "india_unspecified", "unknown"].includes(j.location_class);
    default: return true;
  }
}

const desc = (a: number | null | undefined, b: number | null | undefined) => (b ?? -Infinity) - (a ?? -Infinity);
const time = (iso: string | null) => (iso ? Date.parse(iso) : null);

const wait = () => new Promise((resolve) => setTimeout(resolve, 120));

export class DemoApi implements Api {
  demo = true;

  async currentEmail() { return ME; }
  onAuthChange() { return () => undefined; }
  async sendSignInLink() { await wait(); }
  async signOut() { window.location.reload(); }
  async isAllowed() { return true; }
  async people() { return PEOPLE; }

  async counts() {
    const tabs: Tab[] = ["new", "top", "all", "shortlist", "applied", "other", "filtered"];
    return Object.fromEntries(tabs.map((t) => [t, JOBS.filter((j) => inTab(t, j)).length])) as Counts;
  }

  async list(q: ListQuery) {
    const search = q.search?.trim().toLowerCase();
    const rows = JOBS.filter((j) => inTab(q.tab, j)
      && (!search || `${j.title} ${j.company}`.toLowerCase().includes(search))
      && matchesPlace(j, q.place)
      && (!q.app || j.app_status === q.app));
    rows.sort((a, b) => {
      if (q.sort === "score" && a.score !== b.score) return desc(a.score, b.score);
      if (q.sort === "deadline" && a.deadline !== b.deadline) {
        if (!a.deadline) return 1;
        if (!b.deadline) return -1;
        return a.deadline < b.deadline ? -1 : 1;
      }
      if (q.sort === "activity" && a.app_updated_at !== b.app_updated_at) return desc(time(a.app_updated_at), time(b.app_updated_at));
      return desc(time(a.listed_at), time(b.listed_at));
    });
    const offset = q.offset ?? 0;
    const page = rows.slice(offset, offset + (q.limit ?? 50)).map((j) => ({ ...j }));
    await wait();
    return page;
  }

  async job(id: number) {
    const found = JOBS.find((j) => j.id === id);
    return found ? { ...found } : null;
  }

  async detail(id: number): Promise<JobDetail> {
    const j = JOBS.find((x) => x.id === id);
    if (!j) return { description: null, events: [] };
    return {
      description: DESCRIPTION,
      events: [{ id: 1, kind: "new", detail: { source: j.best_source }, created_at: j.first_seen_at }],
    };
  }

  async markSeen(ids: number[]) {
    JOBS.forEach((j) => { if (ids.includes(j.id)) j.seen = true; });
  }

  async markAllSeen() {
    const rows = JOBS.filter((j) => inTab("new", j));
    rows.forEach((j) => { j.seen = true; });
    return rows.length;
  }

  async setStatus(id: number, status: AppStatus | null) {
    await wait();
    const j = JOBS.find((x) => x.id === id);
    if (!j) return;
    const now = new Date().toISOString();
    j.app_status = status;
    j.app_updated_at = status ? now : null;
    if (status === null) Object.assign(j, { claimed_by: null, applied_by: null, applied_at: null, app_notes: null });
    if (status === "claimed") j.claimed_by = ME;
    if (status === "applied") Object.assign(j, { applied_by: ME, applied_at: now });
  }

  async saveNotes(id: number, notes: string) {
    const j = JOBS.find((x) => x.id === id);
    if (j) j.app_notes = notes.trim() || null;
  }

  async findByUrl(url: string) {
    return JOBS.find((j) => j.links.some((l) => l.url === url.trim()))?.id ?? null;
  }

  async addJob(input: NewJobInput) {
    await wait();
    const added = job({ title: input.title?.trim() || "Saved link", company: input.company?.trim() || "Company not set",
      hours: 0, source: "manual", score: null, scored_by: "manual", flags: ["saved_by_hand"], seen: false,
      location_class: "unknown", role_group: null, posted_at: null });
    added.apply_url = input.url.trim();
    added.links = [{ source: "manual", url: input.url.trim() }];
    JOBS.unshift(added);
    return added.id;
  }

  async health(): Promise<Health> {
    return { last_check: at(0.1), groups: { fast: at(0.1), boards: at(0.37), slow: at(1.2) }, failing: 1 };
  }

  async coverage(): Promise<CoverageReport> {
    await wait();
    const family = (name: string, runs: number, fetched: number, newJobs: number, failed = 0, dropped = 0,
      lastError: string | null = null) => ({ family: name, runs, failed, fetched, new_jobs: newJobs,
      dropped_senior: dropped, last_ok: at(failed === runs ? 9 : 0.2), last_error: lastError });
    return {
      generated_at: new Date().toISOString(),
      groups: { fast: at(0.1), boards: at(0.37), slow: at(1.2) },
      sources: [
        family("alerts", 1152, 64, 9),
        family("board:glassdoor", 18, 0, 0, 18, 0, "HTTP 403 from glassdoor.co.in"),
        family("board:google", 96, 410, 6, 0, 120),
        family("board:indeed", 96, 650, 11, 2, 210, "Timed out"),
        family("board:linkedin", 288, 2900, 48, 0, 1460),
        family("board:naukri", 96, 1220, 19, 0, 640),
        family("careers:ashby", 1440, 380, 4),
        family("careers:greenhouse", 3840, 1610, 13),
        family("careers:lever", 1920, 720, 5),
        family("careers:workday", 768, 240, 2),
        family("tavily", 64, 180, 3),
      ],
      problems: [{ key: "board:glassdoor:ai_ml:bengaluru", failures: 4, paused_until: at(-3.4),
        last_error: "HTTP 403 from glassdoor.co.in", last_success_at: at(30) }],
      companies: { total: 212, with_feed: 141, by_ats: { greenhouse: 62, lever: 31, ashby: 26, workday: 22, unknown: 49, not_checked: 22 } },
      jobs: { main: 140, other: 22, filtered: 61, closed: 33, found_24h: 41 },
      misses: [{ job_id: 7, url: "https://example.com/linkedin_post/jobs/7", title: "Hiring freshers for GenAI roles",
        company: "Deccan AI Studio", created_at: at(20) }],
      notifications_24h: 14,
      llm_24h: { calls: 212, failed: 0 },
    };
  }

  live(_handlers: LiveHandlers) { return () => undefined; }
  async savePush() { await wait(); }
  async deletePush() { await wait(); }
}
