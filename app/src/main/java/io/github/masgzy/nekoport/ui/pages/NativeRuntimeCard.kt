package io.github.masgzy.nekoport.ui.pages

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import io.github.masgzy.nekoport.NekoApp
import io.github.masgzy.nekoport.R
import io.github.masgzy.nekoport.runtime.NativeCatalog
import io.github.masgzy.nekoport.runtime.NativeRelease
import io.github.masgzy.nekoport.runtime.NativeRepository
import io.github.masgzy.nekoport.runtime.NativeRuntime
import io.github.masgzy.nekoport.ui.component.CopyableText
import io.github.masgzy.nekoport.ui.component.NekoTextButton
import java.io.File
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import top.yukonga.miuix.kmp.basic.Card
import top.yukonga.miuix.kmp.basic.Text
import top.yukonga.miuix.kmp.overlay.OverlayDialog
import top.yukonga.miuix.kmp.theme.MiuixTheme

/** Explicit opt-in only: opening Settings never fetches the native catalog. */
@Composable
internal fun NativeRuntimeCard() {
    val context = LocalContext.current
    val manager = NekoApp.get().serverManager
    val state by manager.state.collectAsState()
    val scope = rememberCoroutineScope()
    val colors = MiuixTheme.colorScheme
    val nativePresent = remember(context, state.runtime) { NativeRuntime.hasPresence(context) }
    val legacyPresent = !nativePresent && state.runtime.hasPackages
    var catalog by remember { mutableStateOf<NativeCatalog?>(null) }
    var releases by remember { mutableStateOf<List<NativeRelease>>(emptyList()) }
    var busy by remember { mutableStateOf(false) }
    var installing by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var selection by remember { mutableStateOf<NativeRelease?>(null) }

    Card {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text(text = stringResource(R.string.native_runtime_title), style = MiuixTheme.textStyles.main)
            Text(
                text = stringResource(R.string.native_runtime_scope),
                style = MiuixTheme.textStyles.subtitle,
                color = colors.onSurfaceVariantSummary,
            )
            Text(
                text = stringResource(
                    when {
                        nativePresent -> R.string.native_runtime_installed
                        legacyPresent -> R.string.native_runtime_legacy
                        else -> R.string.native_runtime_policy
                    },
                ),
                style = MiuixTheme.textStyles.subtitle,
                color = colors.onSurfaceVariantSummary,
            )
            if (!nativePresent) {
                NekoTextButton(
                    text = stringResource(R.string.native_runtime_check),
                    enabled = !busy,
                    onClick = {
                        busy = true
                        error = null
                        catalog = null
                        releases = emptyList()
                        scope.launch {
                            try {
                                val checked = NativeRepository.catalog(context)
                                releases = NativeRepository.selectable(context, checked)
                                catalog = checked
                            } catch (cancelled: CancellationException) {
                                throw cancelled
                            } catch (failure: Exception) {
                                error = failure.localizedMessage ?: failure.toString()
                            } finally {
                                busy = false
                            }
                        }
                    },
                )
                if (catalog != null && releases.isEmpty()) {
                    Text(
                        text = stringResource(R.string.native_runtime_empty),
                        style = MiuixTheme.textStyles.subtitle,
                        color = colors.onSurfaceVariantSummary,
                    )
                }
                releases.forEach { release ->
                    NekoTextButton(
                        text = stringResource(
                            R.string.native_runtime_release,
                            release.component,
                            release.branch,
                            release.upstreamVersion,
                            release.packageVersion,
                        ),
                        modifier = Modifier.fillMaxWidth(),
                        enabled = !busy && !legacyPresent,
                        onClick = { selection = release },
                    )
                }
            }
            if (busy) {
                Text(
                    text = stringResource(
                        if (installing) R.string.native_runtime_installing else R.string.native_runtime_checking,
                    ),
                    style = MiuixTheme.textStyles.subtitle,
                    color = colors.primary,
                )
            }
            error?.let {
                CopyableText(
                    text = stringResource(R.string.native_runtime_failed, it),
                    style = MiuixTheme.textStyles.subtitle,
                    color = colors.primary,
                )
            }
        }
    }

    selection?.let { release ->
        OverlayDialog(
            show = true,
            title = stringResource(R.string.native_runtime_confirm_title),
            summary = stringResource(
                R.string.native_runtime_confirm,
                release.component,
                release.branch,
                release.upstreamVersion,
                release.packageVersion,
            ),
            onDismissRequest = { selection = null },
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                NekoTextButton(
                    text = stringResource(R.string.dialog_cancel),
                    modifier = Modifier.weight(1f),
                    onClick = { selection = null },
                )
                NekoTextButton(
                    text = stringResource(R.string.native_runtime_confirm_install),
                    modifier = Modifier.weight(1f),
                    enabled = !busy && !nativePresent && !legacyPresent && catalog != null,
                    onClick = {
                        val checked = catalog ?: return@NekoTextButton
                        selection = null
                        busy = true
                        installing = true
                        error = null
                        scope.launch {
                            var archive: File? = null
                            try {
                                val downloaded = NativeRepository.download(context, checked, release)
                                archive = downloaded
                                manager.installNativeRuntime(downloaded, release)
                                manager.refreshRuntimeStatus()
                            } catch (cancelled: CancellationException) {
                                throw cancelled
                            } catch (failure: Exception) {
                                error = failure.localizedMessage ?: failure.toString()
                            } finally {
                                try {
                                    archive?.delete()
                                } finally {
                                    installing = false
                                    busy = false
                                }
                            }
                        }
                    },
                )
            }
        }
    }
}
