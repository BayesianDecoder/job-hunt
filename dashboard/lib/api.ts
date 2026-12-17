import type { Api } from "./types";
import { DemoApi } from "./demo-api";
import { SupabaseApi } from "./supabase-api";

let api: Api | null | undefined;

/** The backend for this build: the demo when NEXT_PUBLIC_DEMO=1, Supabase when it's configured, else null. */
export function getApi(): Api | null {
  if (api !== undefined) return api;
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY || process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (process.env.NEXT_PUBLIC_DEMO === "1") api = new DemoApi();
  else if (url && key) api = new SupabaseApi(url, key);
  else api = null;
  return api;
}

/** Turns any failure into one sentence that says what to do. */
export function problem(err: unknown, doing: string): string {
  const message = err instanceof Error ? err.message : String(err);
  if (/failed to fetch|networkerror|network request failed|load failed/i.test(message)) {
    return `Couldn't ${doing}: no connection to the database. Check your internet and try again.`;
  }
  if (/jwt expired|invalid jwt|not authenticated/i.test(message)) {
    return `Couldn't ${doing}: your sign-in expired. Reload the page to sign in again.`;
  }
  return `Couldn't ${doing}: ${message.replace(/\.$/, "")}.`;
}
