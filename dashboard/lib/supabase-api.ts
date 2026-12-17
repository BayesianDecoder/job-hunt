import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import type {
  Api, AppStatus, CoverageReport, Counts, FeedJob, Health, JobDetail, JobEvent, ListQuery, LiveHandlers,
  NewJobInput, Person, PushKeys,
} from "./types";
import { nameFromEmail } from "./labels";

type Result<T> = { data: T; error: { message: string } | null };

function check<T>(result: Result<T>): T {
  if (result.error) throw new Error(result.error.message);
  return result.data;
}

function authMessage(message: string): string {
  const m = message.toLowerCase();
  if (m.includes("signups not allowed") || m.includes("user not found")) {
    return "That email isn't invited. Use the email address the invite was sent to.";
  }
  if (m.includes("rate limit") || m.includes("security purposes")) {
    return "Too many sign-in emails were sent recently. Wait a few minutes, then try again.";
  }
  return message;
}

export class SupabaseApi implements Api {
  demo = false;
  private sb: SupabaseClient;
  private email: string | null = null;

  constructor(url: string, key: string) {
    // Implicit flow: the emailed link works even when it's opened on a different device.
    this.sb = createClient(url, key, {
      auth: { flowType: "implicit", persistSession: true, autoRefreshToken: true, detectSessionInUrl: true },
    });
  }

  private me(): string {
    if (!this.email) throw new Error("You're signed out. Sign in again to save changes.");
    return this.email;
  }

  async currentEmail() {
    const { data } = await this.sb.auth.getSession();
    this.email = data.session?.user.email?.toLowerCase() ?? null;
    return this.email;
  }

  onAuthChange(callback: (email: string | null) => void) {
    const { data } = this.sb.auth.onAuthStateChange((_event, session) => {
      this.email = session?.user.email?.toLowerCase() ?? null;
      callback(this.email);
    });
    return () => data.subscription.unsubscribe();
  }

  async sendSignInLink(email: string) {
    const { error } = await this.sb.auth.signInWithOtp({
      email: email.trim(),
      options: { shouldCreateUser: false, emailRedirectTo: `${window.location.origin}/` },
    });
    if (error) throw new Error(authMessage(error.message));
  }

  async signOut() {
    await this.sb.auth.signOut();
    this.email = null;
  }

  async isAllowed() {
    return Boolean(check(await this.sb.rpc("is_allowed")));
  }

  async people(): Promise<Person[]> {
    const rows = check(await this.sb.from("allowed_users").select("email, display_name, role")) as {
      email: string; display_name: string | null; role: "admin" | "member";
    }[];
    return rows.map((r) => ({
      email: r.email.toLowerCase(),
      name: r.display_name?.trim() || nameFromEmail(r.email),
      role: r.role,
    }));
  }

  async counts() {
    return check(await this.sb.rpc("feed_counts")) as Counts;
  }

  async list(q: ListQuery) {
    const rows = check(
      await this.sb.rpc("feed_page", {
        p_tab: q.tab,
        p_search: q.search?.trim() || null,
        p_place: q.place || null,
        p_sort: q.sort ?? "newest",
        p_app: q.app ?? null,
        p_offset: q.offset ?? 0,
        p_limit: q.limit ?? 50,
      }),
    );
    return (rows ?? []) as FeedJob[];
  }

  async job(id: number) {
    return (check(await this.sb.from("feed").select("*").eq("id", id).maybeSingle()) as FeedJob | null) ?? null;
  }

  async detail(id: number): Promise<JobDetail> {
    const [job, events] = await Promise.all([
      this.sb.from("jobs").select("description").eq("id", id).maybeSingle(),
      this.sb.from("job_events").select("id, kind, detail, created_at").eq("job_id", id)
        .order("created_at", { ascending: false }).limit(30),
    ]);
    return {
      description: (check(job) as { description: string | null } | null)?.description ?? null,
      events: (check(events) ?? []) as JobEvent[],
    };
  }

  async markSeen(ids: number[]) {
    if (!ids.length) return;
    const me = this.me();
    check(await this.sb.from("job_seen").upsert(ids.map((job_id) => ({ user_email: me, job_id })), {
      onConflict: "user_email,job_id", ignoreDuplicates: true,
    }));
  }

  async markAllSeen() {
    return Number(check(await this.sb.rpc("mark_all_seen")) ?? 0);
  }

  async setStatus(id: number, status: AppStatus | null) {
    if (status === null) {
      check(await this.sb.from("applications").delete().eq("job_id", id));
      return;
    }
    const me = this.me();
    const now = new Date().toISOString();
    const row: Record<string, unknown> = { job_id: id, status, updated_by: me, updated_at: now };
    if (status === "claimed") row.claimed_by = me;
    if (status === "applied") Object.assign(row, { applied_by: me, applied_at: now });
    check(await this.sb.from("applications").upsert(row, { onConflict: "job_id" }));
  }

  async saveNotes(id: number, notes: string) {
    check(await this.sb.from("applications").update({
      notes: notes.trim() || null, updated_by: this.me(), updated_at: new Date().toISOString(),
    }).eq("job_id", id));
  }

  async findByUrl(url: string) {
    const rows = check(await this.sb.from("job_links").select("job_id").eq("url", url.trim()).limit(1)) as {
      job_id: number;
    }[];
    return rows?.[0]?.job_id ?? null;
  }

  async addJob(input: NewJobInput) {
    return Number(check(await this.sb.rpc("add_manual_job", {
      p_url: input.url.trim(),
      p_title: input.title?.trim() || null,
      p_company: input.company?.trim() || null,
      p_text: input.text?.trim() || null,
    })));
  }

  async health() {
    return check(await this.sb.rpc("health")) as Health;
  }

  async coverage() {
    return check(await this.sb.rpc("coverage_report")) as CoverageReport;
  }

  live(handlers: LiveHandlers) {
    const channel = this.sb
      .channel("job-hunt-live")
      .on("postgres_changes", { event: "INSERT", schema: "public", table: "jobs" }, (payload) => {
        const row = payload.new as { id: number; view: string };
        if (row?.id) handlers.onJob({ id: row.id, view: row.view });
      })
      .on("postgres_changes", { event: "*", schema: "public", table: "applications" }, (payload) => {
        const row = (payload.new && "job_id" in payload.new ? payload.new : payload.old) as { job_id?: number };
        if (row?.job_id) handlers.onApplication(row.job_id);
      })
      .subscribe();
    return () => {
      void this.sb.removeChannel(channel);
    };
  }

  async savePush(keys: PushKeys) {
    check(await this.sb.from("push_subscriptions").upsert({ ...keys, user_email: this.me() }, { onConflict: "endpoint" }));
  }

  async deletePush(endpoint: string) {
    check(await this.sb.from("push_subscriptions").delete().eq("endpoint", endpoint));
  }
}
