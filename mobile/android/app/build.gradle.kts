import java.io.FileInputStream
import java.net.URI
import java.util.Base64
import java.util.Properties

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

val keystoreProperties = Properties()
val keystorePropertiesFile = rootProject.file("key.properties")
val hasReleaseKeystore = keystorePropertiesFile.exists()
if (hasReleaseKeystore) {
    FileInputStream(keystorePropertiesFile).use { keystoreProperties.load(it) }
}

// ADY-063: the website host whose links open in the app (Android App Links). It defaults to
// the host of `--dart-define=ADIFY_WEB_BASE_URL=...`, which Flutter passes to Gradle in the
// `dart-defines` property (comma-separated, base64-encoded `NAME=value` entries).
// `-PADIFY_LINK_HOST=...` or the ADIFY_LINK_HOST environment variable may name it too; the build
// fails if that disagrees with ADIFY_WEB_BASE_URL. Without either, `adify.invalid` lets builds
// succeed: `.invalid` never resolves, so no link opens the app.
val dartDefines: Map<String, String> =
    (findProperty("dart-defines") as String?).orEmpty()
        .split(",")
        .filter { it.isNotBlank() }
        .map { String(Base64.getDecoder().decode(it), Charsets.UTF_8) }
        .associate { it.substringBefore("=") to it.substringAfter("=", "") }
val webHost =
    dartDefines["ADIFY_WEB_BASE_URL"]?.takeIf { it.isNotBlank() }
        ?.let { runCatching { URI(it).host }.getOrNull() }
val explicitLinkHost =
    (findProperty("ADIFY_LINK_HOST") as String?)?.takeIf { it.isNotBlank() }
        ?: System.getenv("ADIFY_LINK_HOST")?.takeIf { it.isNotBlank() }
if (explicitLinkHost != null && webHost != null &&
    !explicitLinkHost.equals(webHost, ignoreCase = true)
) {
    throw GradleException(
        "ADIFY_LINK_HOST ($explicitLinkHost) must be the host of ADIFY_WEB_BASE_URL " +
            "($webHost): App Links would open on one host and shared links point at the other.",
    )
}
val adifyLinkHost = explicitLinkHost ?: webHost ?: "adify.invalid"

android {
    namespace = "app.adify.android"
    // flutter_local_notifications 23 (ADY-060) compiles against API 37; Flutter 3.50 defaults to 36.
    compileSdk = maxOf(flutter.compileSdkVersion, 37)
    ndkVersion = flutter.ndkVersion

    compileOptions {
        // Required by flutter_local_notifications (ADY-060).
        isCoreLibraryDesugaringEnabled = true
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "app.adify.android"
        // UI-005 and NFR-PORT-002: Android 9 (API level 28) and above.
        minSdk = 28
        targetSdk = flutter.targetSdkVersion
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        versionCode = flutter.versionCode
        versionName = flutter.versionName
        manifestPlaceholders["adifyLinkHost"] = adifyLinkHost
    }

    signingConfigs {
        if (hasReleaseKeystore) {
            create("release") {
                keyAlias = keystoreProperties["keyAlias"] as String
                keyPassword = keystoreProperties["keyPassword"] as String
                storeFile = file(keystoreProperties["storeFile"] as String)
                storePassword = keystoreProperties["storePassword"] as String
            }
        }
    }

    buildTypes {
        release {
            // Signed with the Adify upload key when key.properties exists (CI or
            // a maintainer machine); otherwise with the debug key so that
            // `flutter run --release` still installs for demos.
            signingConfig = if (hasReleaseKeystore) {
                signingConfigs.getByName("release")
            } else {
                signingConfigs.getByName("debug")
            }
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}

dependencies {
    // FileProvider, through which the camera app writes its photo (ADY-061).
    implementation("androidx.core:core:1.16.0")
    // java.time on older Android for flutter_local_notifications (ADY-060).
    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")
}
