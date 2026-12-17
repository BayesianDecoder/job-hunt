import type { AppStatus, FeedJob, Place, Sort, Tab } from "./types";

export const SITE_TITLE = process.env.NEXT_PUBLIC_SITE_TITLE || "Job hunt";

/** Score at or above which a job counts as a top match (same number as public.in_tab). */
export const TOP_SCORE = 75;

export const TABS: { id: Tab; label: string; sort: Sort; empty: string }[] = [
  { id: "new", label: "New", sort: "newest",
    empty: "You're up to date. Jobs land here the moment a check finds them." },
  { id: "top", label: "Top matches", sort: "score",
    empty: `No open job scores ${TOP_SCORE} or more right now. All jobs has everything else.` },
  { id: "all", label: "All jobs", sort: "newest",
    empty: "No jobs yet. The first checks fill this list within an hour of setup." },
  { id: "shortlist", label: "Shortlist", sort: "deadline",
    empty: "Shortlist a job to keep it here until someone applies." },
  { id: "applied", label: "Applied", sort: "activity",
    empty: "Jobs marked applied are tracked here, through tests and interviews." },
  { id: "other", label: "Other roles", sort: "newest",
    empty: "Testing, QA and data-operations roles land here. None right now." },
  { id: "filtered", label: "Filtered out", sort: "newest",
    empty: "Jobs that miss a cutoff land here with the reason, so nothing quietly disappears." },
];

export const tabInfo = (tab: Tab) => TABS.find((t) => t.id === tab) ?? TABS[0];

export const isTab = (value: string | null): value is Tab => TABS.some((t) => t.id === value);

export const SORTS: { id: Sort; label: string }[] = [
  { id: "newest", label: "Newest first" },
  { id: "score", label: "Best match first" },
  { id: "deadline", label: "Deadline first" },
  { id: "activity", label: "Latest activity" },
];

export const PLACES: { id: Place; label: string }[] = [
  { id: "", label: "Anywhere" },
  { id: "bengaluru", label: "Bengaluru" },
  { id: "chennai", label: "Chennai" },
  { id: "remote", label: "Remote" },
  { id: "hybrid", label: "Hybrid" },
  { id: "elsewhere", label: "Other cities" },
];

export const STATUS_LABEL: Record<AppStatus, string> = {
  shortlisted: "Shortlisted",
  claimed: "Applying",
  applied: "Applied",
  oa: "Online test",
  interview: "Interview",
  offer: "Offer",
  rejected: "Rejected",
  skipped: "Skipped",
};

/** The stages after applying, in order; the Applied tab filters by these. */
export const PIPELINE: AppStatus[] = ["applied", "oa", "interview", "offer", "rejected"];

const COMPANY_SITE = new Set(["greenhouse", "lever", "ashby", "workday"]);
const SOURCE_NAME: Record<string, string> = {
  linkedin: "LinkedIn",
  naukri: "Naukri",
  indeed: "Indeed",
  glassdoor: "Glassdoor",
  wellfound: "Wellfound",
  google: "Google Jobs",
  linkedin_post: "a LinkedIn post",
  tavily: "a web search",
  web: "a web search",
  manual: "a saved link",
};

export function sourceName(source: string | null | undefined): string {
  if (!source) return "the web";
  if (COMPANY_SITE.has(source)) return "the company site";
  return SOURCE_NAME[source] ?? source;
}

/** The main button's words: where it actually takes you. */
export function applyLabel(source: string | null | undefined): string {
  if (!source || COMPANY_SITE.has(source)) return "Apply on company site";
  if (source === "linkedin_post") return "Open the post";
  if (source === "tavily" || source === "web" || source === "manual") return "Open the link";
  return `Apply on ${SOURCE_NAME[source] ?? source}`;
}

type Tone = "good" | "warn" | "bad" | "plain";
const FLAGS: Record<string, [string, Tone]> = {
  fresher_friendly: ["Freshers welcome", "good"],
  batch_2027: ["2027 batch", "good"],
  asks_1_year: ["Asks for 1 year", "warn"],
  branch_cs_only: ["CS/IT branches only", "warn"],
  check_graduation_percent: ["Check the degree % cutoff", "warn"],
  immediate_joiner: ["Immediate joiners", "warn"],
  service_bond: ["Service bond", "warn"],
  linkedin_mid_senior: ["LinkedIn says mid-senior", "warn"],
  may_not_be_entry_level: ["May not be entry level", "warn"],
  possible_scam: ["Possible scam", "bad"],
  recruiter_post: ["Recruiter post", "plain"],
  found_via_search: ["Found by web search", "plain"],
  saved_by_hand: ["Saved by hand", "plain"],
};

export function flagInfo(flag: string): { label: string; tone: Tone } {
  const known = FLAGS[flag];
  return known ? { label: known[0], tone: known[1] } : { label: humanize(flag), tone: "plain" };
}

const TONE_ORDER: Record<Tone, number> = { bad: 0, good: 1, warn: 2, plain: 3 };
export function sortedFlags(flags: string[]) {
  return flags.map(flagInfo).sort((a, b) => TONE_ORDER[a.tone] - TONE_ORDER[b.tone]);
}

const STEPS: Record<string, string> = {
  online_assessment: "Online test",
  aptitude_test: "Aptitude test",
  coding_test: "Coding round",
  take_home_assignment: "Take-home assignment",
  hackathon: "Hackathon",
  interview_rounds: "Interviews",
};
export const stepLabel = (step: string) => STEPS[step] ?? humanize(step);

const ROLE_GROUPS: Record<string, string> = {
  ai_ml_engineering: "AI and ML engineering",
  genai_llm_agents: "GenAI, LLMs and agents",
  fde_solutions: "Forward deployed and solutions",
  industrial_physical_ai: "Industrial and physical AI",
  data_science: "Data science",
  research: "Research",
  mlops_ai_infra: "MLOps and AI infrastructure",
  domain_ai: "AI in a domain",
  sde: "Software engineering",
  ai_eval_safety: "AI evaluation and safety",
  data_engineering_analytics: "Data engineering and analytics",
  ai_product: "AI product",
  ai_devrel: "AI developer relations",
  qa_testing: "Testing and QA",
  ai_data_ops: "AI data operations",
  ai_other: "Other AI roles",
};
export const roleGroupLabel = (id: string | null) => (id ? ROLE_GROUPS[id] ?? humanize(id) : null);

const PLACE_BY_CLASS: Record<string, string> = {
  bengaluru: "Bengaluru",
  chennai: "Chennai",
  pan_india_incl: "Several Indian cities",
  remote_india: "Remote, India",
  remote_global: "Remote, worldwide",
  india_unspecified: "India",
  outside_india: "Outside India",
  unknown: "Location not stated",
};

export function placeText(job: Pick<FeedJob, "location" | "location_class" | "work_mode">): string {
  let place = (job.location ?? "").replace(/,?\s*India$/i, "").replace(/\s+/g, " ").trim();
  if (!place || place.length > 60) place = PLACE_BY_CLASS[job.location_class] ?? place ?? "";
  if (!place) place = "Location not stated";
  const mode = job.work_mode;
  if ((mode === "hybrid" || mode === "remote") && !place.toLowerCase().includes(mode)) place += `, ${mode}`;
  return place;
}

export function scoreBand(score: number | null): "high" | "mid" | "low" | "none" {
  if (score === null || score === undefined) return "none";
  if (score >= TOP_SCORE) return "high";
  if (score >= 60) return "mid";
  return "low";
}

export function nameFromEmail(email: string): string {
  const local = email.split("@")[0].split(/[._+-]/)[0] || email;
  return local.charAt(0).toUpperCase() + local.slice(1);
}

export function humanize(code: string): string {
  const text = code.replace(/[_-]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function plural(n: number, one: string, many = `${one}s`) {
  return `${n.toLocaleString("en-IN")} ${n === 1 ? one : many}`;
}
