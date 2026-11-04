"""Watch the Pawar Public School (Nanded City) online admission page and send a
WhatsApp alert when a 7th standard form is listed and when it opens.

Run modes:
    python monitor.py                 normal check (used by the scheduled workflow)
    python monitor.py --test          send a test alert to every configured channel
    python monitor.py --html FILE     parse a saved HTML file instead of fetching (offline testing)

Configuration (environment variables / GitHub secrets):
    WHATSAPP_RECIPIENTS   "919812345678:APIKEY" pairs, comma separated (CallMeBot)
    NTFY_TOPIC            optional backup push channel (ntfy.sh topic name)
    TARGET_GRADE          grade number to watch for (default 7)
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

URL = "https://ppsnandedcity.ppctschools.com/RITeSchool/Admission/onlineadmissionui.aspx"
STATE_FILE = Path(__file__).with_name("state.json")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TARGET_GRADE = int(os.environ.get("TARGET_GRADE", "7"))
FAILURE_ALERT_AFTER = 12  # consecutive failed checks (~2 hours at a 10 minute interval)

DATE_RE = re.compile(r"\d{1,2}-[A-Za-z]{3}-\d{4}\s+\d{1,2}:\d{2}\s*[AP]M", re.I)
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8,
         "IX": 9, "X": 10, "XI": 11, "XII": 12}
WORDS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
         "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12}
GRADE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])(XII|XI|IX|X|VIII|VII|VI|IV|V|III|II|I|1[0-2]|[1-9]|"
    r"first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth)"
    r"(?:st|nd|rd|th)?(?![A-Za-z0-9])",
    re.I,
)
RANGE_SEP_RE = re.compile(r"^\s*(to|-|–|—|till|upto|up to)\s*$", re.I)


# ---------------------------------------------------------------- parsing

def grade_numbers(text):
    """Return (numbers, is_range) found in a standard name like 'Std VII' or 'I to VIII'."""
    matches = list(GRADE_TOKEN_RE.finditer(text))
    nums = []
    for m in matches:
        tok = m.group(1)
        if tok.isdigit():
            nums.append(int(tok))
        elif tok.lower() in WORDS:
            nums.append(WORDS[tok.lower()])
        else:
            nums.append(ROMAN[tok.upper()])
    is_range = (
        len(matches) == 2
        and RANGE_SEP_RE.match(text[matches[0].end():matches[1].start()]) is not None
    )
    return nums, is_range


def is_target(standard):
    nums, is_range = grade_numbers(standard)
    if is_range:
        lo, hi = sorted(nums)
        return lo <= TARGET_GRADE <= hi
    return TARGET_GRADE in nums


def parse_when(text):
    m = DATE_RE.search(text or "")
    if not m:
        return None
    clean = re.sub(r"\s+", " ", m.group()).upper()
    clean = re.sub(r"\s*([AP]M)$", r" \1", clean)
    try:
        return dt.datetime.strptime(clean, "%d-%b-%Y %I:%M %p").replace(tzinfo=IST)
    except ValueError:
        return None


def parse_rows(html):
    """Extract rows of the 'Standard List' table: standard, opens, closes."""
    soup = BeautifulSoup(html, "html.parser")
    page_text = soup.get_text(" ", strip=True)
    if "standard list" not in page_text.lower():
        raise RuntimeError("'Standard List' section not found; the page may be down or redesigned")

    rows = []
    for tr in soup.find_all("tr"):
        if tr.find("table"):  # skip layout rows that wrap nested tables
            continue
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        date_cells = [c for c in cells if DATE_RE.search(c)]
        if len(date_cells) < 2:
            continue
        standard = next((c for c in cells if c and not DATE_RE.search(c)), "")
        if not standard:
            continue
        rows.append({
            "standard": standard,
            "opens": DATE_RE.search(date_cells[0]).group(),
            "closes": DATE_RE.search(date_cells[1]).group(),
        })
    return rows


def fetch_page():
    headers = {"User-Agent": "Mozilla/5.0 (admission-page-watcher)"}
    last_err = None
    for attempt in range(3):
        try:
            r = requests.get(URL, headers=headers, timeout=30)
            r.raise_for_status()
            return r.text
        except requests.RequestException as e:
            last_err = e
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"could not fetch page: {last_err}")


# ---------------------------------------------------------------- notifying

def send_whatsapp(text):
    recipients = [r.strip() for r in os.environ.get("WHATSAPP_RECIPIENTS", "").split(",") if r.strip()]
    sent = 0
    for rec in recipients:
        phone, _, apikey = rec.partition(":")
        url = (f"https://api.callmebot.com/whatsapp.php?phone={quote(phone.strip())}"
               f"&text={quote(text)}&apikey={quote(apikey.strip())}")
        try:
            r = requests.get(url, timeout=30)
            ok = r.ok and "error" not in r.text.lower()
            print(f"WhatsApp -> {phone[:4]}****: HTTP {r.status_code} {'ok' if ok else r.text[:200]}")
            sent += ok
        except requests.RequestException as e:
            print(f"WhatsApp -> {phone[:4]}****: failed ({e})")
    return sent


def send_ntfy(title, text, urgent=True):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return 0
    try:
        r = requests.post(
            f"https://ntfy.sh/{topic}",
            data=text.encode("utf-8"),
            headers={"Title": title, "Priority": "urgent" if urgent else "default",
                     "Tags": "school", "Click": URL},
            timeout=30,
        )
        print(f"ntfy: HTTP {r.status_code}")
        return int(r.ok)
    except requests.RequestException as e:
        print(f"ntfy: failed ({e})")
        return 0


def notify(title, body, urgent=True):
    text = f"{title}\n\n{body}\n\n{URL}"
    print("NOTIFY:", text.replace("\n", " | "))
    delivered = send_whatsapp(text) + send_ntfy(title, body, urgent)
    if delivered == 0:
        print("WARNING: no channel delivered this alert")
    return delivered


# ---------------------------------------------------------------- state + main

def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"baseline_done": False, "seen": {}, "failures": 0}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def check(html, state, now):
    rows = parse_rows(html)
    print(f"Found {len(rows)} standard row(s): {[r['standard'] for r in rows]}")
    first_run = not state.get("baseline_done")

    for row in rows:
        key = row["standard"]
        seen = state["seen"].get(key, {})
        opens_at = parse_when(row["opens"])
        closes_at = parse_when(row["closes"])
        is_open = (opens_at is None or now >= opens_at) and (closes_at is None or now < closes_at)
        when = f"Opens: {row['opens']}\nCloses: {row['closes']}"

        if is_target(key):
            if not seen.get("listed"):
                if is_open:
                    notify(f"🚨 {TARGET_GRADE}th std admission form is OPEN NOW", f"{key}\n{when}")
                    seen["open_notified"] = True
                else:
                    notify(f"📢 {TARGET_GRADE}th std admission form announced", f"{key}\n{when}")
                seen["listed"] = True
            elif is_open and not seen.get("open_notified"):
                notify(f"🚨 {TARGET_GRADE}th std admission form is OPEN NOW", f"{key}\n{when}")
                seen["open_notified"] = True
        elif not seen.get("listed"):
            # Any other new standard: a quieter heads-up, in case the listing
            # uses wording the grade matcher doesn't recognise.
            if not first_run:
                notify("New standard added on PPS admission page", f"{key}\n{when}", urgent=False)
            seen["listed"] = True

        state["seen"][key] = seen

    state["baseline_done"] = True
    return state


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="send a test alert and exit")
    ap.add_argument("--html", help="parse this HTML file instead of fetching the site")
    args = ap.parse_args()

    if args.test:
        n = notify("✅ PPS admission watcher test", "If you got this, alerts are working.")
        sys.exit(0 if n else 1)

    state = load_state()
    now = dt.datetime.now(IST)
    try:
        html = Path(args.html).read_text(encoding="utf-8") if args.html else fetch_page()
        state = check(html, state, now)
        state["failures"] = 0
    except Exception as e:  # keep running on transient errors, but don't fail silently forever
        state["failures"] = state.get("failures", 0) + 1
        print(f"Check failed ({state['failures']} in a row): {e}")
        if state["failures"] == FAILURE_ALERT_AFTER:
            notify("⚠️ PPS admission watcher can't read the page",
                   f"{state['failures']} checks in a row failed. Last error: {e}\n"
                   "Please check the page manually.", urgent=False)
    save_state(state)


if __name__ == "__main__":
    main()
