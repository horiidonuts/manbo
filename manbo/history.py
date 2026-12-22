"""Focus history: every finished focus session becomes a star.

A session is stored as [end, minutes]: `end` is the wall-clock ms the session
ended at, which is the same on every synced device (they share the end time),
so it doubles as the session's id when phone and PC merge their histories.
Finished short breaks are kept the same way, in their own list: they show as a
dot on the line between the two stars around them.

Kept in ~/.local/share/manbo/history.json. The star layout below is mirrored
in the Android app (History.kt) so a day's constellation looks the same on
both: keep the two in step.
"""

import bisect
import datetime as dt
import json
import math
import os

from gi.repository import GLib, GObject

from .i18n import t
from .timer import FOCUS, SHORT


def _wall_ms():
    return GLib.get_real_time() // 1000


class History(GObject.Object):
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # what this device just recorded: {"sessions": [[end, minutes], ..], "breaks": [..]};
        # sync sends it on
        "added": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self, timer, settings):
        super().__init__()
        self._settings = settings
        self._path = os.path.join(GLib.get_user_data_dir(), "manbo", "history.json")
        self._sessions = {}   # end -> minutes
        self._breaks = {}     # end -> minutes, finished short breaks
        self._load()
        timer.connect("finished", self._on_finished)
        self._timer = timer

    @property
    def sessions(self):
        """All sessions as (end, minutes), oldest first."""
        return sorted(self._sessions.items())

    @property
    def breaks(self):
        """All short breaks as (end, minutes), oldest first."""
        return sorted(self._breaks.items())

    def wire(self):
        return [[end, m] for end, m in self.sessions]

    def wire_breaks(self):
        return [[end, m] for end, m in self.breaks]

    def merge(self, sessions, breaks=()):
        """Add sessions and breaks from another device. Returns the ones that were new here."""
        new = (_merge_into(self._sessions, sessions), _merge_into(self._breaks, breaks))
        if new[0] or new[1]:
            self._save()
            self.emit("changed")
        return new

    def _on_finished(self, _timer, finished, _next):
        if finished == FOCUS:
            store, minutes, key = self._sessions, self._settings["focus_minutes"], "sessions"
        elif finished == SHORT:
            store, minutes, key = self._breaks, self._settings["short_break_minutes"], "breaks"
        else:
            return
        end = self._timer.last_end_ms or _wall_ms()
        if end in store:
            return
        store[end] = minutes
        self._save()
        self.emit("changed")
        self.emit("added", {"sessions": [], "breaks": [], key: [[end, minutes]]})

    # -- storage -------------------------------------------------------------------

    def _load(self):
        try:
            with open(self._path, encoding="utf-8") as f:
                data = json.load(f)
            for end, minutes in data.get("sessions", []):
                self._sessions[int(end)] = int(minutes)
            for end, minutes in data.get("breaks", []):
                self._breaks[int(end)] = int(minutes)
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
            tmp = self._path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "sessions": self.wire(), "breaks": self.wire_breaks()}, f,
                          separators=(",", ":"))
            os.replace(tmp, self._path)
        except OSError as e:
            print(f"manbo: could not save history: {e}")


def _merge_into(store, items):
    """Add [end, minutes] items that aren't in `store` yet; returns the new ones."""
    new = []
    if not isinstance(items, (list, tuple)):
        return new
    for item in items:
        try:
            end, minutes = int(item[0]), int(item[1])
        except (TypeError, ValueError, IndexError):
            continue
        if end > 0 and 0 < minutes <= 24 * 60 and end not in store:
            store[end] = minutes
            new.append([end, minutes])
    return new


# -- stats ---------------------------------------------------------------------------

def local_day(end_ms):
    return dt.datetime.fromtimestamp(end_ms / 1000).date()


def week_start(day):
    return day - dt.timedelta(days=day.weekday())   # weeks start on Monday


def by_day(sessions):
    """{date: [(end, minutes), ...]} in time order."""
    days = {}
    for end, minutes in sessions:
        days.setdefault(local_day(end), []).append((end, minutes))
    return days


def streak(days, today):
    """Days in a row with at least one star, up to today (or yesterday: today isn't over)."""
    day = today if today in days else today - dt.timedelta(days=1)
    n = 0
    while day in days:
        n += 1
        day -= dt.timedelta(days=1)
    return n


def summary(sessions, today):
    days = by_day(sessions)
    monday = week_start(today)
    week = [days.get(monday + dt.timedelta(days=i), []) for i in range(7)]
    todays = days.get(today, [])
    return {
        "today_stars": len(todays),
        "today_minutes": sum(m for _e, m in todays),
        "week_minutes": sum(m for d in week for _e, m in d),
        "streak": streak(days, today),
        "total_stars": len(sessions),
    }


# -- periods: what the stars dialog shows at once ---------------------------------------

PERIODS = ("day", "week", "month", "year")


def period_start(period, day):
    if period == "week":
        return week_start(day)
    if period == "month":
        return day.replace(day=1)
    if period == "year":
        return day.replace(month=1, day=1)
    return day


def period_shift(period, start, n):
    """The start of the period `n` periods after the one starting at `start`."""
    if period == "week":
        return start + dt.timedelta(weeks=n)
    if period == "month":
        months = start.year * 12 + start.month - 1 + n
        return dt.date(months // 12, months % 12 + 1, 1)
    if period == "year":
        return dt.date(start.year + n, 1, 1)
    return start + dt.timedelta(days=n)


def period_days(period, start):
    """Every day of the period starting at `start`."""
    end = period_shift(period, start, 1)
    return [start + dt.timedelta(days=i) for i in range((end - start).days)]


def breaks_between(sessions, breaks):
    """How many short breaks ended between each two stars in a row: len(sessions) - 1 counts.

    `sessions` and `breaks` are (end, minutes) lists in time order."""
    ends = [end for end, _m in breaks]
    return [bisect.bisect_left(ends, b) - bisect.bisect_right(ends, a)
            for (a, _), (b, _) in zip(sessions, sessions[1:])]


def format_minutes(minutes):
    h, m = divmod(minutes, 60)
    hours, mins = t("h", "sa"), t("min", "dk")
    if h and m:
        return f"{h} {hours} {m} {mins}"
    return f"{h} {hours}" if h else f"{m} {mins}"


# -- star layout (mirrored in History.kt) ---------------------------------------------
#
# Each day is a column of the week's sky. Its stars are a little random walk:
# the first lands anywhere, every next one a step away from the one before, so
# a day's sessions join up into a constellation. Positions come from a PRNG
# seeded with the date, so they never move as the day gets more stars.

COLUMN_ASPECT = 2.4        # column height / width the walk is laid out in
STEP_MIN, STEP_MAX = 0.30, 0.52
MIN_GAP = 0.24
MARGIN_X, MARGIN_Y = 0.22, 0.07
TRIES = 24


def _mulberry32(seed):
    a = seed & 0xFFFFFFFF

    def imul(x, y):
        return (x * y) & 0xFFFFFFFF

    def nxt():
        nonlocal a
        a = (a + 0x6D2B79F5) & 0xFFFFFFFF
        t = imul(a ^ (a >> 15), 1 | a)
        t = ((t + imul(t ^ (t >> 7), 61 | t)) & 0xFFFFFFFF) ^ t
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296
    return nxt


def day_seed(day):
    return day.year * 10000 + day.month * 100 + day.day


def _walk(seed, count, aspect, step_min, step_max, min_gap, margin_x, margin_y):
    """A random walk of `count` stars in a box 1 wide and `aspect` tall; (x, y) fractions of it."""
    rnd = _mulberry32(seed)
    lo_y, hi_y = margin_y * aspect, (1 - margin_y) * aspect
    pts = []

    def inside(x, y):
        return margin_x <= x <= 1 - margin_x and lo_y <= y <= hi_y

    def gap(x, y):
        return min((math.hypot(x - px, y - py) for px, py in pts), default=9.0)

    for i in range(count):
        best, best_gap = None, -1.0
        for _ in range(TRIES):
            if i == 0:
                x = margin_x + rnd() * (1 - 2 * margin_x)
                y = lo_y + rnd() * (hi_y - lo_y)
            else:
                angle = rnd() * 2 * math.pi
                step = step_min + rnd() * (step_max - step_min)
                x = pts[-1][0] + math.cos(angle) * step
                y = pts[-1][1] + math.sin(angle) * step
                if not inside(x, y):
                    continue
            g = gap(x, y)
            if g > best_gap:
                best, best_gap = (x, y), g
            if g >= min_gap:
                break
        if best is None:   # boxed in: anywhere in the box
            best = (margin_x + rnd() * (1 - 2 * margin_x), lo_y + rnd() * (hi_y - lo_y))
        pts.append(best)
    return [(x, y / aspect) for x, y in pts]


def layout_day(day, count):
    """Positions of a day's `count` stars in its column of the week, as (x, y) fractions of it."""
    return _walk(day_seed(day), count, COLUMN_ASPECT, STEP_MIN, STEP_MAX, MIN_GAP, MARGIN_X, MARGIN_Y)


# A day on its own (the day view, and each day of the month) is a wide box instead of a column.
SKY_ASPECT = 0.5           # box height / width
SKY_STEP_MIN, SKY_STEP_MAX = 0.13, 0.22
SKY_MIN_GAP = 0.1
SKY_MARGIN_X, SKY_MARGIN_Y = 0.08, 0.13


def layout_sky(day, count):
    """Positions of a day's `count` stars in a box SKY_ASPECT as tall as wide, as (x, y) fractions."""
    return _walk(day_seed(day), count, SKY_ASPECT, SKY_STEP_MIN, SKY_STEP_MAX, SKY_MIN_GAP,
                 SKY_MARGIN_X, SKY_MARGIN_Y)


def star_scale(minutes):
    """Longer sessions make bigger stars (a 25-minute one is 1)."""
    return max(0.7, min(1.6, math.sqrt(minutes / 25)))
