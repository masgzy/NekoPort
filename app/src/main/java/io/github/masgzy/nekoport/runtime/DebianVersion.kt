package io.github.masgzy.nekoport.runtime

/** Debian Policy version ordering, without bounded integer conversions. */
internal object DebianVersion {
    fun compare(left: String, right: String): Int {
        val a = parse(left)
        val b = parse(right)
        compareDigits(a.epoch, b.epoch).takeIf { it != 0 }?.let { return it }
        comparePart(a.upstream, b.upstream).takeIf { it != 0 }?.let { return it }
        return comparePart(a.revision, b.revision)
    }

    private data class Parts(val epoch: String, val upstream: String, val revision: String)

    private fun parse(value: String): Parts {
        val colon = value.indexOf(':')
        val epoch = if (colon < 0) "0" else value.substring(0, colon)
        val rest = if (colon < 0) value else value.substring(colon + 1)
        val dash = rest.lastIndexOf('-')
        val upstream = if (dash < 0) rest else rest.substring(0, dash)
        val revision = if (dash < 0) "0" else rest.substring(dash + 1)
        require(epoch.isNotEmpty() && epoch.all { it in '0'..'9' } &&
            upstream.isNotEmpty() && upstream.first() in '0'..'9' &&
            upstream.all { it in 'a'..'z' || it in 'A'..'Z' || it in '0'..'9' || it in ".+~:-" } &&
            revision.isNotEmpty() && revision.all {
                it in 'a'..'z' || it in 'A'..'Z' || it in '0'..'9' || it in ".+~"
            }
        ) { "Invalid Debian version '$value'" }
        return Parts(epoch, upstream, revision)
    }

    private fun compareDigits(a: String, b: String): Int {
        val left = a.trimStart('0')
        val right = b.trimStart('0')
        return left.length.compareTo(right.length).takeIf { it != 0 } ?: left.compareTo(right)
    }

    private fun comparePart(a: String, b: String): Int {
        var i = 0
        var j = 0
        while (i < a.length || j < b.length) {
            while ((i < a.length && a[i] !in '0'..'9') ||
                (j < b.length && b[j] !in '0'..'9')
            ) {
                val order = order(a.getOrNull(i)).compareTo(order(b.getOrNull(j)))
                if (order != 0) return order
                if (i < a.length) i++
                if (j < b.length) j++
            }
            while (i < a.length && a[i] == '0') i++
            while (j < b.length && b[j] == '0') j++
            val startA = i
            val startB = j
            while (i < a.length && a[i] in '0'..'9') i++
            while (j < b.length && b[j] in '0'..'9') j++
            val lengthOrder = (i - startA).compareTo(j - startB)
            if (lengthOrder != 0) return lengthOrder
            for (offset in 0 until i - startA) {
                val order = a[startA + offset].compareTo(b[startB + offset])
                if (order != 0) return order
            }
        }
        return 0
    }

    private fun order(c: Char?): Int = when {
        c == '~' -> -1
        c == null || c in '0'..'9' -> 0
        c in 'a'..'z' || c in 'A'..'Z' -> c.code
        else -> c.code + 256
    }
}
