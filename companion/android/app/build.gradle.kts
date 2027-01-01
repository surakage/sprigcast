import java.util.Properties

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "com.slothbloom.sprigcast_companion"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "com.slothbloom.sprigcast_companion"
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    // The release key comes from android/key.properties (never committed) or, on GitHub, from the
    // COMPANION_KEYSTORE* secrets the workflow writes there. Without one a release build is signed with the debug
    // key, which is fine for trying it on a phone but can't update a copy signed with the real key.
    val keyFile = rootProject.file("key.properties")
    val key = Properties().apply { if (keyFile.exists()) keyFile.inputStream().use { load(it) } }
    signingConfigs {
        if (key.getProperty("storeFile") != null) {
            create("release") {
                storeFile = file(key.getProperty("storeFile"))
                storePassword = key.getProperty("storePassword")
                keyAlias = key.getProperty("keyAlias")
                keyPassword = key.getProperty("keyPassword")
            }
        }
    }

    // Go Live's Face tab: the PC engine's face finder and face drawing, built for the phone (src/main/cpp)
    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
        }
    }

    buildTypes {
        release {
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug")
            isMinifyEnabled = true
            isShrinkResources = true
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
    // ScreenSound.kt uses WebRTC's audio classes, which flutter_webrtc keeps to itself: the same version it ships
    // (flutter_webrtc 1.7.0's android/build.gradle), compile only, so nothing is packaged twice.
    compileOnly("io.github.webrtc-sdk:android:150.7871.09")
    // The PC's alerts with the app closed (Alerts.kt): Firebase Cloud Messaging only, no Analytics. Its settings are
    // in res/values/firebase.xml (tool/firebase_values.py makes them from Firebase's google-services.json), so no
    // Google Services Gradle plugin.
    implementation(platform("com.google.firebase:firebase-bom:33.7.0"))
    implementation("com.google.firebase:firebase-messaging")
}
