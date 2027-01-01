package io.github.masgzy.nekoport.runtime

/** Updates the text user database only; callers may run mkdb after every account succeeds. */
internal object FtpUserUpdater {
    /** [run] receives command arguments and an optional stdin password, never a password argument. */
    fun update(
        username: String,
        uid: String,
        homeDirectory: String,
        passwdFile: String,
        password: String,
        run: (args: List<String>, password: String?) -> Int,
    ) {
        val settings = listOf(
            username, "-u", uid, "-g", uid, "-d", homeDirectory, "-f", passwdFile,
        )
        if (run(listOf("useradd") + settings, password) == 0) return

        // usermod changes the home/uid/gid but does not read or change the password.
        // Do not use -m: pure-pw can rebuild the database even when the action fails.
        val modifyRc = run(listOf("usermod") + settings, null)
        check(modifyRc == 0) { "pure-pw usermod failed (rc=$modifyRc)" }
        val passwordRc = run(listOf("passwd", username, "-f", passwdFile), password)
        check(passwordRc == 0) { "pure-pw passwd failed (rc=$passwordRc)" }
    }
}
