package io.github.horiidonuts.manbo

import androidx.compose.foundation.Canvas
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.foundation.layout.statusBars
import androidx.compose.ui.draw.drawBehind
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.TextButton
import androidx.compose.foundation.layout.Box
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.TextStyle as DateTextStyle
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.sin

private val DAY_NAMES get() = if (Lang.turkish) listOf("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")
    else listOf("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
private const val STAR_R_DP = 8.5f
private const val LABEL_BAND_DP = 40f

private const val FADE_DP = 150f   // between the week row and the stars: the horizon glow fades out here
// The whole sheet is one twilight sky, painted behind everything (like the desktop's stars dialog,
// see manbo/stars.py): a light yellow glow and a thin band of pink at the horizon with a few wisps
// of cloud, a long fade through mauve and lavender, periwinkle and royal blue behind the stars,
// indigo and navy behind the stats, and all but black violet at the very bottom.
private val HORIZON_STOPS = listOf(   // dp from the top
    0f to Color(0xFFFFF1CF), 22f to Color(0xFFFFE5DD), 44f to Color(0xFFFCD1D2), 66f to Color(0xFFF1C4CF),
    96f to Color(0xFFDFB3CA), 130f to Color(0xFFC7A1C8), 170f to Color(0xFFB495CA), 215f to Color(0xFFA18BCB),
    270f to Color(0xFF817ACC),
)
private val NIGHT_STOPS = listOf(   // fractions of the height
    0.45f to Color(0xFF686AC8), 0.53f to Color(0xFF4C54C2), 0.60f to Color(0xFF3741B1), 0.67f to Color(0xFF2A339C),
    0.75f to Color(0xFF1A1F7D), 0.83f to Color(0xFF0D0F5D), 0.91f to Color(0xFF070941), 1f to Color(0xFF0D0817),
)
private val CLOUD = Color(0xFFFFF5ED)

/** The whole twilight: gradient, wisps of cloud at the horizon, stardust where it's dark. */
private fun DrawScope.paintSky(star: Color) {
    val w = size.width
    val h = size.height
    val dp = density
    var last = -1f
    val stops = (HORIZON_STOPS.map { (y, c) -> y * dp / h to c } + NIGHT_STOPS).map { (at, c) ->
        last = minOf(1f, maxOf(at, last + 0.002f))
        last to c
    }
    drawRect(Brush.verticalGradient(*stops.toTypedArray(), startY = 0f, endY = h))

    val rnd = StarMath.Mulberry32(7)
    fun r() = rnd.next().toFloat()
    repeat(4 + (w / dp / 90).toInt()) {   // long, flat, soft-edged puffs, thinning out downwards
        val cx = r() * w
        val cy = (8 + Math.pow(rnd.next(), 1.6).toFloat() * 170) * dp
        val fade = maxOf(0f, 1 - cy / (210 * dp))
        repeat(3 + (r() * 3).toInt()) {
            val x = cx + (r() - 0.5f) * 160 * dp
            val y = cy + (r() - 0.5f) * 14 * dp
            val rx = (50 + r() * 90) * dp
            val ry = rx * (0.10f + r() * 0.08f)
            val alpha = (0.16f + r() * 0.22f) * fade
            scale(1f, ry / rx, pivot = Offset(x, y)) {
                drawCircle(Brush.radialGradient(listOf(CLOUD.copy(alpha = alpha), CLOUD.copy(alpha = 0f)),
                    center = Offset(x, y), radius = rx), rx, Offset(x, y))
            }
        }
    }
    repeat((w * h / (1500 * dp * dp)).toInt()) {   // stardust, more of it the darker the sky
        val x = r() * w
        val y = r() * h
        val size = (0.5f + r() * 0.8f) * dp
        val alpha = (0.15f + r() * 0.35f) * ((y / h - 0.3f) / 0.35f).coerceIn(0f, 1f)
        if (alpha > 0.01f) drawCircle(star.copy(alpha = alpha), size, Offset(x, y))
    }
}

private data class SkyColors(val star: Color)

/** The sky itself is the same twilight for every theme; its stars are the theme's. */
private fun skyColors(theme: String) = SkyColors(star = mix(palette(theme, Mode.FOCUS).bg, Color.White, 0.55f))

/** The logo's four-pointed star: one quarter (top tip -> right tip), turned four times. */
private val QUARTER = listOf(
    floatArrayOf(0f, -1f, 0.1799f, -0.5272f, 0.3536f, -0.3534f),
    floatArrayOf(0.5273f, -0.1797f, 1f, 0f, 1f, 0f),
)

internal fun starPath(cx: Float, cy: Float, r: Float) = Path().apply {
    moveTo(cx, cy - r)
    for (q in 0 until 4) {
        val c = cos(q * PI / 2).toFloat()
        val s = sin(q * PI / 2).toFloat()
        for (seg in QUARTER) {
            fun px(i: Int) = cx + (seg[i] * c - seg[i + 1] * s) * r
            fun py(i: Int) = cy + (seg[i] * s + seg[i + 1] * c) * r
            cubicTo(px(0), py(0), px(2), py(2), px(4), py(4))
        }
    }
    close()
}

private data class DrawnStar(val x: Float, val y: Float, val session: Session)
private data class DayCell(val left: Float, val top: Float, val right: Float, val bottom: Float, val day: LocalDate)

// how tall each period's sky is, dp
private val SKY_HEIGHTS_DP = mapOf("day" to 260f, "week" to 300f, "month" to 330f, "year" to 320f)
private const val MONTH_HEAD_DP = 20f   // the day names over the month's grid
private const val YEAR_LABELS_DP = 30f  // the month names left of the year's rows

private fun monthName(month: Int, full: Boolean = false) = java.time.Month.of(month)
    .getDisplayName(if (full) DateTextStyle.FULL_STANDALONE else DateTextStyle.SHORT_STANDALONE, Lang.locale)
private fun shortDate(x: LocalDate) = t("${monthName(x.monthValue)} ${x.dayOfMonth}", "${x.dayOfMonth} ${monthName(x.monthValue)}")
private fun plural(n: Int) = t(if (n == 1) "1 star" else "$n stars", "$n yıldız")
private val PERIOD_NAMES get() = listOf(t("Day", "Gün"), t("Week", "Hafta"), t("Month", "Ay"), t("Year", "Yıl"))

/** 0 = the period today is in, 1 = the one before it, null = any other. */
private fun relative(period: String, start: LocalDate, today: LocalDate): Int? {
    val now = StarMath.periodStart(period, today)
    return when (start) {
        now -> 0
        StarMath.periodShift(period, now, -1) -> 1
        else -> null
    }
}

private fun periodTitle(period: String, start: LocalDate, today: LocalDate): String {
    val rel = relative(period, start, today)
    return when (period) {
        "day" -> rel?.let { listOf(t("Today", "Bugün"), t("Yesterday", "Dün"))[it] }
            ?: "${DAY_NAMES[start.dayOfWeek.value - 1]} ${shortDate(start)}"
        "week" -> rel?.let { listOf(t("This week", "Bu hafta"), t("Last week", "Geçen hafta"))[it] }
            ?: "${shortDate(start)} – ${shortDate(start.plusDays(6))}"
        "month" -> rel?.let { listOf(t("This month", "Bu ay"), t("Last month", "Geçen ay"))[it] }
            ?: "${monthName(start.monthValue, full = true)} ${start.year}"
        else -> rel?.let { listOf(t("This year", "Bu yıl"), t("Last year", "Geçen yıl"))[it] } ?: "${start.year}"
    }
}

/** "today", "last week", "that month": for the stats. */
private fun periodPhrase(period: String, start: LocalDate, today: LocalDate): String {
    val i = relative(period, start, today) ?: 2
    return when (period) {
        "day" -> listOf(t("today", "bugün"), t("yesterday", "dün"), t("that day", "o gün"))
        "week" -> listOf(t("this week", "bu hafta"), t("last week", "geçen hafta"), t("that week", "o hafta"))
        "month" -> listOf(t("this month", "bu ay"), t("last month", "geçen ay"), t("that month", "o ay"))
        else -> listOf(t("this year", "bu yıl"), t("last year", "geçen yıl"), t("that year", "o yıl"))
    }[i]
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun StarsSheet(theme: String, onDismiss: () -> Unit) {
    val sessions by HistoryStore.sessions.collectAsStateWithLifecycle()
    val breakList by HistoryStore.breaks.collectAsStateWithLifecycle()
    val today = LocalDate.now()
    val days = remember(sessions) { StarMath.byDay(sessions) }
    val breaks = remember(breakList) { StarMath.byDay(breakList) }
    var period by remember { mutableStateOf(SettingsStore.value.starsPeriod) }
    var start by remember { mutableStateOf(StarMath.periodStart(period, today)) }
    var picked by remember { mutableStateOf<Session?>(null) }
    var menu by remember { mutableStateOf(false) }
    fun show(p: String, day: LocalDate) {
        period = p
        start = StarMath.periodStart(p, day)
        picked = null
        SettingsStore.update { it.copy(starsPeriod = p) }
    }
    val now = StarMath.periodStart(period, today)
    val first = days.keys.minOrNull()?.let { StarMath.periodStart(period, it) } ?: now
    val s = StarMath.summary(days, sessions.size, today)
    val shown = StarMath.periodDays(period, start).flatMap { days[it].orEmpty() }
    val phrase = periodPhrase(period, start, today)

    val colors = skyColors(theme)
    // room under the stats: scrolled all the way down, they sit in the middle of the open sheet
    // (which reaches from under the status bar and drag handle down to the bottom of the screen)
    val density = LocalDensity.current
    val windowHeight = LocalView.current.rootView.height
    val statusBar = WindowInsets.statusBars.getTop(density)
    var statsHeight by remember { mutableIntStateOf(0) }
    val tail = with(density) {
        val visible = windowHeight - statusBar - 48.dp.toPx()
        maxOf(40.dp.toPx(), (visible - statsHeight) / 2).toDp()
    }
    // the sky runs edge to edge and down to the very bottom, under the navigation bar too
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = HORIZON_STOPS[0].second,
        contentColor = Color(0xFF2A2140), contentWindowInsets = { WindowInsets(0) }) {
        // the twilight behind everything: title, period, stars and stats all sit on one sky
        Column(Modifier.verticalScroll(rememberScrollState()).drawBehind { paintSky(colors.star) }) {
            Column(Modifier.padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(t("Your stars", "Yıldızların"), style = TextStyle(fontFamily = MontserratBold, fontSize = 22.sp),
                        modifier = Modifier.padding(start = 4.dp).weight(1f))
                    // day / week / month / year
                    Box {
                        TextButton(onClick = { menu = true }) {
                            Text(PERIOD_NAMES[StarMath.PERIODS.indexOf(period)],
                                style = TextStyle(fontFamily = MontserratMedium, fontSize = 15.sp), color = Color(0xFF2A2140))
                            Icon(Icons.Filled.ArrowDropDown, contentDescription = null, tint = Color(0xFF2A2140))
                        }
                        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                            StarMath.PERIODS.forEachIndexed { i, p ->
                                DropdownMenuItem(text = { Text(PERIOD_NAMES[i]) }, onClick = {
                                    menu = false
                                    if (p != period) show(p, today)
                                })
                            }
                        }
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = { start = StarMath.periodShift(period, start, -1); picked = null }, enabled = start > first) {
                        Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft, contentDescription = t("Previous", "Önceki"))
                    }
                    Text(periodTitle(period, start, today), style = TextStyle(fontFamily = MontserratMedium, fontSize = 16.sp),
                        textAlign = TextAlign.Center, modifier = Modifier.weight(1f))
                    IconButton(onClick = { start = StarMath.periodShift(period, start, 1); picked = null }, enabled = start < now) {
                        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = t("Next", "Sonraki"))
                    }
                }
            }
            Column(Modifier.fillMaxWidth()) {
                Spacer(Modifier.height(FADE_DP.dp))
                Sky(period, start, days, breaks, colors, today, onPick = { picked = it }, onDay = { show("day", it) })
                Column(Modifier.padding(horizontal = 20.dp).onSizeChanged { statsHeight = it.height },
                    verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(
                        picked?.let {
                            val t = Instant.ofEpochMilli(it.end).atZone(ZoneId.systemDefault())
                            "%s %02d:%02d · %s".format(DAY_NAMES[t.dayOfWeek.value - 1], t.hour, t.minute,
                                StarMath.formatMinutes(it.minutes))
                        } ?: if (period == "month" || period == "year")
                            t("Tap a day to see it up close ✨", "Yakından görmek için bir güne dokun ✨")
                            else t("Tap a star to see when it lit up ✨", "Ne zaman yandığını görmek için bir yıldıza dokun ✨"),
                        style = TextStyle(fontSize = 13.sp), color = colors.star.copy(alpha = 0.7f),
                        textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth(),
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Stat(plural(shown.size), phrase, colors, Modifier.weight(1f))
                        Stat("${s.streak}", t(if (s.streak == 1) "day in a row" else "days in a row", "gün üst üste"),
                            colors, Modifier.weight(1f))
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Stat(StarMath.formatMinutes(shown.sumOf { it.minutes }), t("focused $phrase", "$phrase odak"),
                            colors, Modifier.weight(1f))
                        Stat("${s.totalStars}", t(if (s.totalStars == 1) "star in all" else "stars in all", "toplam yıldız"),
                            colors, Modifier.weight(1f))
                    }
                }
                Spacer(Modifier.height(tail))
            }
        }
    }
}

@Composable
private fun Stat(value: String, caption: String, colors: SkyColors, modifier: Modifier) {
    // a pane of frosted glass on the night sky
    Surface(modifier, shape = RoundedCornerShape(16.dp), color = colors.star.copy(alpha = 0.09f)) {
        Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
            Text(value, style = TextStyle(fontFamily = MontserratBold, fontSize = 20.sp), color = colors.star)
            Text(caption, style = TextStyle(fontSize = 12.sp), color = colors.star.copy(alpha = 0.65f))
        }
    }
}

/** What the sky's drawing needs besides the DrawScope. */
private class SkyPaint(
    val measurer: androidx.compose.ui.text.TextMeasurer, val star: Color, val today: LocalDate,
    val drawn: MutableList<DrawnStar>, val cells: MutableList<DayCell>,
)

/** The stars of one period: a day, a week (a column a day), a month (a calendar) or a year. */
@Composable
private fun Sky(
    period: String, start: LocalDate, days: Map<LocalDate, List<Session>>, breaks: Map<LocalDate, List<Session>>,
    colors: SkyColors, today: LocalDate, onPick: (Session?) -> Unit, onDay: (LocalDate) -> Unit,
) {
    val measurer = rememberTextMeasurer()
    val drawn = remember { ArrayList<DrawnStar>() }
    val cells = remember { ArrayList<DayCell>() }
    val wide = period == "month" || period == "year"
    Canvas(
        Modifier
            .fillMaxWidth()
            .padding(horizontal = if (wide) 8.dp else 0.dp)
            .height(SKY_HEIGHTS_DP.getValue(period).dp)
            .pointerInput(drawn, cells) {
                detectTapGestures { at ->
                    cells.firstOrNull { at.x >= it.left && at.x < it.right && at.y >= it.top && at.y < it.bottom }
                        ?.let { return@detectTapGestures onDay(it.day) }
                    val best = drawn.minByOrNull { hypot(it.x - at.x, it.y - at.y) }
                    onPick(best?.takeIf { hypot(it.x - at.x, it.y - at.y) < 28.dp.toPx() }?.session)
                }
            },
    ) {
        drawn.clear()
        cells.clear()
        // (the twilight itself, stardust included, is paintSky behind the whole sheet)
        val sp = SkyPaint(measurer, colors.star, today, drawn, cells)
        when (period) {
            "day" -> drawDay(sp, start, days, breaks)
            "week" -> drawWeek(sp, start, days, breaks)
            "month" -> drawMonth(sp, start, days, breaks)
            else -> drawYear(sp, start, days)
        }
    }
}

/** A day's stars joined in the order they were earned; a short break in between is a dot on the
 *  way, with the line stopping short of it on both sides: star — • — star (like the desktop). */
private fun DrawScope.constellation(
    sp: SkyPaint, pts: List<Offset>, sessions: List<Session>, breaks: List<Session>, starR: Float, dotR: Float,
    record: Boolean = true,
) {
    val star = sp.star
    val gap = dotR + maxOf(2.dp.toPx(), dotR * 1.4f)
    val width = (starR * 0.16f).coerceIn(0.8f * density, 1.4f * density)
    val counts = StarMath.breaksBetween(sessions, breaks)
    val dots = ArrayList<Offset>()
    for (i in 0 until pts.size - 1) {
        val a = pts[i]
        val b = pts[i + 1]
        val n = counts[i]
        val nodes = listOf(a) + (1..n).map { k -> a + (b - a) * (k / (n + 1f)) } + listOf(b)
        dots += nodes.subList(1, nodes.size - 1)
        for (j in 0 until nodes.size - 1) {
            val p = nodes[j]
            val q = nodes[j + 1]
            val length = (q - p).getDistance()
            val g0 = if (j > 0) gap else 0f                  // a dot at this end: stop short of it
            val g1 = if (j < nodes.size - 2) gap else 0f
            if (length <= g0 + g1 + density) continue
            drawLine(star.copy(alpha = 0.32f), p + (q - p) * (g0 / length), p + (q - p) * (1 - g1 / length), strokeWidth = width)
        }
    }
    for (d in dots) drawCircle(star.copy(alpha = 0.75f), dotR, d)
    for ((p, session) in pts.zip(sessions)) {
        val r = starR * StarMath.starScale(session.minutes).toFloat()
        drawCircle(Brush.radialGradient(listOf(star.copy(alpha = 0.34f), star.copy(alpha = 0f)),
            center = p, radius = r * 2.4f), r * 2.4f, p)
        drawPath(starPath(p.x, p.y, r), star)
        if (record) sp.drawn += DrawnStar(p.x, p.y, session)
    }
}

private fun DrawScope.empty(sp: SkyPaint, text: String, h: Float) = label(sp.measurer, text, size.width / 2, h / 2 - 16.dp.toPx(),
    TextStyle(color = sp.star.copy(alpha = 0.75f), fontSize = 13.sp, textAlign = TextAlign.Center),
    maxWidth = (size.width - 64.dp.toPx()).toInt())

private fun DrawScope.drawDay(sp: SkyPaint, day: LocalDate, days: Map<LocalDate, List<Session>>, breaks: Map<LocalDate, List<Session>>) {
    val sessions = days[day].orEmpty()
    if (sessions.isEmpty()) {
        return empty(sp, if (day == sp.today)
            t("The sky's a little empty… shall we light the first star? 🌙", "Gökyüzü biraz boş… ilk yıldızı yakalım mı? 🌙")
            else t("A quiet day in the sky 🌙", "Gökyüzü o gün sessizdi 🌙"), size.height)
    }
    val aspect = StarMath.SKY_ASPECT.toFloat()
    val bw = min(size.width - 32.dp.toPx(), (size.height - 24.dp.toPx()) / aspect)   // the day's box, as big as fits
    val bh = bw * aspect
    val x0 = (size.width - bw) / 2
    val y0 = (size.height - bh) / 2
    val pts = StarMath.layoutSky(day, sessions.size).map { (px, py) -> Offset(x0 + px.toFloat() * bw, y0 + py.toFloat() * bh) }
    constellation(sp, pts, sessions, breaks[day].orEmpty(), STAR_R_DP.dp.toPx() * 1.3f, 2.4.dp.toPx())
}

private fun DrawScope.drawWeek(sp: SkyPaint, monday: LocalDate, days: Map<LocalDate, List<Session>>, breaks: Map<LocalDate, List<Session>>) {
    val w = size.width
    val h = size.height
    val colW = w / 7
    val skyH = h - LABEL_BAND_DP.dp.toPx()
    val starR = min(STAR_R_DP.dp.toPx(), colW * 0.1f)   // a narrow sky gets smaller stars
    var any = false
    for (i in 0 until 7) {
        val day = monday.plusDays(i.toLong())
        val list = days[day].orEmpty()
        val x0 = i * colW
        if (day == sp.today) {   // brightest at its name, fading out at both ends
            drawRect(Brush.verticalGradient(0f to sp.star.copy(alpha = 0f), 0.8f to sp.star.copy(alpha = 0.10f),
                1f to sp.star.copy(alpha = 0f)),
                topLeft = Offset(x0 + 4.dp.toPx(), 0f), size = androidx.compose.ui.geometry.Size(colW - 8.dp.toPx(), h))
        }
        val alpha = when {
            day == sp.today -> 0.95f
            day > sp.today -> 0.35f
            else -> 0.6f
        }
        val style = TextStyle(color = sp.star.copy(alpha = alpha), fontSize = 11.sp,
            fontWeight = if (day == sp.today) FontWeight.Bold else FontWeight.Normal)
        label(sp.measurer, DAY_NAMES[i], x0 + colW / 2, skyH + 8.dp.toPx(), style)
        label(sp.measurer, "${day.dayOfMonth}", x0 + colW / 2, skyH + 22.dp.toPx(), style)

        if (list.isEmpty()) continue
        any = true
        val pts = StarMath.layoutDay(day, list.size).map { (px, py) ->
            Offset(x0 + px.toFloat() * colW, 6.dp.toPx() + py.toFloat() * (skyH - 12.dp.toPx()))
        }
        constellation(sp, pts, list, breaks[day].orEmpty(), starR, 1.8.dp.toPx())
    }
    if (!any) empty(sp, if (monday == StarMath.weekStart(sp.today))
        t("The sky's a little empty… shall we light the first star? 🌙", "Gökyüzü biraz boş… ilk yıldızı yakalım mı? 🌙")
        else t("A quiet week in the sky 🌙", "Gökyüzü bu hafta sessizdi 🌙"), skyH)
}

private fun DrawScope.drawMonth(sp: SkyPaint, first: LocalDate, days: Map<LocalDate, List<Session>>, breaks: Map<LocalDate, List<Session>>) {
    val gridStart = StarMath.weekStart(first)
    val last = StarMath.periodShift("month", first, 1).minusDays(1)
    val rows = ((StarMath.weekStart(last).toEpochDay() - gridStart.toEpochDay()) / 7 + 1).toInt()
    val head = MONTH_HEAD_DP.dp.toPx()
    val colW = size.width / 7
    val rowH = (size.height - head) / rows
    for (i in 0 until 7) {
        label(sp.measurer, DAY_NAMES[i], (i + 0.5f) * colW, 2.dp.toPx(), TextStyle(color = sp.star.copy(alpha = 0.55f), fontSize = 10.sp))
    }
    val aspect = StarMath.SKY_ASPECT.toFloat()
    var day = first
    while (day <= last) {
        val i = (day.toEpochDay() - gridStart.toEpochDay()).toInt()
        val x0 = (i % 7) * colW
        val y0 = head + (i / 7) * rowH
        sp.cells += DayCell(x0, y0, x0 + colW, y0 + rowH, day)
        // each day a pane of night, today a little brighter
        drawRoundRect(sp.star.copy(alpha = if (day == sp.today) 0.13f else 0.05f), Offset(x0 + 2.dp.toPx(), y0 + 2.dp.toPx()),
            androidx.compose.ui.geometry.Size(colW - 4.dp.toPx(), rowH - 4.dp.toPx()),
            androidx.compose.ui.geometry.CornerRadius(6.dp.toPx()))
        val alpha = when {
            day == sp.today -> 0.95f
            day > sp.today -> 0.3f
            else -> 0.55f
        }
        val number = sp.measurer.measure("${day.dayOfMonth}", TextStyle(color = sp.star.copy(alpha = alpha), fontSize = 9.sp,
            fontWeight = if (day == sp.today) FontWeight.Bold else FontWeight.Normal))
        drawText(number, topLeft = Offset(x0 + 6.dp.toPx(), y0 + 3.dp.toPx()))

        val list = days[day].orEmpty()
        if (list.isNotEmpty()) {
            // its constellation, the same shape as in the day view, in what's left of the cell
            val top = 13.dp.toPx()
            val bw = min(colW - 8.dp.toPx(), (rowH - top - 2.dp.toPx()) / aspect)
            val bh = bw * aspect
            val bx = x0 + (colW - bw) / 2
            val by = y0 + top + (rowH - top - 2.dp.toPx() - bh) / 2
            val pts = StarMath.layoutSky(day, list.size).map { (px, py) -> Offset(bx + px.toFloat() * bw, by + py.toFloat() * bh) }
            constellation(sp, pts, list, breaks[day].orEmpty(), maxOf(2.dp.toPx(), bw * 0.045f), 0.9.dp.toPx(), record = false)
        }
        day = day.plusDays(1)
    }
}

private fun DrawScope.drawYear(sp: SkyPaint, first: LocalDate, days: Map<LocalDate, List<Session>>) {
    val labels = YEAR_LABELS_DP.dp.toPx()
    val cellW = (size.width - labels - 4.dp.toPx()) / 31
    val rowH = size.height / 12
    for (m in 1..12) {
        val cy = (m - 0.5f) * rowH
        val current = sp.today.year == first.year && sp.today.monthValue == m
        val name = sp.measurer.measure(monthName(m), TextStyle(color = sp.star.copy(alpha = if (current) 0.9f else 0.55f),
            fontSize = 10.sp, fontWeight = if (current) FontWeight.Bold else FontWeight.Normal))
        drawText(name, topLeft = Offset(labels - 5.dp.toPx() - name.size.width, cy - name.size.height / 2f))
        for (d in 1..first.withMonth(m).lengthOfMonth()) {
            val day = LocalDate.of(first.year, m, d)
            val c = Offset(labels + (d - 0.5f) * cellW, cy)
            sp.cells += DayCell(c.x - cellW / 2, cy - rowH / 2, c.x + cellW / 2, cy + rowH / 2, day)
            val n = days[day]?.size ?: 0
            if (day == sp.today) drawCircle(sp.star.copy(alpha = 0.18f), min(cellW, rowH) * 0.48f, c)
            if (n == 0) {   // a speck of dust keeps the shape of the year
                drawCircle(sp.star.copy(alpha = if (day > sp.today) 0.08f else 0.18f), 0.8.dp.toPx(), c)
                continue
            }
            val r = min(cellW, rowH) * minOf(0.42f, 0.22f + 0.04f * n)   // more stars that day, a bigger star
            drawCircle(Brush.radialGradient(listOf(sp.star.copy(alpha = 0.3f), sp.star.copy(alpha = 0f)),
                center = c, radius = r * 1.8f), r * 1.8f, c)
            drawPath(starPath(c.x, c.y, r), sp.star)
        }
    }
}

private fun DrawScope.label(
    measurer: androidx.compose.ui.text.TextMeasurer, text: String, cx: Float, top: Float, style: TextStyle,
    maxWidth: Int = Int.MAX_VALUE,   // wraps onto more lines past this
) {
    val layout = measurer.measure(text, style,
        constraints = androidx.compose.ui.unit.Constraints(maxWidth = maxWidth.coerceAtLeast(1)))
    drawText(layout, topLeft = Offset(cx - layout.size.width / 2f, top))
}
