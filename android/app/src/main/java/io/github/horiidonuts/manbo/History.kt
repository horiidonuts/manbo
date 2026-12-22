package io.github.horiidonuts.manbo

import android.content.Context
import android.util.Log
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** What was just recorded or merged: focus sessions and short breaks. */
data class HistoryUpdate(val sessions: List<Session>, val breaks: List<Session>)

/**
 * Focus history: every finished focus session is a star, every finished short break a dot
 * between two of them. Same format as the desktop's history.json; synced with the PC by
 * merging on the end time.
 */
object HistoryStore {
    private lateinit var file: File
    private val byEnd = sortedMapOf<Long, Int>()
    private val breaksByEnd = sortedMapOf<Long, Int>()
    private val _sessions = MutableStateFlow<List<Session>>(emptyList())
    val sessions: StateFlow<List<Session>> = _sessions
    private val _breaks = MutableStateFlow<List<Session>>(emptyList())
    val breaks: StateFlow<List<Session>> = _breaks

    /** What this phone just recorded: sync sends it to the PC. */
    private val _added = MutableSharedFlow<HistoryUpdate>(extraBufferCapacity = 16)
    val added: SharedFlow<HistoryUpdate> = _added

    @Synchronized
    fun init(context: Context) {
        if (::file.isInitialized) return
        file = File(context.applicationContext.filesDir, "history.json")
        runCatching {
            val json = JSONObject(file.readText())
            for ((key, map) in listOf("sessions" to byEnd, "breaks" to breaksByEnd)) {
                val arr = json.optJSONArray(key) ?: continue
                for (i in 0 until arr.length()) {
                    val s = arr.getJSONArray(i)
                    map[s.getLong(0)] = s.getInt(1)
                }
            }
        }
        publish()
    }

    /** A focus session ended here. */
    @Synchronized
    fun record(end: Long, minutes: Int) {
        if (byEnd.containsKey(end)) return
        byEnd[end] = minutes
        save()
        publish()
        _added.tryEmit(HistoryUpdate(listOf(Session(end, minutes)), emptyList()))
    }

    /** A short break ended here. */
    @Synchronized
    fun recordBreak(end: Long, minutes: Int) {
        if (breaksByEnd.containsKey(end)) return
        breaksByEnd[end] = minutes
        save()
        publish()
        _added.tryEmit(HistoryUpdate(emptyList(), listOf(Session(end, minutes))))
    }

    /** Sessions and breaks from the PC; the ones we already have (same end) are skipped. */
    @Synchronized
    fun merge(sessions: JSONArray?, breaks: JSONArray?) {
        val changed = mergeInto(byEnd, sessions) or mergeInto(breaksByEnd, breaks)
        if (changed) {
            save()
            publish()
        }
    }

    private fun mergeInto(map: MutableMap<Long, Int>, arr: JSONArray?): Boolean {
        var changed = false
        for (i in 0 until (arr?.length() ?: 0)) {
            val s = arr!!.optJSONArray(i) ?: continue
            val end = s.optLong(0)
            val minutes = s.optInt(1)
            if (end > 0 && minutes in 1..24 * 60 && !map.containsKey(end)) {
                map[end] = minutes
                changed = true
            }
        }
        return changed
    }

    fun toJson(list: List<Session>) = JSONArray().apply {
        for (s in list) put(JSONArray().put(s.end).put(s.minutes))
    }

    private fun publish() {
        _sessions.value = byEnd.map { (end, m) -> Session(end, m) }
        _breaks.value = breaksByEnd.map { (end, m) -> Session(end, m) }
    }

    private fun save() {
        try {
            val tmp = File(file.path + ".tmp")
            fun list(map: Map<Long, Int>) = toJson(map.map { (end, m) -> Session(end, m) })
            tmp.writeText(JSONObject().put("version", 1).put("sessions", list(byEnd)).put("breaks", list(breaksByEnd)).toString())
            tmp.renameTo(file)
        } catch (e: Exception) {
            Log.w("Manbo", "can't save the history: $e")
        }
    }
}
