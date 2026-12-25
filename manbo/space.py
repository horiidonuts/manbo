"""Space behind a running focus session.

When a focus session starts the window slowly pulls back (the content shrinks a
little) and the pastel background gives way to a night sky like the bottom of the
stars panel: three layers of stars drift past at their own speeds, and now and then
one of them twinkles with the logo's four-pointed star. The same in the Android app
(Space.kt).

The star layers are drawn once into textures and only moved each frame, so the GPU
does the drifting.
"""

import itertools
import math

import cairo

from gi.repository import Adw, Gdk, GLib, Graphene, Gsk, Gtk

from .history import _mulberry32
from .stars import star_path
from .themes import WHITE, hex_to_rgb, mix, palette, rgb_css

# ---- tuning (shared with Space.kt) -------------------------------------------
IN_MS = 1800           # pastel -> space, when a focus session starts
OUT_MS = 900           # back to pastel (pause, reset, session over)
ZOOM = 0.93            # the content's size in space: the camera pulls back a little
STAR_ZOOM = 1.15       # the stars start this close and settle back while space fades in
# Darkest at the top, a little indigo towards the bottom, like the end of the stars panel's sky.
SKY_STOPS = ((0.0, "#060730"), (0.4, "#0A0C4E"), (0.8, "#151A6E"), (1.0, "#1D2482"))
GLOW = "#817ACC"       # a faint lavender haze behind the clock and the button
DRIFT = (-0.94, 0.34)  # the way the stars slide (unit vector): left, a little down
# per layer: stars per 10 000 px², radius px (min, max), alpha (min, max), speed px/s
LAYERS = (
    (4.5, (0.35, 0.7), (0.25, 0.6), 3.0),    # far away: many, faint, slow
    (1.3, (0.6, 1.0), (0.45, 0.85), 6.5),
    (0.35, (0.9, 1.5), (0.7, 1.0), 12.0),    # near: few, bright, faster
)
TWINKLE_EVERY = (0.4, 1.6)   # s between two twinkles
TWINKLE_MS = (900, 1500)     # how long one lasts
TWINKLE_R = (4.5, 7.5)       # px, the sparkle's radius at its brightest
MAX_TWINKLES = 4


def space_colors(theme):
    """(star, ink): the stars take the theme's color like in the stars panel; text turns light."""
    bg = hex_to_rgb(palette(theme, "focus")["bg"])
    return mix(bg, WHITE, 0.55), mix(bg, WHITE, 0.7)


def space_css():
    from .themes import THEMES
    rules = []
    for key in THEMES:
        _star, ink = space_colors(key)
        rules.append(f"window.manbo.theme-{key}.space {{ color: {rgb_css(ink)}; }}")
        rules.append(f"window.manbo-mini.theme-{key}.space .mini-pill {{ color: {rgb_css(ink)}; }}")
    return "\n".join(rules)


def _point(x, y):
    return Graphene.Point().init(x, y)


def _rect(x, y, w, h):
    return Graphene.Rect().init(x, y, w, h)


def _stops(pairs):
    stops = []
    for offset, rgba in pairs:
        stop = Gsk.ColorStop()
        stop.offset = offset
        stop.color = rgba
        stops.append(stop)
    return stops


def _rgba(rgb, alpha=1.0):
    return Gdk.RGBA(red=rgb[0], green=rgb[1], blue=rgb[2], alpha=alpha)


def _texture(surface):
    surface.flush()
    return Gdk.MemoryTexture.new(
        surface.get_width(), surface.get_height(), Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
        GLib.Bytes.new(bytes(surface.get_data())), surface.get_stride(),
    )


class SpaceView(Gtk.Widget):
    """The night sky. `set_progress` fades it in (0 = not there, 1 = all space)."""

    __gtype_name__ = "ManboSpaceView"

    def __init__(self, density=1.0, sparkle=1.0):
        """density and sparkle scale the stars' count and the twinkles' size (the mini pill
        is tiny: more stars per px², smaller twinkles)."""
        super().__init__(can_target=False, hexpand=True, vexpand=True)
        self._density = density
        self._sparkle_size = sparkle
        self._p = 0.0
        self._z = 0.0            # the camera pulling back, 0..1 (eased already)
        self._star = WHITE
        self._layers = None      # [(texture, [(x, y), ...]), ...] for the current size
        self._layers_for = None  # (w, h, scale, star color) they were drawn for
        self._sparkle = None
        self._tick = 0
        self._t0 = None          # frame time (µs) when drifting began
        self._t = 0.0            # s since then
        self._twinkles = []      # (layer, x, y, start s, duration s, radius)
        self._next_twinkle = 0.0
        self._rnd = _mulberry32(int(GLib.get_real_time() & 0xFFFFFFFF))

    # -- public API ------------------------------------------------------------

    def set_theme(self, theme):
        star, _ink = space_colors(theme)
        if star != self._star:
            self._star = star
            self._layers = self._sparkle = None
            self.queue_draw()

    def set_zoom(self, z):
        self._z = z
        self.queue_draw()

    def set_progress(self, p):
        self._p = p
        if p > 0 and not self._tick:
            self._t0 = None
            self._tick = self.add_tick_callback(self._on_tick)
        elif p <= 0 and self._tick:
            self.remove_tick_callback(self._tick)
            self._tick = 0
            self._twinkles = []
        self.queue_draw()

    # -- animation ----------------------------------------------------------------

    def _moving(self):
        return Gtk.Settings.get_default().get_property("gtk-enable-animations")

    def _on_tick(self, _widget, clock):
        now = clock.get_frame_time()
        if self._t0 is None:
            self._t0 = now - int(self._t * 1e6)   # carry on from where the stars were
        if not self._moving():
            self._t0 = now - int(self._t * 1e6)   # hold still
            return GLib.SOURCE_CONTINUE
        self._t = (now - self._t0) / 1e6
        self._twinkles = [tw for tw in self._twinkles if self._t < tw[3] + tw[4]]
        if self._t >= self._next_twinkle and self._layers:
            if len(self._twinkles) < MAX_TWINKLES:
                layer = 1 + int(self._rnd() * 2)   # the nearer two layers
                stars = self._layers[layer][1]
                if stars:
                    x, y = stars[int(self._rnd() * len(stars))]
                    duration = (TWINKLE_MS[0] + self._rnd() * (TWINKLE_MS[1] - TWINKLE_MS[0])) / 1000
                    radius = (TWINKLE_R[0] + self._rnd() * (TWINKLE_R[1] - TWINKLE_R[0])) * self._sparkle_size
                    self._twinkles.append((layer, x, y, self._t, duration, radius))
            lo, hi = TWINKLE_EVERY
            self._next_twinkle = self._t + lo + self._rnd() * (hi - lo)
        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    # -- drawing ----------------------------------------------------------------

    def _ensure_layers(self, w, h, scale):
        key = (w, h, scale, self._star)
        if self._layers is not None and self._layers_for == key:
            return
        self._layers_for = key
        self._layers = []
        rnd = _mulberry32(1977)   # the same sky every time, whatever the window size
        for density, (r0, r1), (a0, a1), _speed in LAYERS:
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, math.ceil(w * scale), math.ceil(h * scale))
            cr = cairo.Context(surface)
            cr.scale(scale, scale)
            stars = []
            for _ in range(max(1, round(w * h / 10000 * density * self._density))):
                x, y = rnd() * w, rnd() * h
                r = r0 + rnd() * (r1 - r0)
                alpha = a0 + rnd() * (a1 - a0)
                stars.append((x, y))
                cr.set_source_rgba(*self._star, alpha)
                for dx in (-w, 0, w):        # copies across the edges, so the tiles meet seamlessly
                    for dy in (-h, 0, h):
                        if -2 < x + dx < w + 2 and -2 < y + dy < h + 2:
                            cr.arc(x + dx, y + dy, r, 0, 2 * math.pi)
                            cr.fill()
            self._layers.append((_texture(surface), stars))
        if self._sparkle is None:
            size = 64
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
            cr = cairo.Context(surface)
            c = size / 2
            glow = cairo.RadialGradient(c, c, 0, c, c, c)
            glow.add_color_stop_rgba(0, *mix(self._star, WHITE, 0.6), 0.55)
            glow.add_color_stop_rgba(0.35, *self._star, 0.18)
            glow.add_color_stop_rgba(1, *self._star, 0)
            cr.set_source(glow)
            cr.paint()
            star_path(cr, c, c, c * 0.95)
            cr.set_source_rgb(*mix(self._star, WHITE, 0.75))
            cr.fill()
            self._sparkle = _texture(surface)

    def do_snapshot(self, snapshot):
        p = self._p
        w, h = self.get_width(), self.get_height()
        if p <= 0 or w <= 0 or h <= 0:
            return
        self._ensure_layers(w, h, self.get_scale_factor())
        bounds = _rect(0, 0, w, h)
        snapshot.push_opacity(min(1.0, p))

        snapshot.append_linear_gradient(
            bounds, _point(0, 0), _point(0, h),
            _stops((at, _rgba(hex_to_rgb(c))) for at, c in SKY_STOPS),
        )
        glow = hex_to_rgb(GLOW)
        snapshot.append_radial_gradient(
            bounds, _point(w / 2, h * 0.55), w * 0.75, h * 0.45, 0, 1,
            _stops(((0, _rgba(glow, 0.22)), (0.6, _rgba(glow, 0.07)), (1, _rgba(glow, 0)))),
        )

        # the camera pulls back while space fades in: the stars come from closer
        zoom = STAR_ZOOM - (STAR_ZOOM - 1) * self._z
        snapshot.save()
        snapshot.translate(_point(w / 2, h / 2))
        snapshot.scale(zoom, zoom)
        snapshot.translate(_point(-w / 2, -h / 2))

        offsets = []
        for (texture, _stars), (*_, speed) in zip(self._layers, LAYERS):
            ox = (self._t * speed * DRIFT[0]) % w
            oy = (self._t * speed * DRIFT[1]) % h
            offsets.append((ox, oy))
            for x in (ox - w, ox):
                for y in (oy - h, oy):
                    snapshot.append_texture(texture, _rect(x, y, w, h))

        for layer, x, y, start, duration, radius in self._twinkles:
            u = (self._t - start) / duration
            if not 0 <= u <= 1:
                continue
            ox, oy = offsets[layer]
            sx, sy = (x + ox) % w, (y + oy) % h
            k = math.sin(math.pi * u)
            r = radius * (0.35 + 0.65 * k)
            snapshot.push_opacity(k)
            snapshot.append_texture(self._sparkle, _rect(sx - r, sy - r, 2 * r, 2 * r))
            snapshot.pop()

        snapshot.restore()
        snapshot.pop()


_fade_ids = itertools.count()


class SpaceFade:
    """Takes one window into space and back. Two animations, reported through on_sky and
    on_zoom (0..1): the sky fades in softly, the camera pulls back the moment the button is
    pressed and then settles. The text turns light with the sky, frame by frame: `colors()`
    gives (pastel text, space text) and `target` is the CSS selector under the window that
    carries the color. The `space` CSS class holds the light text once it is there.
    (A CSS color transition can't follow: GTK runs it on its own curve.)"""

    def __init__(self, window, on_sky, on_zoom, colors, target=""):
        self._window = window
        self._on_sky, self._on_zoom = on_sky, on_zoom
        self._colors = colors
        self._cls = f"space-fade-{next(_fade_ids)}"
        self._selector = f"window.{self._cls}.space-fading {target}".strip()
        window.add_css_class(self._cls)
        self._css = Gtk.CssProvider()
        # above the app's own rules, whatever their selectors
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), self._css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        self.on = False
        self._p = self._z = 0.0
        self._anims = ()

    def set(self, on, animate=True):
        if on == self.on:
            return
        self.on = on
        win = self._window
        animate = animate and win.get_mapped()
        for anim in self._anims:
            anim.pause()
        to = 1.0 if on else 0.0
        if not animate:
            self._anims = ()
            self._end_fading()
            self._sky(to)
            self._zoom(to)
            return
        win.add_css_class("space-fading")
        self._sky(self._p)   # the text holds where it is until the sky moves
        if on:
            win.add_css_class("space")
        else:
            win.remove_css_class("space")
        ms = IN_MS if on else OUT_MS
        sky = Adw.TimedAnimation.new(win, self._p, to, ms, Adw.CallbackAnimationTarget.new(self._sky))
        sky.set_easing(Adw.Easing.EASE_IN_OUT_CUBIC)
        sky.connect("done", lambda *_: self._anims and self._anims[0] is sky and self._end_fading())
        zoom = Adw.TimedAnimation.new(win, self._z, to, ms, Adw.CallbackAnimationTarget.new(self._zoom))
        zoom.set_easing(Adw.Easing.EASE_OUT_CUBIC)
        self._anims = (sky, zoom)
        # start inside the next frame, like the button: outside one the frame clock's time can
        # be a second old and the animation would skip ahead
        win.add_tick_callback(lambda *_: self._play(sky, zoom))

    def _play(self, *anims):
        if anims == self._anims:
            for anim in anims:
                anim.play()
        return GLib.SOURCE_REMOVE

    def _sky(self, value):
        self._p = value
        self._on_sky(value)
        if self._window.has_css_class("space-fading"):
            text, ink = self._colors()
            # the theme's background keeps its own fade (a mode change while in space)
            self._css.load_from_string(
                f"{self._selector} {{ color: {rgb_css(mix(text, ink, value))}; "
                f"transition: background-color 450ms ease-out; }}")

    def _zoom(self, value):
        self._z = value
        self._on_zoom(value)

    def _end_fading(self):
        if self.on:
            self._window.add_css_class("space")
        else:
            self._window.remove_css_class("space")
        if self._window.has_css_class("space-fading"):
            self._window.remove_css_class("space-fading")
            self._css.load_from_string("")


class ZoomBin(Gtk.Widget):
    """Holds one widget and shows it smaller around its center (clicks follow it)."""

    __gtype_name__ = "ManboZoomBin"

    def __init__(self, child):
        super().__init__(hexpand=True, vexpand=True)
        self._child = child
        self._zoom = 1.0
        child.set_parent(self)

    def set_zoom(self, zoom):
        if zoom != self._zoom:
            self._zoom = zoom
            self.queue_allocate()

    def do_get_request_mode(self):
        return self._child.get_request_mode()

    def do_measure(self, orientation, for_size):
        return self._child.measure(orientation, for_size)

    def do_size_allocate(self, w, h, baseline):
        z = self._zoom
        transform = None
        if z != 1.0:
            transform = (Gsk.Transform.new()
                         .translate(_point(w / 2, h / 2))
                         .scale(z, z)
                         .translate(_point(-w / 2, -h / 2)))
        self._child.allocate(w, h, baseline, transform)

    def do_dispose(self):
        if self._child is not None:
            self._child.unparent()
            self._child = None
        Gtk.Widget.do_dispose(self)
