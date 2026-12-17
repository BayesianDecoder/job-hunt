/** The same job shared from different apps should land on the same link the checks store. */
export function canonicalUrl(raw: string): string {
  const trimmed = raw.trim();
  let u: URL;
  try {
    u = new URL(trimmed);
  } catch {
    return trimmed;
  }
  if (/(^|\.)linkedin\.com$/i.test(u.hostname)) {
    const view = u.pathname.match(/\/jobs\/view\/(?:[^/]*?-)?(\d{6,})/);
    const current = u.searchParams.get("currentJobId");
    const id = view?.[1] ?? (current && /^\d{6,}$/.test(current) ? current : null);
    if (id) return `https://www.linkedin.com/jobs/view/${id}`;
    if (/^\/(posts|feed\/update)\//.test(u.pathname)) {
      u.search = "";
      u.hash = "";
      return u.toString();
    }
  }
  for (const key of [...u.searchParams.keys()]) {
    if (/^utm_/i.test(key) || /^(fbclid|gclid|trk|trackingId|refId)$/i.test(key)) u.searchParams.delete(key);
  }
  u.hash = "";
  return u.toString();
}

/** Apps often share "Look at this job https://…" as text; pull out the link. */
export function firstUrl(text: string | null | undefined): string | null {
  const match = text?.match(/https?:\/\/[^\s<>"']+/i);
  return match ? match[0].replace(/[).,;!?]+$/, "") : null;
}

export const looksLikeUrl = (value: string) => /^https?:\/\/[^\s.]+\.[^\s]+/i.test(value.trim());
