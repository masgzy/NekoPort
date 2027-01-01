package io.github.masgzy.nekoport.runtime

import android.content.Context
import io.github.masgzy.nekoport.core.Engine
import io.github.masgzy.nekoport.core.SiteConfig
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.mockito.Mockito
import java.io.File

class ConfigWriterTest {
    @get:Rule
    val temporary = TemporaryFolder()

    private lateinit var context: Context
    private lateinit var docroot: File

    @Before
    fun setUp() {
        context = Mockito.mock(Context::class.java)
        Mockito.`when`(context.filesDir).thenReturn(temporary.newFolder("files"))
        docroot = temporary.newFolder("site")
    }

    private fun site(engine: Engine = Engine.LIGHTTPD, php: Boolean = false) =
        SiteConfig(id = 1, name = "test", port = 8080, engine = engine, enablePhp = php)

    @Test
    fun lighttpdUsesLiteralFastCgiSuffixesAndLoadsModule() {
        val config = site(php = true).copy(phpExtensions = listOf("php", "php8"))
        val text = ConfigWriter.writeLighttpdConf(context, config, docroot).readText()
        val hosts = text.substringAfter("fastcgi.server = (")

        assertTrue(text.contains("\"mod_fastcgi\""))
        assertTrue(hosts.contains("\".php\" =>"))
        assertTrue(hosts.contains("\".php8\" =>"))
        assertFalse(hosts.contains("\\Q"))
        assertFalse(hosts.contains("\\E"))
        assertTrue(hosts.contains(ConfigWriter.siteSocket(context, config.id).canonicalPath))
    }

    @Test
    fun staticLighttpdDoesNotLoadFastCgi() {
        val text = ConfigWriter.writeLighttpdConf(context, site(), docroot).readText()
        assertFalse(text.contains("mod_fastcgi"))
        assertFalse(text.contains("fastcgi.server"))
    }

    @Test
    fun lighttpdSuffixesRemainSanitizedAndDistinct() {
        val config = site(php = true).copy(phpExtensions = listOf("php", "php", "", "php\"\n"))
        val text = ConfigWriter.writeLighttpdConf(context, config, docroot).readText()
        val hosts = text.substringAfter("fastcgi.server = (")
        assertEquals(1, Regex("\"\\.php\" =>").findAll(hosts).count())
        assertFalse(hosts.contains("\".\" =>"))
    }

    @Test
    fun everyEngineUsesGeneratedConfigWhenNoOverrideExists() {
        for (engine in Engine.entries) {
            val config = site(engine)
            val chosen = ConfigWriter.writeEffectiveEngineConf(context, config, docroot)
            assertEquals(ConfigWriter.engineConfAuto(context, config.id, engine), chosen)
            assertTrue(chosen.isFile)
        }
    }

    @Test
    fun everyEngineKeepsUsingUserOverrideAcrossRegeneration() {
        for (engine in Engine.entries) {
            val config = site(engine)
            val auto = ConfigWriter.writeEngineConf(context, config, docroot)
            val user = ConfigWriter.ensureUserCopy(auto)
            val override = "# persistent ${engine.id} configuration\n"
            user.writeText(override)

            repeat(2) {
                val chosen = ConfigWriter.writeEffectiveEngineConf(
                    context, config.copy(port = 9090), docroot,
                )
                assertEquals(user, chosen)
                assertEquals(override, chosen.readText())
                assertTrue(auto.readText().contains("9090"))
            }
        }
    }

    @Test
    fun resetRestoresGeneratedConfigForEveryEngine() {
        for (engine in Engine.entries) {
            val config = site(engine)
            val auto = ConfigWriter.writeEngineConf(context, config, docroot)
            val user = ConfigWriter.ensureUserCopy(auto)
            user.writeText("# override\n")

            assertTrue(ConfigWriter.resetToAuto(auto))
            assertFalse(user.exists())
            assertEquals(auto, ConfigWriter.writeEffectiveEngineConf(context, config, docroot))
        }
    }

    @Test
    fun localOnlyUsesLoopbackDefaultsForEveryEngine() {
        for (engine in Engine.entries) {
            val config = site(engine)
            val chosen = ConfigWriter.writeEffectiveEngineConf(context, config, docroot, localOnly = true)
            assertEquals(ConfigWriter.engineConfAuto(context, config.id, engine), chosen)
            assertTrue(chosen.readText().contains("127.0.0.1"))
        }
    }

    @Test
    fun localOnlyRejectsUnverifiedOverridesWithoutOverwritingThem() {
        for (engine in Engine.entries) {
            val config = site(engine)
            val auto = ConfigWriter.writeEngineConf(context, config, docroot)
            val user = ConfigWriter.ensureUserCopy(auto)
            val original = user.readText()

            val error = assertThrows(IllegalStateException::class.java) {
                ConfigWriter.writeEffectiveEngineConf(context, config, docroot, localOnly = true)
            }
            assertTrue(error.message.orEmpty().contains("local-only mode"))
            assertEquals(original, user.readText())
            assertTrue(ConfigWriter.resetToAuto(auto))
            assertEquals(auto, ConfigWriter.writeEffectiveEngineConf(context, config, docroot, localOnly = true))
        }
    }

    @Test
    fun unsafeUserConfigIsRejectedInsteadOfSilentlyUsingDefaults() {
        for (engine in Engine.entries) {
            val config = site(engine)
            val auto = ConfigWriter.writeEngineConf(context, config, docroot)
            val user = ConfigWriter.ensureUserCopy(auto)
            val unsafe = "# /unsupported/com.termux/private\n"
            user.writeText(unsafe)

            val error = assertThrows(IllegalStateException::class.java) {
                ConfigWriter.writeEffectiveEngineConf(context, config, docroot)
            }
            assertTrue(error.message.orEmpty().contains("Termux sandbox"))
            assertEquals(unsafe, user.readText())
        }
    }

    @Test
    fun unreadableOverrideIsRejected() {
        val config = site()
        ConfigWriter.writeEngineConf(context, config, docroot)
        val user = ConfigWriter.engineConf(context, config.id, config.engine)
        assertTrue(user.mkdir()) // A directory cannot be read as a config file, even as root.

        val error = assertThrows(IllegalStateException::class.java) {
            ConfigWriter.writeEffectiveEngineConf(context, config, docroot)
        }
        assertTrue(error.message.orEmpty().contains("cannot read config"))
    }
}
