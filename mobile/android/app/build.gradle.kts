import java.io.FileInputStream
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

// ADY-063: the website host whose links open in the app (Android App Links). Pass it as
// `-PADIFY_LINK_HOST=adify.example.com` or the ADIFY_LINK_HOST environment variable; it must
// be the host of ADIFY_WEB_BASE_URL. The default only lets builds without a domain succeed:
// `.invalid` never resolves, so no link opens the app.
val adifyLinkHost =
    (findProperty("ADIFY_LINK_HOST") as String?)?.takeIf { it.isNotBlank() }
        ?: System.getenv("ADIFY_LINK_HOST")?.takeIf { it.isNotBlank() }
        ?: "adify.invalid"

android {
    namespace = "app.adify.android"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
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
}
