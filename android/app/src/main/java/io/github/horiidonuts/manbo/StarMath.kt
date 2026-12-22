package io.github.horiidonuts.manbo

import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin
import kotlin.math.sqrt

/** A finished focus session (or short break): [end] is the wall-clock ms it ended at (its id on every device). */
data class Session(val end: Long, val minutes: Int)

/**
 * Stats and the star layout. Mirrors manbo/history.py so a day's constellation looks
 * the same on the phone and the PC: keep the two in step.
 */
object StarMath {
    // -- stats -----------------------------------------------------------------------

    fun localDay(end: Long, zone: ZoneId = ZoneId.systemDefault()): LocalDate =
        Instant.ofEpochMilli(end).atZone(zone).toLocalDate()

    fun weekStart(day: LocalDate): LocalDate = day.minusDays((day.dayOfWeek.value - 1).toLong())   // Monday

    fun byDay(sessions: List<Session>, zone: ZoneId = ZoneId.systemDefault()): Map<LocalDate, List<Session>> =
        sessions.sortedBy { it.end }.groupBy { localDay(it.end, zone) }

    /** Days in a row with at least one star, up to today (or yesterday: today isn't over). */
    fun streak(days: Map<LocalDate, List<Session>>, today: LocalDate): Int {
        var day = if (days.containsKey(today)) today else today.minusDays(1)
        var n = 0
        while (days.containsKey(day)) {
            n++
            day = day.minusDays(1)
        }
        return n
    }

    data class Summary(val todayStars: Int, val todayMinutes: Int, val streak: Int, val totalStars: Int)

    fun summary(days: Map<LocalDate, List<Session>>, total: Int, today: LocalDate): Summary {
        val todays = days[today].orEmpty()
        return Summary(todays.size, todays.sumOf { it.minutes }, streak(days, today), total)
    }

    fun weekMinutes(days: Map<LocalDate, List<Session>>, monday: LocalDate) =
        (0L until 7L).sumOf { i -> days[monday.plusDays(i)].orEmpty().sumOf { it.minutes } }

    fun formatMinutes(minutes: Int): String {
        val h = minutes / 60
        val m = minutes % 60
        return when {
            h > 0 && m > 0 -> t("$h h $m min", "$h sa $m dk")
            h > 0 -> t("$h h", "$h sa")
            else -> t("$m min", "$m dk")
        }
    }

    // -- star layout -------------------------------------------------------------------
    //
    // Each day is a column of the week's sky. Its stars are a little random walk: the first
    // lands anywhere, every next one a step away from the one before, so a day's sessions join
    // up into a constellation. A PRNG seeded with the date keeps them where they are as the
    // day gets more stars.

    private const val COLUMN_ASPECT = 2.4
    private const val STEP_MIN = 0.30
    private const val STEP_MAX = 0.52
    private const val MIN_GAP = 0.24
    private const val MARGIN_X = 0.22
    private const val MARGIN_Y = 0.07
    private const val TRIES = 24

    /** mulberry32, bit for bit like the desktop's: numbers in [0, 1). */
    class Mulberry32(seed: Int) {
        private var a = seed
        fun next(): Double {
            a += 0x6D2B79F5
            var t = (a xor (a ushr 15)) * (1 or a)
            t = (t + ((t xor (t ushr 7)) * (61 or t))) xor t
            return ((t xor (t ushr 14)).toLong() and 0xFFFFFFFFL).toDouble() / 4294967296.0
        }
    }

    fun daySeed(day: LocalDate) = day.year * 10000 + day.monthValue * 100 + day.dayOfMonth

    /** A random walk of [count] stars in a box 1 wide and [aspect] tall; (x, y) fractions of it. */
    private fun walk(
        seed: Int, count: Int, aspect: Double, stepMin: Double, stepMax: Double, minGap: Double,
        marginX: Double, marginY: Double,
    ): List<Pair<Double, Double>> {
        val rnd = Mulberry32(seed)
        val loY = marginY * aspect
        val hiY = (1 - marginY) * aspect
        val pts = ArrayList<Pair<Double, Double>>()
        fun inside(x: Double, y: Double) = x >= marginX && x <= 1 - marginX && y >= loY && y <= hiY
        fun gap(x: Double, y: Double) = pts.minOfOrNull { (px, py) -> hypot(x - px, y - py) } ?: 9.0

        for (i in 0 until count) {
            var best: Pair<Double, Double>? = null
            var bestGap = -1.0
            for (t in 0 until TRIES) {
                val x: Double
                val y: Double
                if (i == 0) {
                    x = marginX + rnd.next() * (1 - 2 * marginX)
                    y = loY + rnd.next() * (hiY - loY)
                } else {
                    val angle = rnd.next() * 2 * PI
                    val step = stepMin + rnd.next() * (stepMax - stepMin)
                    x = pts.last().first + cos(angle) * step
                    y = pts.last().second + sin(angle) * step
                    if (!inside(x, y)) continue
                }
                val g = gap(x, y)
                if (g > bestGap) {
                    best = x to y
                    bestGap = g
                }
                if (g >= minGap) break
            }
            pts += best ?: ((marginX + rnd.next() * (1 - 2 * marginX)) to (loY + rnd.next() * (hiY - loY)))
        }
        return pts.map { (x, y) -> x to y / aspect }
    }

    /** Positions of a day's [count] stars in its column of the week, as (x, y) fractions of it. */
    fun layoutDay(day: LocalDate, count: Int) =
        walk(daySeed(day), count, COLUMN_ASPECT, STEP_MIN, STEP_MAX, MIN_GAP, MARGIN_X, MARGIN_Y)

    // A day on its own (the day view, and each day of the month) is a wide box instead of a column.
    const val SKY_ASPECT = 0.5   // box height / width
    private const val SKY_STEP_MIN = 0.13
    private const val SKY_STEP_MAX = 0.22
    private const val SKY_MIN_GAP = 0.1
    private const val SKY_MARGIN_X = 0.08
    private const val SKY_MARGIN_Y = 0.13

    /** Positions of a day's [count] stars in a box [SKY_ASPECT] as tall as wide, as (x, y) fractions. */
    fun layoutSky(day: LocalDate, count: Int) =
        walk(daySeed(day), count, SKY_ASPECT, SKY_STEP_MIN, SKY_STEP_MAX, SKY_MIN_GAP, SKY_MARGIN_X, SKY_MARGIN_Y)

    /** How many short breaks ended between each two stars in a row: sessions.size - 1 counts (both in time order). */
    fun breaksBetween(sessions: List<Session>, breaks: List<Session>): List<Int> =
        sessions.zipWithNext { a, b -> breaks.count { it.end > a.end && it.end < b.end } }

    // -- periods: what the stars sheet shows at once ------------------------------------

    val PERIODS = listOf("day", "week", "month", "year")

    fun periodStart(period: String, day: LocalDate): LocalDate = when (period) {
        "week" -> weekStart(day)
        "month" -> day.withDayOfMonth(1)
        "year" -> day.withDayOfYear(1)
        else -> day
    }

    /** The start of the period [n] periods after the one starting at [start]. */
    fun periodShift(period: String, start: LocalDate, n: Long): LocalDate = when (period) {
        "week" -> start.plusWeeks(n)
        "month" -> start.plusMonths(n)
        "year" -> start.plusYears(n)
        else -> start.plusDays(n)
    }

    /** Every day of the period starting at [start]. */
    fun periodDays(period: String, start: LocalDate): List<LocalDate> {
        val end = periodShift(period, start, 1)
        return generateSequence(start) { it.plusDays(1) }.takeWhile { it < end }.toList()
    }

    /** Longer sessions make bigger stars (a 25-minute one is 1). */
    fun starScale(minutes: Int) = sqrt(minutes / 25.0).coerceIn(0.7, 1.6)
}
