"""The stars dialog: a week of night sky, one constellation per day, and stats."""

import datetime as dt
import math

import cairo

from gi.repository import Adw, GObject, Gtk, Pango, PangoCairo

from .i18n import t, turkish
from .history import (
    PERIODS, SKY_ASPECT, breaks_between, by_day, format_minutes, layout_day, layout_sky, period_days,
    period_shift, period_start, star_scale, summary, week_start, _mulberry32,
)
from .themes import THEMES, WHITE, hex_to_rgb, mix, palette



def day_names():
    return (("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz") if turkish()
            else ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))


def month_name(month):
    names = (("Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara") if turkish()
             else ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"))
    return names[month - 1]


def full_month_name(month):
    names = (("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim",
              "Kasım", "Aralık") if turkish()
             else ("January", "February", "March", "April", "May", "June", "July", "August", "September",
                   "October", "November", "December"))
    return names[month - 1]


def short_date(d):
    return f"{d.day} {month_name(d.month)}" if turkish() else f"{month_name(d.month)} {d.day}"
STAR_R = 8.5           # radius of a 25-minute star, px
LABEL_BAND = 40        # room for the day names under the sky
SKY_HEIGHT = 280
FADE = 150             # px between the week row and the stars: the horizon glow fades out here
# The whole dialog is one twilight sky, painted behind everything (colors taken from an anime
# evening sky, turned upside down): a light yellow glow and a thin band of pink at the horizon
# with a few wisps of cloud, a long fade through mauve and lavender, periwinkle and royal blue
# behind the stars, indigo and navy behind the stats, and all but black violet at the bottom.
# The same in the Android app (StarsSheet.kt).
HORIZON_STOPS = ((0, "#FFF1CF"), (22, "#FFE5DD"), (44, "#FCD1D2"), (66, "#F1C4CF"), (96, "#DFB3CA"),
                 (130, "#C7A1C8"), (170, "#B495CA"), (215, "#A18BCB"), (270, "#817ACC"))   # px from the top
NIGHT_STOPS = ((0.45, "#686AC8"), (0.53, "#4C54C2"), (0.60, "#3741B1"), (0.67, "#2A339C"),
               (0.75, "#1A1F7D"), (0.83, "#0D0F5D"), (0.91, "#070941"), (1.0, "#0D0817"))   # of the height
CLOUD = (1.0, 0.96, 0.93)
HEADER_ROOM = 53       # the header bar (47 px) floats over the top of the sky, plus a little air

# The logo's four-pointed star, one quarter of it (top tip -> right tip), radius 1.
_QUARTER = ((0.0, -1.0, 0.1799, -0.5272, 0.3536, -0.3534),
            (0.5273, -0.1797, 1.0, 0.0, 1.0, 0.0))


def star_path(cr, cx, cy, r):
    cr.move_to(cx, cy - r)
    for q in range(4):   # rotate the quarter by 90° four times
        c, s = math.cos(q * math.pi / 2), math.sin(q * math.pi / 2)
        for seg in _QUARTER:
            pts = []
            for i in range(0, 6, 2):
                x, y = seg[i], seg[i + 1]
                pts += [cx + (x * c - y * s) * r, cy + (x * s + y * c) * r]
            cr.curve_to(*pts)
    cr.close_path()


def sky_colors(theme):
    """The sky itself is the same twilight for every theme; its stars are the theme's."""
    bg = hex_to_rgb(palette(theme, "focus")["bg"])
    return {"star": mix(bg, WHITE, 0.55)}


def _css_rgb(rgb, alpha=None):
    r, g, b = (round(c * 255) for c in rgb)
    return f"rgba({r}, {g}, {b}, {alpha})" if alpha is not None else f"rgb({r}, {g}, {b})"


def sky_stops(h):
    """The twilight's color stops as (offset 0..1, rgb) for a sky `h` px tall."""
    stops, last = [], -1.0
    for at, color in [(px / max(h, 1), c) for px, c in HORIZON_STOPS] + list(NIGHT_STOPS):
        last = min(1.0, max(at, last + 0.002))
        stops.append((last, hex_to_rgb(color)))
    return stops


def paint_sky(cr, w, h, star):
    """The whole twilight: gradient, wisps of cloud at the horizon, stardust where it's dark."""
    grad = cairo.LinearGradient(0, 0, 0, h)
    for at, rgb in sky_stops(h):
        grad.add_color_stop_rgb(at, *rgb)
    cr.set_source(grad)
    cr.paint()

    rnd = _mulberry32(7)
    for _ in range(4 + int(w / 90)):   # long, flat, soft-edged puffs, thinning out downwards
        cx, cy = rnd() * w, 8 + rnd() ** 1.6 * 170
        fade = max(0.0, 1 - cy / 210)
        for _ in range(3 + int(rnd() * 3)):
            x, y = cx + (rnd() - 0.5) * 160, cy + (rnd() - 0.5) * 14
            rx = 50 + rnd() * 90
            ry = rx * (0.10 + rnd() * 0.08)
            alpha = (0.16 + rnd() * 0.22) * fade
            cr.save()
            cr.translate(x, y)
            cr.scale(rx, ry)
            puff = cairo.RadialGradient(0, 0, 0, 0, 0, 1)
            puff.add_color_stop_rgba(0, *CLOUD, alpha)
            puff.add_color_stop_rgba(1, *CLOUD, 0)
            cr.set_source(puff)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.fill()
            cr.restore()

    for _ in range(int(w * h / 1500)):   # stardust, more of it the darker the sky
        x, y, size = rnd() * w, rnd() * h, 0.5 + rnd() * 0.8
        alpha = (0.15 + rnd() * 0.35) * min(1.0, max(0.0, (y / h - 0.3) / 0.35))
        if alpha > 0.01:
            cr.set_source_rgba(*star, alpha)
            cr.arc(x, y, size, 0, 2 * math.pi)
            cr.fill()


class SkyBackdrop(Gtk.DrawingArea):
    """Paints the twilight behind the whole dialog."""

    def __init__(self):
        super().__init__(hexpand=True, vexpand=True)
        self.theme = "blossom"
        self.set_draw_func(lambda _a, cr, w, h: paint_sky(cr, w, h, sky_colors(self.theme)["star"]))


def stars_css():
    """Everything on the twilight is see-through; the stat cards are frosted glass."""
    rules = [
        ".stars-dialog-view, .stars-dialog-view headerbar, .stars-dialog-view scrolledwindow "
        "{ background: none; box-shadow: none; }",
        ".stars-dialog-view headerbar { color: #2A2140; }",
        ".stars-nav { color: #2A2140; }",
    ]
    for key in THEMES:
        star = sky_colors(key)["star"]
        rules.append(
            f".stars-sky.theme-{key} .stars-stat {{ background-color: {_css_rgb(star, 0.1)}; "
            f"color: {_css_rgb(star)}; box-shadow: none; }}"
        )
    return "\n".join(rules)


# what each period's sky needs, px: its height, and the radius of a full-size star in it
SKY_HEIGHTS = {"day": 300, "week": SKY_HEIGHT, "month": 340, "year": 330}
MONTH_HEAD = 20        # the day names over the month's grid
YEAR_LABELS = 34       # the month names left of the year's rows


def _plural_stars(n):
    return t(f"{n} {'star' if n == 1 else 'stars'}", f"{n} yıldız")


def _lerp(a, b, k):
    return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k


class SkyView(Gtk.DrawingArea):
    """The stars of one period: a day, a week (a column a day), a month (a calendar) or a year.

    `days` and `breaks` are {date: [(end, minutes), ..]}: the stars, and the short breaks that
    show as a dot on the line between two stars."""

    __gsignals__ = {
        "day-picked": (GObject.SignalFlags.RUN_FIRST, None, (object,)),   # a day of the month / year
    }

    def __init__(self):
        super().__init__(content_height=SKY_HEIGHT, hexpand=True, has_tooltip=True)
        self.period = "week"
        self.start = week_start(dt.date.today())
        self.days = {}
        self.breaks = {}
        self.theme = "blossom"
        self._stars = []   # (x, y, end, minutes) as last drawn, for tooltips
        self._cells = []   # (x0, y0, x1, y1, day): the days of the month / year, for tooltips and clicks
        self.set_draw_func(self._draw)
        self.connect("query-tooltip", self._on_tooltip)
        click = Gtk.GestureClick()
        click.connect("released", self._on_click)
        self.add_controller(click)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda _c, x, y: self.set_cursor_from_name("pointer" if self._cell_at(x, y) else None))
        self.add_controller(motion)

    def show(self, period, start, days, breaks, theme):
        self.period, self.start, self.days, self.breaks, self.theme = period, start, days, breaks, theme
        self.set_content_height(SKY_HEIGHTS[period])
        self.queue_draw()

    # -- drawing ----------------------------------------------------------------------

    def _draw(self, _area, cr, w, h):
        colors = sky_colors(self.theme)
        self._stars, self._cells = [], []
        # (the twilight itself is the SkyBackdrop behind the whole dialog)
        getattr(self, f"_draw_{self.period}")(cr, w, h, colors["star"], dt.date.today())

    def _constellation(self, cr, pts, sessions, day_breaks, star_r, star, dot_r, record=True):
        """A day's stars joined in the order they were earned; a short break in between is a dot
        on the way, with the line stopping short of it on both sides: star — • — star."""
        gap = dot_r + max(2.0, dot_r * 1.4)
        cr.set_line_width(max(0.8, min(1.4, star_r * 0.16)))
        dots = []
        for (a, b), n in zip(zip(pts, pts[1:]), breaks_between(sessions, day_breaks)):
            nodes = [a] + [_lerp(a, b, k / (n + 1)) for k in range(1, n + 1)] + [b]
            dots += nodes[1:-1]
            for j, (p, q) in enumerate(zip(nodes, nodes[1:])):
                length = math.hypot(q[0] - p[0], q[1] - p[1])
                g0 = gap if j > 0 else 0.0                 # a dot at this end: stop short of it
                g1 = gap if j < len(nodes) - 2 else 0.0
                if length <= g0 + g1 + 1:
                    continue
                cr.move_to(*_lerp(p, q, g0 / length))
                cr.line_to(*_lerp(p, q, 1 - g1 / length))
                cr.set_source_rgba(*star, 0.32)
                cr.stroke()
        cr.set_source_rgba(*star, 0.75)
        for x, y in dots:
            cr.arc(x, y, dot_r, 0, 2 * math.pi)
            cr.fill()

        for (x, y), (end, minutes) in zip(pts, sessions):
            r = star_r * star_scale(minutes)
            halo = cairo.RadialGradient(x, y, 0, x, y, r * 2.4)
            halo.add_color_stop_rgba(0, *star, 0.34)
            halo.add_color_stop_rgba(1, *star, 0.0)
            cr.set_source(halo)
            cr.arc(x, y, r * 2.4, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(*star)
            star_path(cr, x, y, r)
            cr.fill()
            if record:
                self._stars.append((x, y, end, minutes))

    def _empty(self, cr, w, h, star, text):
        cr.set_source_rgba(*star, 0.75)
        layout = self.create_pango_layout(text)
        desc = self.get_pango_context().get_font_description().copy()
        desc.set_absolute_size(13 * Pango.SCALE)
        layout.set_font_description(desc)
        layout.set_width(int((w - 64) * Pango.SCALE))   # wraps on narrow windows
        layout.set_alignment(Pango.Alignment.CENTER)
        _lw, lh = layout.get_pixel_size()
        cr.move_to(32, h / 2 - lh / 2 - 4)
        PangoCairo.show_layout(cr, layout)

    def _text(self, cr, text, x, y, size, alpha, star, bold=False, align=0.5):
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL,
                            cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(size)
        cr.set_source_rgba(*star, alpha)
        ext = cr.text_extents(text)
        cr.move_to(x - ext.x_advance * align, y)
        cr.show_text(text)

    def _draw_day(self, cr, w, h, star, today):
        day = self.start
        sessions = self.days.get(day, [])
        if not sessions:
            self._empty(cr, w, h, star,
                        t("The sky's a little empty… shall we light the first star? 🌙",
                          "Gökyüzü biraz boş… ilk yıldızı yakalım mı? 🌙") if day == today
                        else t("A quiet day in the sky 🌙", "Gökyüzü o gün sessizdi 🌙"))
            return
        bw = min(w - 32, (h - 24) / SKY_ASPECT)   # the day's box, as big as fits
        bh = bw * SKY_ASPECT
        x0, y0 = (w - bw) / 2, (h - bh) / 2
        pts = [(x0 + px * bw, y0 + py * bh) for px, py in layout_sky(day, len(sessions))]
        self._constellation(cr, pts, sessions, self.breaks.get(day, []), STAR_R * 1.3, star, 2.4)

    def _draw_week(self, cr, w, h, star, today):
        col_w = w / 7
        star_r = min(STAR_R, col_w * 0.1)   # a narrow sky gets smaller stars
        sky_h = h - LABEL_BAND
        any_stars = False
        for i in range(7):
            day = self.start + dt.timedelta(days=i)
            sessions = self.days.get(day, [])
            x0 = i * col_w

            # today: a soft glow behind its column, brightest at its name, fading out at both ends
            if day == today:
                glow = cairo.LinearGradient(0, 0, 0, h)
                glow.add_color_stop_rgba(0, *star, 0.0)
                glow.add_color_stop_rgba(0.8, *star, 0.10)
                glow.add_color_stop_rgba(1, *star, 0.0)
                cr.set_source(glow)
                cr.rectangle(x0 + 4, 0, col_w - 8, h)
                cr.fill()

            alpha = 0.95 if day == today else (0.35 if day > today else 0.6)
            for text, dy in ((day_names()[i], 17), (str(day.day), 31)):
                self._text(cr, text, x0 + col_w / 2, sky_h + dy, 11, alpha, star, bold=day == today)

            if not sessions:
                continue
            any_stars = True
            pts = [(x0 + px * col_w, 6 + py * (sky_h - 12))
                   for px, py in layout_day(day, len(sessions))]
            self._constellation(cr, pts, sessions, self.breaks.get(day, []), star_r, star, 1.8)

        if not any_stars:
            self._empty(cr, w, sky_h, star,
                        t("The sky's a little empty… shall we light the first star? 🌙",
                          "Gökyüzü biraz boş… ilk yıldızı yakalım mı? 🌙")
                        if self.start == week_start(today)
                        else t("A quiet week in the sky 🌙", "Gökyüzü bu hafta sessizdi 🌙"))

    def _draw_month(self, cr, w, h, star, today):
        first = week_start(self.start)
        last = period_shift("month", self.start, 1) - dt.timedelta(days=1)
        rows = (week_start(last) - first).days // 7 + 1
        col_w, row_h = w / 7, (h - MONTH_HEAD) / rows
        for i, name in enumerate(day_names()):
            self._text(cr, name, (i + 0.5) * col_w, 13, 10, 0.55, star)
        for i in range((last - first).days + 1):
            day = first + dt.timedelta(days=i)
            if day < self.start:
                continue
            x0, y0 = (i % 7) * col_w, MONTH_HEAD + (i // 7) * row_h
            self._cells.append((x0, y0, x0 + col_w, y0 + row_h, day))
            # each day a pane of night, today a little brighter
            cr.set_source_rgba(*star, 0.13 if day == today else 0.05)
            _round_rect(cr, x0 + 2, y0 + 2, col_w - 4, row_h - 4, 6)
            cr.fill()
            alpha = 0.95 if day == today else (0.3 if day > today else 0.55)
            self._text(cr, str(day.day), x0 + 7, y0 + 13, 9.5, alpha, star, bold=day == today, align=0)

            sessions = self.days.get(day, [])
            if not sessions:
                continue
            # its constellation, the same shape as in the day view, in what's left of the cell
            bw = min(col_w - 8, (row_h - 14) / SKY_ASPECT)
            bh = bw * SKY_ASPECT
            bx, by = x0 + (col_w - bw) / 2, y0 + 12 + (row_h - 14 - bh) / 2
            pts = [(bx + px * bw, by + py * bh) for px, py in layout_sky(day, len(sessions))]
            self._constellation(cr, pts, sessions, self.breaks.get(day, []), max(2.2, bw * 0.045),
                                star, 1.0, record=False)

    def _draw_year(self, cr, w, h, star, today):
        year = self.start.year
        cell_w, row_h = (w - YEAR_LABELS - 8) / 31, h / 12
        for m in range(12):
            cy = (m + 0.5) * row_h
            current = today.year == year and today.month == m + 1
            self._text(cr, month_name(m + 1), YEAR_LABELS - 6, cy + 4, 10, 0.9 if current else 0.55, star,
                       bold=current, align=1)
            for d in range(31):
                try:
                    day = dt.date(year, m + 1, d + 1)
                except ValueError:   # no 30 February
                    break
                cx = YEAR_LABELS + (d + 0.5) * cell_w
                self._cells.append((cx - cell_w / 2, cy - row_h / 2, cx + cell_w / 2, cy + row_h / 2, day))
                n = len(self.days.get(day, []))
                if day == today:
                    cr.set_source_rgba(*star, 0.18)
                    cr.arc(cx, cy, min(cell_w, row_h) * 0.48, 0, 2 * math.pi)
                    cr.fill()
                if not n:   # a speck of dust keeps the shape of the year
                    cr.set_source_rgba(*star, 0.08 if day > today else 0.18)
                    cr.arc(cx, cy, 1.0, 0, 2 * math.pi)
                    cr.fill()
                    continue
                r = min(cell_w, row_h) * min(0.42, 0.22 + 0.04 * n)   # more stars that day, a bigger star
                halo = cairo.RadialGradient(cx, cy, 0, cx, cy, r * 1.8)
                halo.add_color_stop_rgba(0, *star, 0.3)
                halo.add_color_stop_rgba(1, *star, 0.0)
                cr.set_source(halo)
                cr.arc(cx, cy, r * 1.8, 0, 2 * math.pi)
                cr.fill()
                cr.set_source_rgb(*star)
                star_path(cr, cx, cy, r)
                cr.fill()

    # -- pointer ----------------------------------------------------------------------

    def _cell_at(self, x, y):
        for x0, y0, x1, y1, day in self._cells:
            if x0 <= x < x1 and y0 <= y < y1:
                return day
        return None

    def _on_click(self, _gesture, _n, x, y):
        day = self._cell_at(x, y)
        if day is not None:
            self.emit("day-picked", day)

    def _on_tooltip(self, _area, x, y, _keyboard, tooltip):
        day = self._cell_at(x, y)
        if day is not None:
            sessions = self.days.get(day, [])
            text = f"{day_names()[day.weekday()]} {short_date(day)}"
            if sessions:
                text += f" · {_plural_stars(len(sessions))} · {format_minutes(sum(m for _e, m in sessions))}"
            tooltip.set_text(text)
            return True
        best = min(self._stars, key=lambda s: math.hypot(s[0] - x, s[1] - y), default=None)
        if best is None or math.hypot(best[0] - x, best[1] - y) > 16:
            return False
        when = dt.datetime.fromtimestamp(best[2] / 1000)
        tooltip.set_text(f"{day_names()[when.weekday()]} {when:%H:%M} · {format_minutes(best[3])}")
        return True


def _round_rect(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


class _Stat(Gtk.Box):
    def __init__(self, caption):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2,
                         css_classes=["card", "stars-stat"], hexpand=True)
        self.value = Gtk.Label(css_classes=["title-2"], xalign=0)
        self.caption = Gtk.Label(label=caption, css_classes=["dim-label", "caption"], xalign=0,
                                 wrap=True)
        self.append(self.value)
        self.append(self.caption)


def period_names():
    return (t("Day", "Gün"), t("Week", "Hafta"), t("Month", "Ay"), t("Year", "Yıl"))


def _relative(period, start, today):
    """0 = the period today is in, 1 = the one before it, None = any other."""
    now = period_start(period, today)
    return 0 if start == now else (1 if start == period_shift(period, now, -1) else None)


def period_title(period, start, today):
    rel = _relative(period, start, today)
    if period == "day":
        if rel is not None:
            return (t("Today", "Bugün"), t("Yesterday", "Dün"))[rel]
        return f"{day_names()[start.weekday()]} {short_date(start)}"
    if period == "week":
        if rel is not None:
            return (t("This week", "Bu hafta"), t("Last week", "Geçen hafta"))[rel]
        return f"{short_date(start)} – {short_date(start + dt.timedelta(days=6))}"
    if period == "month":
        if rel is not None:
            return (t("This month", "Bu ay"), t("Last month", "Geçen ay"))[rel]
        return f"{full_month_name(start.month)} {start.year}"
    if rel is not None:
        return (t("This year", "Bu yıl"), t("Last year", "Geçen yıl"))[rel]
    return str(start.year)


def period_phrase(period, start, today):
    """"today", "last week", "that month": for the stats."""
    rel = _relative(period, start, today)
    i = 2 if rel is None else rel
    return {
        "day": (t("today", "bugün"), t("yesterday", "dün"), t("that day", "o gün")),
        "week": (t("this week", "bu hafta"), t("last week", "geçen hafta"), t("that week", "o hafta")),
        "month": (t("this month", "bu ay"), t("last month", "geçen ay"), t("that month", "o ay")),
        "year": (t("this year", "bu yıl"), t("last year", "geçen yıl"), t("that year", "o yıl")),
    }[period][i]


class StarsDialog(Adw.Dialog):
    def __init__(self, history, settings):
        super().__init__(title=t("Your stars", "Yıldızların"), content_width=600, content_height=760)
        self._history = history
        self._settings = settings
        self._period = settings["stars_period"]
        self._start = period_start(self._period, dt.date.today())

        self.sky = SkyView()
        self.sky.connect("day-picked", lambda _s, day: self._show("day", day))
        self._prev = Gtk.Button(icon_name="go-previous-symbolic", css_classes=["flat", "circular"])
        self._next = Gtk.Button(icon_name="go-next-symbolic", css_classes=["flat", "circular"])
        self._prev.connect("clicked", lambda *_: self._move(-1))
        self._next.connect("clicked", lambda *_: self._move(1))
        self._title = Gtk.Label(css_classes=["heading"], hexpand=True)
        nav = Gtk.Box(spacing=6, css_classes=["stars-nav"])
        nav.append(self._prev)
        nav.append(self._title)
        nav.append(self._next)

        # day / week / month / year, in the header bar
        self._picker = Gtk.DropDown.new_from_strings(period_names())
        self._picker.set_tooltip_text(t("Show a day, week, month or year", "Gün, hafta, ay ya da yıl göster"))
        self._picker.add_css_class("flat")
        self._picker.set_selected(PERIODS.index(self._period))
        self._picker.connect("notify::selected", self._on_picked)

        self._stars = _Stat("")
        self._streak = _Stat(t("days in a row", "gün üst üste"))
        self._focus = _Stat("")
        self._total = _Stat(t("stars in all", "toplam yıldız"))
        grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        grid.attach(self._stars, 0, 0, 1, 1)
        grid.attach(self._streak, 1, 0, 1, 1)
        grid.attach(self._focus, 0, 1, 1, 1)
        grid.attach(self._total, 1, 1, 1, 1)

        nav.set_margin_start(18)
        nav.set_margin_end(18)
        nav.set_margin_top(HEADER_ROOM)
        grid.set_margin_start(18)
        grid.set_margin_end(18)
        self.sky.set_margin_top(FADE)
        self.sky.set_margin_start(12)   # (the month and the year reach for the edges otherwise)
        self.sky.set_margin_end(12)
        # the sky runs edge to edge and down to the bottom, behind the stats too
        self._sky_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, vexpand=True,
                                css_classes=["stars-sky"])
        self._sky_box.append(self.sky)
        self._sky_box.append(grid)
        # room under the stats: scrolled all the way down, they sit in the middle of the dialog
        self._grid = grid
        self._tail = Gtk.Box()
        self._sky_box.append(self._tail)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.append(nav)
        box.append(self._sky_box)
        self._theme_class = None

        # The twilight is part of what scrolls, so it moves with the stars and stats. It starts at
        # the very top: the content runs under the (see-through) header bar, which stays put.
        self._backdrop = SkyBackdrop()
        content = Gtk.Overlay(child=self._backdrop)
        content.add_overlay(box)
        content.set_measure_overlay(box, True)
        self._scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        self._scroll.set_child(content)
        self._scroll.get_vadjustment().connect("changed", lambda *_: self._fit_tail())
        header = Adw.HeaderBar()
        header.pack_start(self._picker)
        view = Adw.ToolbarView(css_classes=["stars-dialog-view"], extend_content_to_top_edge=True)
        view.add_top_bar(header)
        view.set_content(self._scroll)
        self.set_child(view)

        handlers = [(history, history.connect("changed", lambda *_: self._refresh())),
                    (settings, settings.connect("changed", self._on_setting))]
        self.connect("closed", lambda *_: [obj.disconnect(h) for obj, h in handlers])
        self._refresh()

    def _fit_tail(self):
        visible = self._scroll.get_vadjustment().get_page_size() - HEADER_ROOM
        room = max(28, int((visible - self._grid.get_height()) / 2) - 16)   # (16: the box spacing)
        if room != self._tail.get_size_request()[1]:
            self._tail.set_size_request(-1, room)

    def _on_setting(self, _settings, key):
        if key == "theme":
            self._refresh()

    def _on_picked(self, picker, _pspec):
        period = PERIODS[picker.get_selected()]
        if period != self._period:
            self._show(period, dt.date.today())

    def _show(self, period, day):
        """Show the `period` that `day` is in (a day picked in the month or the year: that day)."""
        self._period, self._start = period, period_start(period, day)
        self._settings.set("stars_period", period)
        self._picker.set_selected(PERIODS.index(period))   # (_on_picked: already showing it)
        self._refresh()

    def _move(self, n):
        self._start = period_shift(self._period, self._start, n)
        self._refresh()

    def _refresh(self):
        sessions = self._history.sessions
        today = dt.date.today()
        days = by_day(sessions)
        period, start = self._period, self._start
        now = period_start(period, today)
        first = period_start(period, min(days)) if days else now
        self._prev.set_sensitive(start > first)
        self._next.set_sensitive(start < now)
        self._prev.set_tooltip_text({"day": t("Previous day", "Önceki gün"), "week": t("Previous week", "Önceki hafta"),
                                     "month": t("Previous month", "Önceki ay"),
                                     "year": t("Previous year", "Önceki yıl")}[period])
        self._next.set_tooltip_text({"day": t("Next day", "Sonraki gün"), "week": t("Next week", "Sonraki hafta"),
                                     "month": t("Next month", "Sonraki ay"),
                                     "year": t("Next year", "Sonraki yıl")}[period])
        self._title.set_label(period_title(period, start, today))

        theme = self._settings["theme"]
        if self._theme_class:
            self._sky_box.remove_css_class(self._theme_class)
        self._theme_class = f"theme-{theme}"
        self._sky_box.add_css_class(self._theme_class)
        self._backdrop.theme = theme
        self._backdrop.queue_draw()
        self.sky.show(period, start, days, by_day(self._history.breaks), theme)

        shown = [s for d in period_days(period, start) for s in days.get(d, [])]
        phrase = period_phrase(period, start, today)
        self._stars.value.set_label(_plural_stars(len(shown)))
        self._stars.caption.set_label(phrase)
        self._focus.value.set_label(format_minutes(sum(m for _e, m in shown)))
        self._focus.caption.set_label(t(f"focused {phrase}", f"{phrase} odak"))
        s = summary(sessions, today)
        self._streak.value.set_label(str(s["streak"]))
        self._streak.caption.set_label(t("day in a row" if s["streak"] == 1 else "days in a row", "gün üst üste"))
        self._total.value.set_label(str(s["total_stars"]))
        self._total.caption.set_label(t("star in all" if s["total_stars"] == 1 else "stars in all", "toplam yıldız"))
