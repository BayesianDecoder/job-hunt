"""Command line: python -m jobhunt <command>

  fast      careers feeds + Google Alerts (every 15 minutes)
  boards    LinkedIn, Naukri, Indeed, Glassdoor, Google Jobs (hourly)
  slow      Tavily, company resolver, housekeeping (every 3 hours)
  summary   the 9 PM summary notification
  llm       score the best unscored jobs with Gemini
  seed      load the profile's company watchlist into the database
  resolve   find careers feeds for companies now
  check     validate the profile and settings without fetching anything
  vapid     make the key pair for notifications
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import datetime, timedelta, timezone

from . import llm, notify
from .adapters import boards, careers, discovery
from .adapters.base import http_client, polite_pause
from .config import load_profile_dict, load_settings
from .db import MemoryStore, Rest, SupabaseStore, parse_ts
from .normalize import norm_company, sha1
from .pipeline import Context, run_unit, save_discovered_companies
from .profile import compile_profile
from .resolver import resolve_companies
from .rules import quick_title_check
from .watermarks import window_hours

log = logging.getLogger("jobhunt")

WORKDAY_TERMS = ["machine learning", "artificial intelligence", "data scientist", "software engineer", "graduate"]
DEFAULT_SITES = ["linkedin", "naukri", "indeed", "glassdoor", "google"]
DEFAULT_LOCATIONS = ["Bengaluru, Karnataka, India", "Chennai, Tamil Nadu, India", "India"]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def _store(settings, dry_run: bool):
    if dry_run or not settings.has_db:
        if not dry_run:
            log.warning("No SUPABASE_URL / SUPABASE_SECRET_KEY: running in memory (nothing is saved)")
        return MemoryStore()
    return SupabaseStore(Rest(settings.supabase_url, settings.supabase_key))


def run_fast(ctx: Context, client) -> None:
    jobspy_cfg = ctx.profile.searches.get("jobspy") or {}
    backfill = int(jobspy_cfg.get("backfill_hours_old", 120))
    fetchers = {"greenhouse": careers.greenhouse, "lever": careers.lever, "ashby": careers.ashby}
    for company in ctx.store.poll_companies():
        ats, name = company.get("ats"), company["name"]
        if ats in fetchers and company.get("ats_slug"):
            slug = company["ats_slug"]
            run_unit(ctx, f"careers:{ats}:{slug}", lambda fn=fetchers[ats], slug=slug, name=name: fn(client, slug, name))
        elif ats == "workday" and company.get("ats_host") and company.get("ats_slug") and company.get("ats_site"):
            key = f"careers:workday:{company['ats_host']}"
            last = parse_ts((ctx.watermarks.get(key) or {}).get("last_success_at"))
            window = window_hours(last, ctx.now, normal=24, backfill=backfill)
            run_unit(ctx, key, lambda c=company, w=window: careers.workday(
                client, c["ats_host"], c["ats_slug"], c["ats_site"], c["name"], WORKDAY_TERMS, w, ctx.now), window=window)
        else:
            continue
        ctx.store.update_company(company["id"], {"last_polled_at": ctx.now.isoformat()})
        polite_pause(0.2, 0.6)
    for feed in ctx.settings.google_alerts_feeds:
        run_unit(ctx, f"alerts:{sha1(feed)[:10]}", lambda feed=feed: discovery.google_alerts(client, feed))


def board_units(ctx: Context, only_site: str | None = None) -> list[dict]:
    cfg = ctx.profile.searches.get("jobspy") or {}
    sites = [s for s in (cfg.get("sites") or DEFAULT_SITES) if not only_site or s == only_site]
    places = list(dict.fromkeys(boards.PLACE_FOR_LOCATION.get(loc, "india") for loc in (cfg.get("locations") or DEFAULT_LOCATIONS)))
    units = []
    for site in sites:
        for qid, query in (cfg.get("umbrella_queries") or {}).items():
            for place in places:
                key = f"board:{site}:{qid}:{place}"
                if (ctx.watermarks.get(key) or {}).get("capped"):
                    # too many results for one search: split it into one search per OR term
                    for term in boards.split_or_terms(query):
                        units.append({"key": f"{key}:{_slug(term)}", "parent": key, "site": site, "query": term, "place": place})
                else:
                    units.append({"key": key, "parent": None, "site": site, "query": query, "place": place})
    return units


def due_units(ctx: Context, units: list[dict], per_site: int, min_gap_minutes: int = 50) -> list[dict]:
    """Oldest first, at most `per_site` per site this run, sites interleaved. Each unit's window
    reaches back to its own last success, so rotating them never leaves a gap."""
    by_site: dict[str, list[tuple]] = {}
    for u in units:
        wm = ctx.watermarks.get(u["key"]) or {}
        last = parse_ts(wm.get("last_success_at"))
        if last and ctx.now - last < timedelta(minutes=min_gap_minutes):
            continue
        by_site.setdefault(u["site"], []).append((last or datetime.min.replace(tzinfo=timezone.utc), u))
    queues = [[u for _, u in sorted(items, key=lambda x: x[0])][:per_site] for items in by_site.values()]
    ordered = []
    while any(queues):
        for q in queues:
            if q:
                ordered.append(q.pop(0))
    return ordered


def run_boards(ctx: Context, only_site: str | None = None, max_units: int | None = None) -> None:
    cfg = ctx.profile.searches.get("jobspy") or {}
    normal = int(cfg.get("hours_old", 2))
    backfill = int(cfg.get("backfill_hours_old", 120))
    per_query = int(cfg.get("results_per_query", 100))
    units = due_units(ctx, board_units(ctx, only_site), ctx.settings.max_board_units_per_site)
    if max_units:
        units = units[:max_units]
    title_ok = lambda title: quick_title_check(title, ctx.profile)  # noqa: E731
    for u in units:
        wm = ctx.watermarks.get(u["key"]) or {}
        parent = ctx.watermarks.get(u["parent"]) or {} if u["parent"] else {}
        last = parse_ts(wm.get("last_success_at")) or parse_ts(parent.get("last_success_at"))
        window = window_hours(last, ctx.now, normal=normal, backfill=backfill)
        wanted = per_query * 2 if window > 24 else per_query
        run_unit(ctx, u["key"], lambda u=u, window=window, wanted=wanted: boards.search(
            u["site"], u["query"], u["place"], window, wanted, title_ok), window=window)
        polite_pause(4, 10)


def run_slow(ctx: Context, client) -> None:
    tav = ctx.profile.searches.get("tavily") or {}
    if ctx.settings.tavily_api_key and tav.get("queries"):
        every = float(tav.get("every_hours", 8))
        for query in tav["queries"]:
            key = f"tavily:{_slug(query)}"
            last = parse_ts((ctx.watermarks.get(key) or {}).get("last_success_at"))
            if last and ctx.now - last < timedelta(hours=every - 0.5):
                continue
            time_range = tav.get("time_range", "day") if last else tav.get("backfill_time_range", "week")
            run_unit(ctx, key, lambda q=query, tr=time_range: discovery.tavily(
                client, ctx.settings.tavily_api_key, q, tav.get("include_domains") or [], tr))
    log.info("resolver: %s", resolve_companies(ctx.store, client, ctx.now, limit=40,
                                               stale_before=ctx.now - timedelta(days=30)))
    log.info("maintenance: %s", ctx.store.maintenance())


def seed_companies(store, profile) -> int:
    rows = []
    for group, names in (profile.watchlist or {}).items():
        for name in names or []:
            rows.append({"name": name, "name_key": norm_company(name), "group_name": group, "discovered_via": "seed"})
    store.add_companies(rows)
    return len(rows)


def check(settings, profile) -> dict:
    cfg = profile.searches.get("jobspy") or {}
    sites = cfg.get("sites") or DEFAULT_SITES
    places = cfg.get("locations") or DEFAULT_LOCATIONS
    return {
        "role_groups": profile.group_names,
        "board_searches": len(sites) * len(cfg.get("umbrella_queries") or {}) * len(places),
        "google_alerts_feeds": len(settings.google_alerts_feeds),
        "watchlist_companies": sum(len(v or []) for v in profile.watchlist.values()),
        "match_as": {"cgpa": profile.match_cgpa, "school_percent": profile.match_pct_school},
        "settings_present": {
            "supabase": settings.has_db, "gemini": bool(settings.gemini_api_key),
            "tavily": bool(settings.tavily_api_key), "notifications": bool(settings.vapid_private_key),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobhunt", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["fast", "boards", "slow", "summary", "llm", "seed", "resolve", "check", "vapid"])
    parser.add_argument("--dry-run", action="store_true", help="fetch and match, but save nothing")
    parser.add_argument("--site", help="boards: only this site (e.g. linkedin)")
    parser.add_argument("--max-units", type=int, help="boards: at most this many searches")
    parser.add_argument("--limit", type=int, help="llm/resolve: at most this many jobs/companies")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "JobSpy", "jobspy", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if args.command == "vapid":
        from .vapid import generate

        public, private = generate()
        print(f"VAPID_PUBLIC_KEY={public}\nVAPID_PRIVATE_KEY={private}")
        return 0

    settings = load_settings()
    profile = compile_profile(load_profile_dict())
    now = datetime.now(timezone.utc)

    if args.command == "check":
        print(json.dumps(check(settings, profile), indent=2))
        return 0

    store = _store(settings, args.dry_run)
    ctx = Context(store=store, settings=settings, profile=profile, now=now, group=args.command)
    ctx.watermarks = store.watermarks()
    result: dict = {}

    with http_client() as client:
        if args.command == "seed":
            result = {"companies": seed_companies(store, profile)}
        elif args.command == "resolve":
            result = resolve_companies(store, client, now, limit=args.limit or 200, stale_before=now - timedelta(days=30))
        elif args.command == "summary":
            result = notify.send_summary(store, settings, now)
        elif args.command == "llm":
            result = llm.llm_pass(store, settings, profile, now, limit=args.limit)
        else:
            if args.command == "fast":
                run_fast(ctx, client)
            elif args.command == "boards":
                run_boards(ctx, only_site=args.site, max_units=args.max_units)
            elif args.command == "slow":
                run_slow(ctx, client)
            result = dict(ctx.totals)
            result["companies_discovered"] = save_discovered_companies(ctx)
            result["notified"] = notify.notify_top_matches(store, settings, profile, now)
            result["llm"] = llm.llm_pass(store, settings, profile, now)
            result["notified_after_llm"] = notify.notify_top_matches(store, settings, profile, now)

    if args.dry_run and isinstance(store, MemoryStore):
        top = sorted(store.jobs.values(), key=lambda j: -(j.get("score") or 0))[:25]
        for j in top:
            print(f"{j.get('score'):>5}  {j['view']:<8} {j['title'][:60]:<60} | {j['company'][:28]:<28} | {j.get('location_class')}")
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
