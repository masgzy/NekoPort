package io.github.masgzy.nekoport.runtime

import java.util.ArrayDeque

/** Deterministic BFS over a single-version index; deliberately not a SAT solver. */
internal object DependencyResolver {
    private val packageName = Regex("[a-z0-9][a-z0-9+.-]*")
    private val alternative = Regex(
        "^([a-z0-9][a-z0-9+.-]*)\\s*(?:\\(\\s*(<<|<=|=|>=|>>)\\s*([^\\s()]+)\\s*\\))?$",
    )

    fun <T> resolve(
        index: Map<String, T>,
        roots: List<String>,
        version: (T) -> String,
        depends: (T) -> List<String>,
    ): List<T> {
        val selected = linkedMapOf<String, T>()
        val queue = ArrayDeque<String>()
        for (root in roots) {
            check(packageName.matches(root)) { "Unsupported root package '$root'" }
            check(index.containsKey(root)) { "Missing root package '$root'" }
            queue.add(root)
        }
        while (queue.isNotEmpty()) {
            val name = queue.removeFirst()
            if (selected.containsKey(name)) continue
            val pkg = index.getValue(name)
            validateVersion(version(pkg), "package '$name'")
            selected[name] = pkg
            for (raw in depends(pkg)) {
                val context = "package '$name' dependency '$raw'"
                val group = parse(raw, context)
                val candidate = group.firstOrNull { item ->
                    index[item.name]?.let { matches(item, version(it), context) } == true
                }
                check(candidate != null) { "Unsatisfied $context: no indexed alternative satisfies its version constraint" }
                queue.add(candidate.name)
            }
        }
        check(allSatisfied(selected, version, depends)) { "Resolved closure has unsatisfied dependency groups" }
        return selected.values.toList()
    }

    /** Check one complete alternative group against the caller's effective versions. */
    fun isSatisfied(dependency: String, versions: Map<String, String>): Boolean {
        val context = "dependency '$dependency'"
        return parse(dependency, context).any { item ->
            versions[item.name]?.let { matches(item, it, context) } == true
        }
    }

    private data class Alternative(val name: String, val operator: String?, val version: String?)

    private fun parse(raw: String, context: String): List<Alternative> = raw.split('|').map { text ->
        val match = alternative.matchEntire(text.trim())
        check(match != null) { "Unsupported syntax in $context: '${text.trim()}'" }
        val target = match.groupValues[3].ifEmpty { null }
        if (target != null) validateVersion(target, context)
        Alternative(match.groupValues[1], match.groupValues[2].ifEmpty { null }, target)
    }

    private fun validateVersion(value: String, context: String) {
        try {
            DebianVersion.compare(value, value)
        } catch (error: IllegalArgumentException) {
            throw IllegalStateException("Invalid version '$value' in $context", error)
        }
    }

    private fun matches(item: Alternative, actual: String, context: String): Boolean {
        validateVersion(actual, context)
        val target = item.version ?: return true
        val comparison = DebianVersion.compare(actual, target)
        return when (item.operator) {
            "<<" -> comparison < 0
            "<=" -> comparison <= 0
            "=" -> comparison == 0
            ">=" -> comparison >= 0
            ">>" -> comparison > 0
            else -> error("Unsupported operator in $context")
        }
    }

    private fun <T> allSatisfied(
        closure: Map<String, T>,
        version: (T) -> String,
        depends: (T) -> List<String>,
    ): Boolean {
        // Parse every group, even if an earlier group is unsatisfied, to avoid
        // silently accepting unsupported syntax hidden behind short-circuiting.
        var satisfied = true
        for ((name, pkg) in closure) {
            for (raw in depends(pkg)) {
                val context = "package '$name' dependency '$raw'"
                val group = parse(raw, context)
                val groupSatisfied = group.any { item ->
                    val candidate = closure[item.name]
                    candidate != null && matches(
                        item,
                        version(candidate),
                        context,
                    )
                }
                if (!groupSatisfied) satisfied = false
            }
        }
        return satisfied
    }
}
