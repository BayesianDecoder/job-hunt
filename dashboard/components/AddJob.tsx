"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { problem } from "@/lib/api";
import { canonicalUrl, firstUrl, looksLikeUrl } from "@/lib/url";
import { useApp } from "./app";
import { Frame } from "./Frame";

export function AddJob() {
  const { api, refreshCounts, toast } = useApp();
  const router = useRouter();
  const params = useSearchParams();

  // Shared from another app (Android share sheet): ?title=…&text=…&url=…
  const sharedText = params.get("text") ?? "";
  const sharedUrl = params.get("url") || firstUrl(sharedText) || "";
  const [url, setUrl] = useState(sharedUrl);
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const [text, setText] = useState([params.get("title"), sharedText.replace(sharedUrl, "")]
    .map((s) => s?.trim()).filter(Boolean).join("\n\n"));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save(e: FormEvent) {
    e.preventDefault();
    const link = firstUrl(url) ?? url.trim();
    if (!looksLikeUrl(link)) {
      setError("Enter the full link, starting with https://");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const canonical = canonicalUrl(link);
      const known = (await api.findByUrl(canonical)) ?? (canonical !== link ? await api.findByUrl(link) : null);
      if (known) {
        toast("Already in your list. The checks had found it.");
        router.push(`/?tab=all&job=${known}`);
        return;
      }
      const id = await api.addJob({ url: canonical, title, company, text });
      refreshCounts();
      toast("Saved. It's in New for both of you.");
      router.push(`/?tab=new&job=${id}`);
    } catch (err) {
      setError(problem(err, "save the job"));
      setSaving(false);
    }
  }

  return (
    <Frame page="add">
      <div className="page page-narrow">
        <h1 className="page-title">Add a job</h1>
        <p className="page-intro">Paste a link from LinkedIn, WhatsApp, a careers page or anywhere else. It goes into New
          for both of you. If the checks hadn&apos;t found it, it&apos;s also noted on the Coverage page as a gap to fix.</p>
        <form className="form" onSubmit={save} noValidate>
          <label className="field">
            <span className="field-label">Link</span>
            <input type="url" inputMode="url" required autoFocus={!sharedUrl} value={url}
              onChange={(e) => setUrl(e.target.value)} placeholder="https://" />
          </label>
          <label className="field">
            <span className="field-label">Role <span className="optional">optional</span></span>
            <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="AI Engineer" />
          </label>
          <label className="field">
            <span className="field-label">Company <span className="optional">optional</span></span>
            <input type="text" value={company} onChange={(e) => setCompany(e.target.value)} />
          </label>
          <label className="field">
            <span className="field-label">The post or description <span className="optional">optional</span></span>
            <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)}
              placeholder="Paste it here if the link needs a login to read." />
          </label>
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>{saving ? "Saving…" : "Save job"}</button>
          </div>
        </form>
        <p className="quiet-note">On Android, once the site is installed from Chrome&apos;s menu, you can share a link
          straight to it from LinkedIn or any other app.</p>
      </div>
    </Frame>
  );
}
