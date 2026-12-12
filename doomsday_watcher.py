"""
Avengers: Doomsday ticket watcher for Star Cineplex (Bangladesh)

What it does:
  Every CHECK_EVERY_SECONDS it asks the Ki Chole API (the system behind
  starcineplex.com) whether any Avengers: Doomsday show is on sale.
  The moment one appears, it:
    1. sends a loud push notification to your phone (ntfy app, free)
    2. opens the booking page in your browser
    3. beeps (Windows)
  It keeps watching afterwards and tells you about NEW shows too, because the
  very first show of the first day is sometimes added later than the rest.

No installs needed beyond Python 3. Only uses the standard library.

Usage:
  python doomsday_watcher.py          run forever (Ctrl+C to stop)
  python doomsday_watcher.py --test   send a test notification and exit
  python doomsday_watcher.py --minutes 12   check every minute for 12 minutes,
                                          remembering alerts in state.json (GitHub Actions)
"""

import json
import os
import random
import sys
import time
import urllib.request
import webbrowser
from datetime import datetime

# ------------------------------------------------------------------
# SETTINGS: change these
# ------------------------------------------------------------------

# Make up a long, hard to guess name. Anyone who knows it can read your alerts.
# Subscribe to the exact same name in the ntfy app on your phone.
NTFY_TOPIC = os.environ.get("NTFY_TOPIC") or "CHANGE-ME-santo-doomsday-7f3k9q"

# How often to check, in seconds. 60 is fast enough and polite to the server.
CHECK_EVERY_SECONDS = 60

# Only care about branches whose name contains one of these words.
# Leave empty [] to get alerted for every branch.
# Branch names look like: "Bashundhara City Shopping Mall, Panthapath",
# "Shimanto Shambhar, Dhanmondi 2", "SKS Tower, Mohakhali",
# "Bangladesh Military Museum, Bijoy Shoroni", "Centrepoint, Uttara", ...
PREFERRED_BRANCHES = ["SKS Tower", "Military Museum", "Shimanto Shambhar", "Sony Square"]

# Open the booking page in your browser when tickets appear (PC only).
OPEN_BROWSER = True

# How many times to repeat the "BOOK NOW" push for the first opening,
# one minute apart, so you cannot sleep through it.
REPEAT_FIRST_ALERT = 5

# ------------------------------------------------------------------
# Things found by inspecting starcineplex.com (no need to change)
# ------------------------------------------------------------------
API = "https://api.kichole.com"
MOVIE_SLUG = "avengers-doomsday"
MOVIE_ID = "644a3bb9-0dca-4b45-87b4-f86c90936dc5"
BOOKING_PAGE = "https://starcineplex.com/movies/avengers-doomsday"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (personal ticket watcher; one request per minute)",
    "Accept": "application/json",
    "Origin": "https://starcineplex.com",
    "Referer": "https://starcineplex.com/",
}
DEAD_STATUSES = {"cancelled", "canceled", "draft", "rejected", "archived"}


def log(msg):
    print(f"[{datetime.now().strftime('%d %b %H:%M:%S')}] {msg}", flush=True)


def get_json(path):
    req = urllib.request.Request(API + path, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def notify(title, message, urgent=True, tags="rotating_light"):
    """Push to your phone through ntfy.sh (free, no account)."""
    try:
        req = urllib.request.Request(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=message.encode("utf-8"),
            headers={
                "Title": title.encode("ascii", "ignore").decode(),
                "Priority": "urgent" if urgent else "default",
                "Tags": tags,
                "Click": BOOKING_PAGE,
            },
            method="POST",
        )
        urllib.request.urlopen(req, timeout=20).read()
        log(f"Push sent: {title}")
    except Exception as e:
        log(f"Could not send push ({e})")


def beep():
    try:
        import winsound
        for _ in range(6):
            winsound.Beep(1500, 400)
            time.sleep(0.15)
    except Exception:
        print("\a", end="", flush=True)


def venue_names():
    names = {}
    try:
        for v in get_json("/catalog/api/venues"):
            n = v.get("name")
            names[v["id"]] = n.get("en", v["id"]) if isinstance(n, dict) else (n or v["id"])
    except Exception:
        pass
    return names


def movie_id():
    """Use the known ID, but re-read it from the slug in case it changes."""
    try:
        m = get_json(f"/catalog/api/movies/{MOVIE_SLUG}")
        return m.get("id", MOVIE_ID), m
    except Exception:
        return MOVIE_ID, None


def live_shows(mid, names):
    shows = get_json(f"/inventory/api/shows?movieId={mid}")
    today = datetime.now().strftime("%Y-%m-%d")
    out = []
    for s in shows:
        status = str(s.get("status", "")).lower()
        if status in DEAD_STATUSES or s.get("date", "") < today:
            continue
        s["_venue"] = names.get(s.get("venueId"), "Unknown branch")
        if PREFERRED_BRANCHES and not any(p.lower() in s["_venue"].lower() for p in PREFERRED_BRANCHES):
            continue
        out.append(s)
    out.sort(key=lambda s: (s.get("date", ""), s.get("time", "")))
    return out


def describe(s):
    price = s.get("priceRange") or {}
    tk = f", Tk {price.get('minPaisa', 0) // 100}" if price.get("minPaisa") else ""
    seats = s.get("onlineSeats", s.get("availableSeats", "?"))
    return f"{s.get('date')} {s.get('time')} | {s['_venue']} | {s.get('format', '')}{tk} | {seats} seats online | {s.get('status')}"


def check(state, names):
    mid, movie = movie_id()
    shows = live_shows(mid, names)
    selling = [s for s in shows if str(s.get("status", "")).lower() == "selling"]
    other = [s for s in shows if s not in selling]

    # Early heads up: shows created but not on sale yet (e.g. "Scheduled")
    new_other = [s for s in other if s["id"] not in state["seen_other"]]
    if new_other:
        state["seen_other"].update(s["id"] for s in new_other)
        lines = "\n".join(describe(s) for s in new_other[:8])
        notify("Doomsday shows appearing (not on sale yet)",
               f"Get ready, sales may open soon:\n{lines}", urgent=False, tags="eyes")

    new_selling = [s for s in selling if s["id"] not in state["seen_selling"]]
    if new_selling:
        first_time = not state["seen_selling"]
        state["seen_selling"].update(s["id"] for s in new_selling)
        earliest = selling[0]
        lines = "\n".join(describe(s) for s in new_selling[:10])
        title = "DOOMSDAY TICKETS ON SALE. BOOK NOW" if first_time else "New Doomsday shows added"
        msg = f"Earliest show: {describe(earliest)}\n\nNew:\n{lines}\n\nTap to open Star Cineplex."
        log(title + "\n" + msg)
        notify(title, msg, urgent=True)
        beep()
        if OPEN_BROWSER and first_time and "--minutes" not in sys.argv:
            webbrowser.open(BOOKING_PAGE)
        if first_time:
            state["repeat_left"] = REPEAT_FIRST_ALERT - 1
            state["repeat_msg"] = (title, msg)
    elif state.get("repeat_left", 0) > 0:
        state["repeat_left"] -= 1
        notify(*state["repeat_msg"], urgent=True)

    if movie and not state["seen_selling"]:
        flag = (movie.get("isNowShowing"), movie.get("bdReleaseMode"))
        if state.get("movie_flag") and flag != state["movie_flag"]:
            notify("Doomsday page changed on Star Cineplex",
                   f"Status is now {flag}. Check the site.", urgent=True, tags="warning")
        state["movie_flag"] = flag

    return len(selling), len(other)


def main():
    if "CHANGE-ME" in NTFY_TOPIC:
        log("Warning: you have not changed NTFY_TOPIC yet. Pick your own secret name.")

    if "--test" in sys.argv:
        notify("Test from your Doomsday watcher", "If you see this, alerts work.", urgent=True, tags="white_check_mark")
        beep()
        return

    names = venue_names()
    state = {"seen_selling": set(), "seen_other": set()}
    failures = 0

    if "--minutes" in sys.argv:
        cloud_run(int(sys.argv[sys.argv.index("--minutes") + 1]), names)
        return

    log(f"Watching Avengers: Doomsday every {CHECK_EVERY_SECONDS}s. Press Ctrl+C to stop.")
    notify("Doomsday watcher started", "I will scream when tickets go on sale.", urgent=False, tags="eyes")
    last_heartbeat = time.time()

    while True:
        try:
            n_sell, n_other = check(state, names)
            failures = 0
            log(f"Checked. Selling: {n_sell}, not on sale yet: {n_other}")
        except Exception as e:
            failures += 1
            log(f"Check failed ({e}). Failures in a row: {failures}")
            if failures == 10:
                notify("Doomsday watcher has a problem",
                       f"10 checks failed in a row ({e}). Check the site manually.", urgent=True, tags="warning")

        if time.time() - last_heartbeat > 6 * 3600:
            notify("Doomsday watcher still running", "No tickets yet. Still watching.", urgent=False, tags="hourglass")
            last_heartbeat = time.time()
            names = venue_names() or names

        time.sleep(CHECK_EVERY_SECONDS + random.randint(0, 10))


STATE_FILE = "state.json"


def load_state() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            s = json.load(f)
        s["seen_selling"] = set(s.get("seen_selling", []))
        s["seen_other"] = set(s.get("seen_other", []))
        if s.get("movie_flag"):
            s["movie_flag"] = tuple(s["movie_flag"])
        if s.get("repeat_msg"):
            s["repeat_msg"] = tuple(s["repeat_msg"])
        return s
    except FileNotFoundError:
        return {"seen_selling": set(), "seen_other": set()}


def save_state(s):
    out = dict(s)
    out["seen_selling"] = sorted(s["seen_selling"])
    out["seen_other"] = sorted(s["seen_other"])
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)


def cloud_run(minutes, names):
    """GitHub Actions mode: check every minute for `minutes`, remembering
    what was already alerted in state.json between runs."""
    if "CHANGE-ME" in NTFY_TOPIC:
        log("NTFY_TOPIC secret is not set in GitHub. Add it under Settings > Secrets and variables > Actions.")
        sys.exit(1)
    state = load_state()
    ok = 0
    end = time.time() + minutes * 60
    while True:
        try:
            n_sell, n_other = check(state, names)
            ok += 1
            state["fail_warned"] = False
            log(f"Checked. Selling: {n_sell}, not on sale yet: {n_other}")
        except Exception as e:
            log(f"Check failed ({e})")
        save_state(state)
        if time.time() + CHECK_EVERY_SECONDS > end:
            break
        time.sleep(CHECK_EVERY_SECONDS)
    if ok == 0:
        if not state.get("fail_warned"):
            notify("GitHub backup watcher cannot reach Star Cineplex",
                   "Every check in this run failed. Your PC watcher is now the only one working.",
                   urgent=False, tags="warning")
            state["fail_warned"] = True
            save_state(state)
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Stopped.")
