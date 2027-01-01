package io.github.masgzy.nekoport.runtime

import io.github.masgzy.nekoport.core.Engine

/** Health checks only cover packages the user actually installed. No process execution. */
internal object RuntimeHealth {
    private val dependencyFiles = mapOf(
        "dash" to listOf("bin/sh"),
        "libandroid-support" to listOf("lib/libandroid-support.so"),
        "libc++" to listOf("lib/libc++_shared.so"),
    )

    fun hasRuntime(installed: Set<String>): Boolean =
        RuntimePackage.ALL.any { it.packageName in installed }

    fun canServe(installed: Set<String>, engine: Engine, enablePhp: Boolean): Boolean =
        RuntimePackage.forEngine(engine).packageName in installed &&
            (!enablePhp || RuntimePackage.PHP_FPM.packageName in installed)

    fun repairTargets(manifests: Map<String, List<String>>, valid: (String) -> Boolean): Set<String> {
        val required = linkedMapOf<String, List<String>>()
        for (pkg in RuntimePackage.ALL) {
            if (pkg.packageName in manifests) required[pkg.packageName] = pkg.criticalFiles
        }
        for ((name, paths) in dependencyFiles) {
            if (name in manifests) required[name] = paths
        }
        val targets = linkedSetOf<String>()
        for ((fallbackOwner, paths) in required) {
            for (path in paths) {
                if (valid(path)) continue
                // Prefer recorded ownership; older manifests may have no file list.
                val owners = manifests.filterValues { path in it }.keys
                targets.addAll(owners.ifEmpty { setOf(fallbackOwner) })
            }
        }
        return targets
    }
}
