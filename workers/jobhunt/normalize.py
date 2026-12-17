"""Turn messy job text into clean, comparable values."""

from __future__ import annotations

import hashlib
import html
import re
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache

from bs4 import BeautifulSoup
from dateutil import parser as dateparser

IST = timezone(timedelta(hours=5, minutes=30))
_WS = re.compile(r"[ \t\r\f\v]+")
_NON_ALNUM = re.compile(r"[^a-z0-9+#]+")


def html_to_text(value: str | None) -> str:
    """HTML, escaped HTML or markdown in; readable plain text out (line breaks kept)."""
    if not value:
        return ""
    text = value
    if "&lt;" in text and "<" not in text:  # Greenhouse escapes its HTML
        text = html.unescape(text)
    if "<" in text and ">" in text and re.search(r"</?[a-zA-Z][^>]*>", text):
        soup = BeautifulSoup(text, "html.parser")
        for br in soup.find_all("br"):
            br.replace_with("\n")
        for block in soup.find_all(["p", "li", "div", "h1", "h2", "h3", "h4", "h5", "tr", "ul", "ol"]):
            block.append("\n")
        text = soup.get_text()
    text = html.unescape(text)
    text = re.sub(r"\*\*|__|`|^#+\s*", "", text, flags=re.M)  # light markdown cleanup
    lines = [_WS.sub(" ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def norm_key(value: str | None) -> str:
    """Lowercase words for whole-word matching: 'SDE-2 (Bengaluru)' -> 'sde 2 bengaluru'."""
    if not value:
        return ""
    return " ".join(_NON_ALNUM.sub(" ", value.lower()).split())


def lower_text(value: str | None) -> str:
    """Lowercased text with spaces collapsed, punctuation kept (for regex rules)."""
    if not value:
        return ""
    return " ".join(value.lower().split())


_COMPANY_SUFFIXES = {
    "private", "pvt", "limited", "ltd", "inc", "llc", "llp", "plc", "corp", "corporation", "co",
    "company", "gmbh", "technologies", "technology", "tech", "solutions", "software", "services",
    "india", "labs", "global", "group",
}


def norm_company(name: str | None) -> str:
    words = norm_key(name).split()
    if words and words[0] == "the" and len(words) > 1:
        words = words[1:]
    while len(words) > 1 and words[-1] in _COMPANY_SUFFIXES:
        words.pop()
    return " ".join(words)


_TITLE_NOISE = re.compile(
    r"\b(remote|hybrid|on ?site|wfh|work from home|bengaluru|bangalore|chennai|india|pan india|"
    r"fresher|freshers|new grad|2025|2026|2027|2028|batch|urgent|urgently|hiring|immediate joiners?)\b"
)


def norm_title(title: str | None) -> str:
    return " ".join(_TITLE_NOISE.sub(" ", norm_key(title)).split())


# --- locations ---------------------------------------------------------------

BENGALURU = ("bengaluru", "bangalore", "blr", "bengaluru urban", "bangalore urban")
CHENNAI = ("chennai", "madras")
OTHER_INDIAN_CITIES = (
    "hyderabad", "secunderabad", "pune", "mumbai", "navi mumbai", "thane", "delhi", "new delhi",
    "gurgaon", "gurugram", "noida", "greater noida", "ghaziabad", "faridabad", "kolkata",
    "ahmedabad", "gandhinagar", "kochi", "cochin", "thiruvananthapuram", "trivandrum", "coimbatore",
    "jaipur", "chandigarh", "mohali", "indore", "bhubaneswar", "mysuru", "mysore", "mangaluru",
    "mangalore", "visakhapatnam", "vizag", "nagpur", "lucknow", "vadodara", "surat", "goa",
    "bhopal", "patna", "guwahati", "dehradun", "kanpur", "varanasi", "hosur", "madurai",
    "tiruchirappalli", "trichy", "vijayawada", "nashik", "aurangabad", "raipur", "ranchi",
    "jamshedpur", "hubli", "belgaum", "belagavi", "manipal",
)
INDIAN_STATES = (
    "karnataka", "tamil nadu", "telangana", "maharashtra", "kerala", "gujarat", "haryana",
    "uttar pradesh", "west bengal", "rajasthan", "odisha", "andhra pradesh", "punjab",
    "madhya pradesh", "bihar", "assam", "uttarakhand",
)
FOREIGN = (
    "united states", "usa", "us", "u s", "canada", "united kingdom", "uk", "england", "london",
    "germany", "berlin", "munich", "france", "paris", "netherlands", "amsterdam", "ireland", "dublin",
    "singapore", "australia", "sydney", "melbourne", "japan", "tokyo", "china", "shanghai",
    "beijing", "shenzhen", "israel", "tel aviv", "uae", "dubai", "abu dhabi", "saudi", "riyadh",
    "qatar", "doha", "switzerland", "zurich", "sweden", "stockholm", "poland", "warsaw", "krakow",
    "spain", "madrid", "barcelona", "portugal", "lisbon", "brazil", "sao paulo", "mexico",
    "new york", "san francisco", "seattle", "austin", "boston", "chicago", "los angeles",
    "toronto", "vancouver", "bay area", "mountain view", "sunnyvale", "palo alto", "menlo park",
    "redmond", "san jose", "santa clara", "denver", "atlanta", "emea", "apac", "latam", "europe",
    "philippines", "manila", "vietnam", "indonesia", "jakarta", "malaysia", "kuala lumpur",
    "korea", "seoul", "taiwan", "taipei", "hong kong", "new zealand", "south africa", "nigeria",
    "kenya", "egypt", "pakistan", "bangladesh", "sri lanka", "nepal", "romania", "ukraine",
    "czech", "prague", "hungary", "budapest", "denmark", "copenhagen", "norway", "oslo", "finland",
    "helsinki", "belgium", "brussels", "austria", "vienna", "italy", "milan", "rome", "greece",
    "turkey", "istanbul", "argentina", "chile", "colombia", "peru", "costa rica",
)
_REMOTE_RE = re.compile(r"\b(remote|work from home|wfh|anywhere|distributed|home based)\b")
_HYBRID_RE = re.compile(r"\bhybrid\b")
_INDIA_RE = re.compile(r"\b(india|pan india|across india)\b")


@lru_cache(maxsize=4096)
def _phrase_re(phrase: str) -> re.Pattern:
    return re.compile(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])")


def has_phrase(text: str, phrase: str) -> bool:
    return bool(_phrase_re(phrase).search(text))


def classify_location(
    location: str | None,
    is_remote: bool | None = None,
    mode_hint: str | None = None,
    india_context: bool = False,
) -> tuple[str, str]:
    """(location_class, work_mode).

    location_class: bengaluru, chennai, pan_india_incl, india_unspecified, other_india,
    remote_india, remote_global, outside_india, unknown.
    work_mode: onsite, hybrid, remote, unknown.
    """
    text = norm_key(location)
    hint = norm_key(mode_hint)
    if is_remote or _REMOTE_RE.search(text) or _REMOTE_RE.search(hint):
        mode = "remote"
    elif _HYBRID_RE.search(text) or _HYBRID_RE.search(hint):
        mode = "hybrid"
    else:
        mode = "onsite" if text else "unknown"

    cities: set[str] = set()
    if any(has_phrase(text, p) for p in BENGALURU):
        cities.add("bengaluru")
    if any(has_phrase(text, p) for p in CHENNAI):
        cities.add("chennai")
    cities |= {c for c in OTHER_INDIAN_CITIES if has_phrase(text, c)}
    india = bool(_INDIA_RE.search(text)) or bool(cities) or any(has_phrase(text, s) for s in INDIAN_STATES)
    foreign = any(has_phrase(text, f) for f in FOREIGN)

    if mode == "remote":
        if india or (india_context and not foreign):
            return "remote_india", mode
        return "remote_global", mode
    if cities == {"bengaluru"}:
        return "bengaluru", mode
    if cities == {"chennai"}:
        return "chennai", mode
    if cities & {"bengaluru", "chennai"}:
        return "pan_india_incl", mode
    if cities:
        return "other_india", mode
    if india:
        return "india_unspecified", mode
    if foreign:
        return "outside_india", mode
    if india_context and text:
        return "india_unspecified", mode
    return "unknown", mode


def first_other_city(location: str | None) -> str | None:
    text = norm_key(location)
    found = sorted(c for c in OTHER_INDIAN_CITIES if has_phrase(text, c))
    return found[0] if found else None


# --- identity ----------------------------------------------------------------

POST_SOURCES = frozenset({"linkedin_post", "tavily", "web"})


def sha1(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()


def fingerprint(source: str, url: str, company: str, title: str, location: str | None, location_class: str) -> str:
    """Same company + same title + same city = same job, whichever site it came from."""
    if source in POST_SOURCES:
        return "post:" + sha1(url.strip())
    city = location_class
    if location_class == "other_india":
        city = first_other_city(location) or location_class
    elif location_class in ("remote_india", "remote_global"):
        city = "remote"
    return sha1(f"{norm_company(company)}|{norm_title(title)}|{city}")


def content_hash(text: str) -> str | None:
    """Only full descriptions get a hash, so a short snippet never counts as an 'update'."""
    cleaned = " ".join(text.split())
    return sha1(cleaned) if len(cleaned) >= 200 else None


# --- dates -------------------------------------------------------------------


def to_utc(value) -> datetime | None:
    """datetime, date, epoch milliseconds or text in; aware UTC datetime out."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    if isinstance(value, date):
        return datetime.combine(value, time(0, 0), tzinfo=IST).astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 10**11 else value
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    try:
        parsed = dateparser.parse(str(value))
    except (ValueError, OverflowError):
        return None
    return to_utc(parsed) if parsed else None


_POSTED_DAYS = re.compile(r"(\d+)\+?\s*days?\s*ago", re.I)


def parse_posted_text(text: str | None, now: datetime) -> datetime | None:
    """Workday-style 'Posted Today', 'Posted Yesterday', 'Posted 3 Days Ago', 'Posted 30+ Days Ago'."""
    if not text:
        return None
    low = text.lower()
    if "today" in low or "just" in low or "hour" in low:
        return now
    if "yesterday" in low:
        return now - timedelta(days=1)
    m = _POSTED_DAYS.search(low)
    if m:
        return now - timedelta(days=int(m.group(1)))
    return None
