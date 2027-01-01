plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

// CI-only signing; formal Release APKs are unsigned until the isolated signing job.
val ciKeystorePath: String? = System.getenv("CI_KEYSTORE_FILE")
val ciKeystorePass: String? = System.getenv("CI_KEYSTORE_PASSWORD")
val ciKeyAlias: String? = System.getenv("CI_KEY_ALIAS")
val ciKeyPass: String? = System.getenv("CI_KEY_PASSWORD")

// Single source of truth for the release identity; the release action checks the tag.
val baseVersionName = "0.1.0-alpha.12+sig"
val baseVersionCode = 15

android {
    namespace = "io.github.masgzy.nekoport"
    compileSdk = 37

    defaultConfig {
        applicationId = "io.github.masgzy.nekoport"
        minSdk = 26
        // targetSdk is intentionally kept at 28 (same approach as Termux):
        // it allows executing the bundled/downloaded php-cgi runtime from app data.
        targetSdk = 28
        versionCode = baseVersionCode
        versionName = baseVersionName
        resourceConfigurations += listOf("zh", "en")
    }

    // Per-ABI APKs plus a universal one. Release names use the standard
    // Android ABI names: NekoPort-<version>-arm64-v8a / armeabi-v7a / x86 /
    // x86_64 / universal.apk
    splits {
        abi {
            isEnable = true
            reset()
            include("armeabi-v7a", "arm64-v8a", "x86", "x86_64")
            isUniversalApk = true
        }
    }

    signingConfigs {
        if (!ciKeystorePath.isNullOrBlank()) {
            create("ci") {
                storeFile = rootProject.file(ciKeystorePath)
                storePassword = ciKeystorePass
                keyAlias = ciKeyAlias
                keyPassword = ciKeyPass
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            isShrinkResources = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = null // formal signing happens in the isolated release-signing job
        }
        create("ci") {
            initWith(getByName("release"))
            applicationIdSuffix = ".ci"
            versionNameSuffix = "-ci"
            matchingFallbacks += listOf("release")
            // Debug tasks configure all build types too; only the CI APK workflow supplies this signing config.
            signingConfig = signingConfigs.findByName("ci")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    packaging {
        resources {
            excludes += setOf("/META-INF/{AL2.0,LGPL2.1}", "/META-INF/DEPENDENCIES", "/META-INF/INDEX.LIST")
        }
    }

    lint {
        // targetSdk 28 is intentional (exec from app data, same as Termux); this
        // app is distributed via GitHub, not Google Play.
        disable += "ExpiredTargetSdkVersion"
    }

    buildFeatures {
        buildConfig = true
    }
}

// APK naming + versionCode scheme through the variant API (AGP 9 removed
// applicationVariants): the universal APK gets the HIGHEST code (base*10 + 9)
// so switching from any single-ABI split to the universal package is always
// an upgrade (the reverse direction would be a downgrade and fail to install
// without uninstalling); splits use base*10 + 1..4.
androidComponents {
    onVariants { variant ->
        variant.outputs.forEach { output ->
            // Split outputs carry exactly one ABI filter; the universal APK
            // has none. Matching on the identifier avoids the FilterType API.
            val abi = output.filters.firstOrNull()?.identifier
            val label = abi ?: "universal"
            val abiCode = when (abi) {
                "armeabi-v7a" -> 1
                "arm64-v8a" -> 2
                "x86" -> 3
                "x86_64" -> 4
                else -> 9 // universal: highest, so it upgrades any split
            }
            val outputImpl = output as com.android.build.api.variant.impl.VariantOutputImpl
            val ciSuffix = if (variant.buildType == "ci") "-ci" else ""
            outputImpl.outputFileName.set("NekoPort-$baseVersionName$ciSuffix-$label.apk")
            outputImpl.versionCode.set(baseVersionCode * 10 + abiCode)
        }
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.ui.graphics)
    implementation(libs.compose.foundation)
    implementation(libs.compose.runtime)

    // miuix (https://github.com/compose-miuix-ui/miuix)
    implementation(libs.miuix.ui)
    implementation(libs.miuix.preference)
    implementation(libs.miuix.icons)
    implementation(libs.miuix.blur)

    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.kotlinx.serialization.json)

    // PHP environment installer: .deb (ar) + tar.xz / tar.zst extraction
    implementation(libs.commons.compress)
    implementation(libs.xz)
    implementation(libs.zstd)

    testImplementation("junit:junit:4.13.2")
    // Mockito 5 uses inline mocking by default and supports the CI Java 21 runtime.
    testImplementation("org.mockito:mockito-core:5.15.2")
}
