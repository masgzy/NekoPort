package io.github.masgzy.nekoport.runtime

import org.junit.Assert.*
import org.junit.Test

class FtpUserUpdaterTest {
    private val username = "neko"
    private val uid = "10234"
    private val home = "/storage/emulated/0/new root"
    private val passwdFile = "/private/pureftpd.passwd"
    private val password = "test-only-secret"

    private fun settings() = listOf(
        username, "-u", uid, "-g", uid, "-d", home, "-f", passwdFile,
    )

    @Test
    fun newAccountUsesRequestedHomeAndPasswordViaStdinOnly() {
        val calls = mutableListOf<List<String>>()
        FtpUserUpdater.update(username, uid, home, passwdFile, password) { args, stdin ->
            calls += args
            assertEquals(listOf("useradd") + settings(), args)
            assertEquals(password, stdin)
            assertFalse(args.any { it.contains(password) })
            0
        }
        assertEquals(1, calls.size)
    }

    @Test
    fun existingAccountUpdatesOldHomeThenPasswordBeforeCallerContinues() {
        val commands = mutableListOf<String>()
        var storedHome = "/old/root"
        var storedPassword = "old-password"
        FtpUserUpdater.update(username, uid, home, passwdFile, password) { args, stdin ->
            commands += args.first()
            assertFalse(args.any { it.contains(password) })
            assertFalse(args.contains("-m"))
            when (args.first()) {
                "useradd" -> 1
                "usermod" -> {
                    assertEquals(listOf("usermod") + settings(), args)
                    assertNull(stdin)
                    storedHome = args[args.indexOf("-d") + 1]
                    0
                }
                "passwd" -> {
                    assertEquals(listOf("passwd", username, "-f", passwdFile), args)
                    assertEquals(home, storedHome)
                    storedPassword = requireNotNull(stdin)
                    0
                }
                else -> error("Unexpected command")
            }
        }
        commands += "mkdb"
        assertEquals(listOf("useradd", "usermod", "passwd", "mkdb"), commands)
        assertEquals(home, storedHome)
        assertEquals(password, storedPassword)
    }

    @Test
    fun usermodFailureAbortsPasswordAndDatabaseUpdate() {
        val commands = mutableListOf<String>()
        val error = assertThrows(IllegalStateException::class.java) {
            FtpUserUpdater.update(username, uid, home, passwdFile, password) { args, _ ->
                commands += args.first()
                if (args.first() == "useradd") 1 else 7
            }
            commands += "mkdb"
        }
        assertEquals(listOf("useradd", "usermod"), commands)
        assertTrue(error.message.orEmpty().contains("usermod"))
        assertTrue(error.message.orEmpty().contains("rc=7"))
        assertFalse(error.message.orEmpty().contains(password))
    }

    @Test
    fun passwdFailurePropagatesAndAbortsDatabaseUpdate() {
        val commands = mutableListOf<String>()
        val error = assertThrows(IllegalStateException::class.java) {
            FtpUserUpdater.update(username, uid, home, passwdFile, password) { args, _ ->
                commands += args.first()
                when (args.first()) {
                    "useradd" -> 1
                    "usermod" -> 0
                    else -> 9
                }
            }
            commands += "mkdb"
        }
        assertEquals(listOf("useradd", "usermod", "passwd"), commands)
        assertTrue(error.message.orEmpty().contains("passwd"))
        assertTrue(error.message.orEmpty().contains("rc=9"))
        assertFalse(error.message.orEmpty().contains(password))
    }

    @Test
    fun runnerExceptionPropagatesWithoutFallback() {
        val failure = IllegalStateException("process unavailable")
        val commands = mutableListOf<String>()
        val error = assertThrows(IllegalStateException::class.java) {
            FtpUserUpdater.update(username, uid, home, passwdFile, password) { args, _ ->
                commands += args.first()
                throw failure
            }
        }
        assertSame(failure, error)
        assertEquals(listOf("useradd"), commands)
    }
}
