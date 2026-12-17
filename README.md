# Job hunt

A job radar for one fresher's off-campus search. It checks company careers pages, job boards, LinkedIn recruiter
posts and the open web on a schedule, keeps every AI, ML, FDE and SDE role that fits the profile in
`profile.local.yaml`, drops senior roles, scores the rest, and shows them on a small website that two people share.
New top matches arrive as alerts on your phones. Everything runs on free tiers.

```
GitHub Actions (cron)                 Supabase (Postgres + login + live updates)        Vercel
┌────────────────────────┐   write    ┌──────────────────────────────────┐   read    ┌──────────────────┐
│ every 15 min: careers  │ ─────────▶ │ jobs, links, events, runs,        │ ◀──────── │ dashboard (PWA)  │
│ pages + Google Alerts  │            │ applications, seen, push subs     │  realtime │ two invited      │
│ hourly: job boards     │            │ row-level security: 2 emails only │ ────────▶ │ emails only      │
│ every 3 h: web search  │            └──────────────────────────────────┘           └──────────────────┘
│ Gemini scores the best │ ── Web Push ──────────────────────────────────────────────▶ your phones
└────────────────────────┘
```

## What's in the folder

| Path | What it is |
| --- | --- |
| `workers/` | The Python checks (`python -m jobhunt <command>`) and their tests |
| `supabase/migrations/` | The database: tables, security rules, and an optional watchdog |
| `dashboard/` | The website (Next.js, static, deploys to Vercel). `DESIGN.md` explains the look |
| `.github/workflows/` | The schedules that run the checks, plus the test run on every push |
| `profile.local.yaml` | **Your** profile with real grades. Ignored by git; it goes into a secret instead |
| `profile.example.yaml` | A blank copy of the profile, safe to commit; the tests use it |

## How it makes sure nothing is missed

- **Many sources, each with a job.** Careers pages of 145+ watched companies (Greenhouse, Lever, Ashby, Workday
  feeds) are read every 15 minutes. LinkedIn, Naukri, Indeed, Glassdoor and Google Jobs are searched hourly with
  13 broad searches in Bengaluru, Chennai and India-wide. Google Alerts catch LinkedIn recruiter posts and Wellfound
  listings; Tavily web search sweeps up the rest every few hours.
- **No gaps after a late or failed run.** Every search remembers when it last succeeded and the next run reaches back
  to that point, with an hour of overlap. The very first run reaches back 5 days.
- **Searches that hit a cap get split.** If a search returns as many results as it asked for, it's broken into
  smaller searches so nothing gets cut off.
- **Nothing silently disappears.** Senior roles (Senior, Lead, SDE 2, 2+ years and so on) are the only thing dropped,
  and they're counted on the Coverage page. Everything else stays: jobs that miss a cutoff go to **Filtered out**
  with the reason, testing and data-ops roles go to **Other roles**.
- **It notices its own blind spots.** New companies seen on job boards are added to the watchlist and their careers
  feeds found automatically. Every link you save by hand that the checks hadn't found is logged as a miss.
- **You can see it working.** The top of every page says when the last check ran. The Coverage page shows each
  source's runs, failures and finds for the last 24 hours.

## Setting it up (about an hour, all free)

### 1. Supabase: the database and the login

1. Create a project at supabase.com (Mumbai region is closest).
2. In **SQL editor**, run `supabase/migrations/001_schema.sql`, then `002_security.sql`.
3. In **Authentication**: turn off new sign-ups, then **Add user → Create new user** for both of your emails
   (tick auto-confirm). Then in the SQL editor:
   ```sql
   insert into public.allowed_users (email, display_name, role) values
     ('your.email@example.com', 'Vijay', 'admin'),
     ('her.email@example.com', 'Her name', 'member');
   ```
   Only these two emails can see anything; the database itself enforces it.
4. In **Authentication → URL configuration**, set the site URL to your Vercel address (step 5) and add
   `https://your-app.vercel.app/**` and `http://localhost:3000/**` to the redirect URLs.
5. From **Project settings → API keys**, note the project URL, the **publishable** key (for the website) and the
   **secret** key (for the checks). Older projects show "anon" and "service_role" keys instead; those work too.

Supabase's built-in email sender only sends a few sign-in emails an hour. Sign-ins last, so that's usually fine;
if you hit the limit, connect a free SMTP service (Resend, Brevo) under Authentication → Emails.

### 2. Keys for scoring, search and alerts

- **Gemini**: create a key in Google AI Studio. The free tier is enough; the checks stay under
  `LLM_DAILY_BUDGET` (400 calls a day). Free-tier prompts may be used by Google to improve its products. Prompts
  contain the job text and your skills summary, never your grades or contact details.
- **Tavily**: a free key from tavily.com (1,000 searches a month; the checks use about 720).
- **Alert keys**: `cd workers && pip install -r requirements.txt && python -m jobhunt vapid`. It prints a public
  key (for the website) and a private key (for the checks).
- **Google Alerts**: at google.com/alerts, create one alert for each query under `google_alerts:` in your profile.
  In each alert's options choose **Deliver to: RSS feed**, then copy the feed address.

### 3. GitHub: where the checks run

1. Create a **public** repository (Actions minutes are free and unlimited for public repos) and push this folder.
   `profile.local.yaml` is in `.gitignore`; check it isn't in the commit before pushing.
2. **Settings → Secrets and variables → Actions → Secrets**:

   | Secret | Value |
   | --- | --- |
   | `SUPABASE_URL` | `https://<project>.supabase.co` |
   | `SUPABASE_SECRET_KEY` | the secret key |
   | `PROFILE_YAML` | the whole contents of `profile.local.yaml` |
   | `GEMINI_API_KEY` | from AI Studio |
   | `TAVILY_API_KEY` | from Tavily |
   | `GOOGLE_ALERTS_FEEDS` | the RSS addresses, one per line |
   | `VAPID_PRIVATE_KEY` | from `python -m jobhunt vapid` |
   | `VAPID_SUBJECT` | `mailto:your.email@example.com` |

3. Under **Variables**, set `DASHBOARD_URL` to the Vercel address. `GEMINI_MODEL` is optional (default
   `gemini-3.1-flash-lite`); set it if Google renames the model.

### 4. Vercel: the website

Import the repository, set **Root directory** to `dashboard`, and add these environment variables, then deploy:

| Variable | Value |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | the project URL |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | the publishable key |
| `NEXT_PUBLIC_VAPID_PUBLIC_KEY` | the public alert key |
| `NEXT_PUBLIC_SITE_TITLE` | optional, defaults to "Job hunt" |

### 5. First run

1. In GitHub, **Actions → setup-companies → Run workflow**. It loads the watchlist and finds each company's
   careers feed (it can take up to an hour).
2. Run **poll-fast** and **poll-boards** once by hand. They fill the last 5 days; after that the schedules take over.
3. On each phone: open the site, sign in with the emailed link, add it to the home screen (iPhone: Share → Add to
   Home Screen; Android: Chrome menu → Install app), open it from there and choose **Menu → Turn on alerts**.
   On iPhone, alerts only work from the home-screen app.

### Optional: the watchdog

GitHub sometimes skips scheduled runs. `003_watchdog.sql` makes Supabase restart any check that's overdue.
Enable the `pg_cron` and `pg_net` extensions, create a fine-grained GitHub token with **Actions: read and write**
on this repository only, save it in Supabase **Vault** as `github_token`, run the file, then:

```sql
insert into public.app_settings (key, value) values ('github_repo', 'your-username/your-repo');
```

## Using the dashboard

- **New** is everything neither of you has opened yet; the yellow highlighter marks it. **Top matches** are open
  jobs scoring 75 or more. **Shortlist** and **Applied** are your tracker, through tests and interviews.
- **Apply** opens the real application page (the company's own site whenever the job is listed there) and tells the
  other person you're on it, so you never apply twice. When you come back, the site asks whether you applied.
- Every job shows why it matched, its cutoffs, the selection steps, and every place it's listed.
- **Add a job** saves a link from anywhere (on Android you can share straight to the app). If the checks had missed
  it, it's logged on the Coverage page.
- To try the website with made-up jobs and no database: `cd dashboard && npm install && npm run demo`.

## Changing what it looks for

Edit `profile.local.yaml` (roles, skills, places, cutoffs, companies), paste it into the `PROFILE_YAML` secret again,
and if you added companies, run **setup-companies** once more. `python -m jobhunt check` shows what the profile
adds up to without fetching anything; `python -m jobhunt boards --dry-run --site linkedin --max-units 1` does a
real search and prints the top results without touching the database.

## Keeping it running

- GitHub turns off scheduled workflows in a public repository after **60 days without a commit**. Push any small
  change (a profile edit counts) at least once every two months. If checks stop, the top of the site turns red.
- A search that keeps failing waits longer between tries (1, 2, 4, then 8 hours) and then catches up on the time it
  missed. After three failures in a row the admin (you) gets an alert. One board failing now and then is normal; check the
  Coverage page if a source fails all day.

## Ground rules this code keeps

- Job boards are read logged out, at low volume: at most 12 searches per board an hour. No accounts, no logins, no
  proxies, no captcha solving. If a site starts refusing, that search backs off instead of pushing harder. Most job
  boards' terms don't allow automated reading at all, so expect the occasional block and keep volumes where they are.
- It never applies on its own. It finds, ranks and reminds; the two of you apply.
- Secrets live only in GitHub and Vercel settings. The website gets the publishable key, which can read nothing
  unless you're signed in as one of the two invited emails.
- Grades and contact details never go to Gemini, and the real profile never goes into git.

## Tests

```bash
cd workers
pip install -r requirements-dev.txt
python -m pytest -q                                   # unit tests
TEST_PG_DSN="host=localhost user=postgres password=postgres dbname=postgres" python -m pytest -q   # plus database tests
cd ../dashboard && npm install && npm run typecheck && npm run build
```

The **tests** workflow runs all of it, with a real Postgres, on every push.
