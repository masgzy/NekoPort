package io.github.masgzy.nekoport.runtime

/** Plans extraction without pretending that skipped packages acquired the repository's version. */
internal object InstallPlanner {
    fun <T> packagesToExtract(
        closure: List<T>,
        installedVersions: Map<String, String>,
        name: (T) -> String,
        version: (T) -> String,
        depends: (T) -> List<String>,
        force: Boolean = false,
        repairPackages: Set<String> = emptySet(),
        installedDependencies: Map<String, List<String>?> = emptyMap(),
        requestedPackages: Set<String> = closure.mapTo(linkedSetOf(), name),
    ): List<T> {
        val selected = closure.filter {
            force || (name(it) in requestedPackages && name(it) !in installedVersions) || name(it) in repairPackages
        }.mapTo(linkedSetOf(), name)

        fun effectiveVersions() = installedVersions.toMutableMap().apply {
            for (pkg in closure) if (name(pkg) in selected) put(name(pkg), version(pkg))
        }

        // The caller includes all installed packages in the candidate graph so
        // reverse dependencies are checked too, not only the requested roots.
        while (true) {
            val effective = effectiveVersions()
            val replacesInstalledVersion = closure.any {
                name(it) in selected && name(it) in installedVersions &&
                    installedVersions[name(it)] != version(it)
            }
            if (replacesInstalledVersion) {
                // Legacy records lack Depends. When shared package versions
                // change, retaining an unknown older consumer cannot be proven
                // safe: synchronize that consumer rather than inventing its deps.
                val unknownConsumers = closure.filter {
                    name(it) in installedVersions && name(it) !in selected &&
                        installedVersions[name(it)] != version(it) &&
                        installedDependencies[name(it)] == null
                }
                if (unknownConsumers.isNotEmpty()) {
                    unknownConsumers.mapTo(selected, name)
                    continue
                }
            }
            val active = closure.filter { name(it) in selected || name(it) in installedVersions }
            val unsatisfied = active.flatMap { pkg ->
                val requirements = if (name(pkg) in selected || installedVersions[name(pkg)] == version(pkg)) {
                    depends(pkg)
                } else installedDependencies[name(pkg)].orEmpty()
                requirements.filterNot { DependencyResolver.isSatisfied(it, effective) }.map { pkg to it }
            }
            if (unsatisfied.isEmpty()) return closure.filter { name(it) in selected }
            var changed = false
            for ((consumer, dependency) in unsatisfied) {
                val candidate = closure.firstOrNull { pkg ->
                    name(pkg) !in selected && DependencyResolver.isSatisfied(
                        dependency, effective + (name(pkg) to version(pkg)),
                    )
                }
                if (candidate != null) {
                    changed = selected.add(name(candidate)) || changed
                } else if (name(consumer) !in selected && installedVersions[name(consumer)] != version(consumer)) {
                    // A changed library no longer satisfies an older consumer;
                    // upgrade the consumer and validate its real candidate deps.
                    changed = selected.add(name(consumer)) || changed
                }
            }
            check(changed) {
                "installed versions cannot satisfy dependencies: " +
                    unsatisfied.joinToString { (pkg, dependency) -> "${name(pkg)}: $dependency" }
            }
        }
    }
}
