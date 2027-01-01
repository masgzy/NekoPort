package io.github.masgzy.nekoport.runtime

import io.github.masgzy.nekoport.core.Engine

/** Real upstream Termux components; a component's presence is not a web-engine capability. */
enum class RuntimePackage(val packageName: String, val binary: String, val label: String, val versionArg: String = "-v") {
    LIGHTTPD("lighttpd", "lighttpd", "Lighttpd"),
    NGINX("nginx", "nginx", "Nginx"),
    APACHE("apache2", "httpd", "Apache"),
    PHP_FPM("php-fpm", "php-fpm", "PHP-FPM"),
    MARIADB("mariadb", "mariadbd", "MariaDB (MySQL)", versionArg = "--version"),
    PURE_FTPD("pure-ftpd", "pure-ftpd", "Pure-FTPd"),
    ;

    internal val criticalFiles: List<String>
        get() = listOf("bin/$binary") + when (this) {
            MARIADB -> listOf("bin/mariadb-install-db")
            PURE_FTPD -> listOf("bin/pure-pw")
            else -> emptyList()
        }

    companion object {
        val ALL: List<RuntimePackage> = entries.toList()

        fun forEngine(engine: Engine): RuntimePackage = when (engine) {
            Engine.LIGHTTPD -> LIGHTTPD
            Engine.NGINX -> NGINX
            Engine.APACHE -> APACHE
        }
    }
}
