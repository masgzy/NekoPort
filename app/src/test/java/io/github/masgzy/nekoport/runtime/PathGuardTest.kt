package io.github.masgzy.nekoport.runtime

import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class PathGuardTest {
    @get:Rule
    val temporary = TemporaryFolder()

    @Test
    fun knownTermuxPathsAreRewrittenToAppPaths() {
        val text = "/data/data/com.termux/files/usr/tmp\n" +
            "/data/user/10/com.termux/files/home"
        val (rewritten, count) = PathGuard.sanitize(text, "/app/prefix", "/app/runtime")

        assertEquals(2, count)
        assertEquals("/app/prefix/tmp\n/app/runtime/home", rewritten)
        assertFalse(PathGuard.containsTermuxReference(rewritten))
    }

    @Test
    fun configWithoutTermuxPathsIsNotModified() {
        val conf = temporary.newFile("site.conf")
        val original = "# custom configuration\nlisten 8080;\n"
        conf.writeText(original)

        assertNull(PathGuard.sanitizeAndVerify(conf, "/app/prefix", "/app/runtime"))
        assertEquals(original, conf.readText())
    }

    @Test
    fun unknownTermuxPathsAreRejected() {
        val conf = temporary.newFile("site.conf")
        conf.writeText("# /unsupported/com.termux/config\n")

        val reason = PathGuard.sanitizeAndVerify(conf, "/app/prefix", "/app/runtime")
        assertTrue(reason.orEmpty().contains("Termux sandbox"))
    }

    @Test
    fun missingConfigIsRejectedBeforeLaunch() {
        val conf = temporary.root.resolve("missing.conf")
        val reason = PathGuard.sanitizeAndVerify(conf, "/app/prefix", "/app/runtime")
        assertTrue(reason.orEmpty().contains("cannot read config"))
    }
}
