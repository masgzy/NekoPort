package io.github.masgzy.nekoport.runtime

import java.util.TreeMap

/** Debian control paragraphs, including folded dependency fields. */
internal object DebianControl {
    fun paragraphs(text: String): Sequence<Map<String, String>> = sequence {
        val fields = TreeMap<String, String>(String.CASE_INSENSITIVE_ORDER)
        var previous: String? = null
        for (line in text.lineSequence()) {
            if (line.isEmpty()) {
                if (fields.isNotEmpty()) yield(TreeMap(fields))
                fields.clear()
                previous = null
            } else if (line.first() == ' ' || line.first() == '\t') {
                val key = checkNotNull(previous) { "package index continuation without a field" }
                fields[key] = fields.getValue(key) + " " + line.trim()
            } else {
                val colon = line.indexOf(':')
                check(colon > 0) { "malformed package index field" }
                val key = line.substring(0, colon)
                check(key.all { it.isLetterOrDigit() || it == '-' }) { "malformed package index field name" }
                check(key !in fields) { "duplicate package index field '$key'" }
                fields[key] = line.substring(colon + 1).trim()
                previous = key
            }
        }
        if (fields.isNotEmpty()) yield(TreeMap(fields))
    }
}
