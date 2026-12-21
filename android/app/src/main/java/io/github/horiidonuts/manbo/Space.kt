package io.github.horiidonuts.manbo

import android.animation.ValueAnimator
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.withTransform
import kotlin.math.PI
import kotlin.math.roundToInt
import kotlin.math.sin

// Space behind a running focus session, like manbo/space.py: the screen pulls back a little and the
// pastel gives way to a night sky; three layers of stars drift past and now and then one twinkles.
// Same tuning as the desktop (sizes in dp there are px).
const val SPACE_IN_MS = 1800
const val SPACE_OUT_MS = 900
const val SPACE_ZOOM = 0.93f          // the content's size in space
private const val STAR_ZOOM = 1.15f   // the stars start this close and settle back while space fades in
val SpaceEasing = CubicBezierEasing(0.65f, 0f, 0.35f, 1f)   // ease-in-out cubic: the sky
val ZoomEasing = CubicBezierEasing(0.33f, 1f, 0.68f, 1f)     // ease-out cubic: the zoom, moving right away
private val SKY_STOPS = arrayOf(
    0f to Color(0xFF060730), 0.4f to Color(0xFF0A0C4E), 0.8f to Color(0xFF151A6E), 1f to Color(0xFF1D2482),
)
private val GLOW = Color(0xFF817ACC)
private const val DRIFT_X = -0.94f    // the way the stars slide: left, a little down
private const val DRIFT_Y = 0.34f

private class Layer(val density: Float, val r: ClosedFloatingPointRange<Float>, val alpha: ClosedFloatingPointRange<Float>, val speed: Float)
private val LAYERS = listOf(   // stars per 10 000 dp², radius dp, alpha, speed dp/s
    Layer(4.5f, 0.35f..0.7f, 0.25f..0.6f, 3f),    // far away: many, faint, slow
    Layer(1.3f, 0.6f..1.0f, 0.45f..0.85f, 6.5f),
    Layer(0.35f, 0.9f..1.5f, 0.7f..1.0f, 12f),    // near: few, bright, faster
)
private const val TWINKLE_MIN_S = 0.4f   // s between two twinkles
private const val TWINKLE_MAX_S = 1.6f
private const val MAX_TWINKLES = 4

private class SpaceStar(val x: Float, val y: Float, val r: Float, val alpha: Float)   // dp
private class SkyCache { var size = 0f to 0f; var layers: List<List<SpaceStar>>? = null }   // not state: drawn, not composed
private class Twinkle(val layer: Int, val star: SpaceStar, val start: Float, val duration: Float, val r: Float)

/** (star, ink): the stars take the theme's color like in the stars panel; text turns light. */
fun spaceStar(theme: String) = mix(palette(theme, Mode.FOCUS).bg, Color.White, 0.55f)
fun spaceInk(theme: String) = mix(palette(theme, Mode.FOCUS).bg, Color.White, 0.7f)

private fun ClosedFloatingPointRange<Float>.at(u: Float) = start + (endInclusive - start) * u

/** The night sky at `progress` (0 = not there, 1 = all space), the camera pulled back by `zoom` (0..1). */
@Composable
fun SpaceSky(progress: Float, zoom: Float, theme: String, modifier: Modifier = Modifier) {
    var t by remember { mutableFloatStateOf(0f) }   // s the stars have been drifting
    val twinkles = remember { mutableListOf<Twinkle>() }
    val rnd = remember { StarMath.Mulberry32(System.nanoTime().toInt()) }
    var nextTwinkle by remember { mutableFloatStateOf(0f) }
    val cache = remember { SkyCache() }

    val visible = progress > 0f
    LaunchedEffect(visible) {
        if (!visible) { twinkles.clear(); return@LaunchedEffect }
        var last = -1L
        while (true) withFrameNanos { now ->
            if (last >= 0 && ValueAnimator.areAnimatorsEnabled()) {
                t += (now - last) / 1e9f
                twinkles.removeAll { t > it.start + it.duration }
                val stars = cache.layers
                if (t >= nextTwinkle && stars != null) {
                    if (twinkles.size < MAX_TWINKLES) {
                        val layer = 1 + (rnd.next() * 2).toInt()   // the nearer two layers
                        val list = stars[layer]
                        if (list.isNotEmpty()) twinkles.add(Twinkle(layer, list[(rnd.next() * list.size).toInt()], t,
                            0.9f + rnd.next().toFloat() * 0.6f, 4.5f + rnd.next().toFloat() * 3f))
                    }
                    nextTwinkle = t + TWINKLE_MIN_S + rnd.next().toFloat() * (TWINKLE_MAX_S - TWINKLE_MIN_S)
                }
            }
            last = now
        }
    }

    val star = spaceStar(theme)
    val sparkle = mix(star, Color.White, 0.75f)
    Canvas(modifier) {
        if (progress <= 0f) return@Canvas
        val dp = density
        val w = size.width / dp
        val h = size.height / dp   // stars live in dp, like the desktop's px
        if (cache.layers == null || cache.size != w to h) {
            val r = StarMath.Mulberry32(1977)   // the same sky every time
            cache.size = w to h
            cache.layers = LAYERS.map { l ->
                List(maxOf(1, (w * h / 10000f * l.density).roundToInt())) {
                    SpaceStar(r.next().toFloat() * w, r.next().toFloat() * h,
                        l.r.at(r.next().toFloat()), l.alpha.at(r.next().toFloat()))
                }
            }
        }
        val a = progress.coerceIn(0f, 1f)
        drawRect(Brush.verticalGradient(*SKY_STOPS), alpha = a)
        drawRect(Brush.radialGradient(
            0f to GLOW.copy(alpha = 0.22f), 0.6f to GLOW.copy(alpha = 0.07f), 1f to GLOW.copy(alpha = 0f),
            center = Offset(size.width / 2, size.height * 0.55f), radius = size.width * 0.8f,
        ), alpha = a)

        val starZoom = STAR_ZOOM - (STAR_ZOOM - 1f) * zoom
        val time = t
        withTransform({ scale(starZoom, starZoom, Offset(size.width / 2, size.height / 2)) }) {
            val stars = cache.layers!!
            val offsets = LAYERS.map { l -> Offset(time * l.speed * DRIFT_X, time * l.speed * DRIFT_Y) }
            fun place(layer: Int, s: SpaceStar): Offset {
                val o = offsets[layer]
                return Offset(((s.x + o.x) % w + w) % w * dp, ((s.y + o.y) % h + h) % h * dp)
            }
            stars.forEachIndexed { i, list ->
                for (s in list) drawCircle(star, s.r * dp, place(i, s), alpha = s.alpha * a)
            }
            for (tw in twinkles) {
                val u = (time - tw.start) / tw.duration
                if (u !in 0f..1f) continue
                val k = sin(PI * u).toFloat()
                val r = tw.r * (0.35f + 0.65f * k) * dp
                val c = place(tw.layer, tw.star)
                drawCircle(Brush.radialGradient(
                    0f to mix(star, Color.White, 0.6f).copy(alpha = 0.55f), 0.35f to star.copy(alpha = 0.18f),
                    1f to star.copy(alpha = 0f), center = c, radius = r), r, c, alpha = k * a)
                drawPath(starPath(c.x, c.y, r * 0.95f), sparkle, alpha = k * a)
            }
        }
    }
}
