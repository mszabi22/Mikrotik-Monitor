plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// A verzió egyetlen forrása a gyökérben lévő VERSION fájl;
// parancssorból felülbírálható: gradle assembleRelease -PappVersion=1.2.3
val appVersion: String = (findProperty("appVersion") as String?) ?: rootProject.file("VERSION").readText().trim()
val (verMajor, verMinor, verPatch) = appVersion.substringBefore('-').substringBefore('+').split('.').map { it.toInt() }

android {
    namespace = "hu.sleepy.monitor"
    compileSdk = 35

    defaultConfig {
        applicationId = "hu.sleepy.monitor"
        minSdk = 26
        targetSdk = 35
        versionCode = verMajor * 10000 + verMinor * 100 + verPatch   // 1.2.3 -> 10203
        versionName = appVersion
    }

    // Saját kulcs a CI-ban / lokálisan környezeti változókból; hiányában a projekt-kulcs (signing/README.md).
    signingConfigs {
        // A debug build a tárolóban lévő stabil projekt-kulccsal íródik alá, így a CI-ban minden build
        // ugyanazzal a kulccsal készül, és az új verzió felülre telepíthető a régire.
        getByName("debug") {
            val projectKey = rootProject.file("signing/monitor.jks")
            if (projectKey.exists()) {
                storeFile = projectKey
                storePassword = "monitor"
                keyAlias = "monitor"
                keyPassword = "monitor"
            }
        }
        create("release") {
            val ks = System.getenv("MONITOR_KEYSTORE")
            if (ks != null) {
                storeFile = file(ks)
                storePassword = System.getenv("MONITOR_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("MONITOR_KEY_ALIAS")
                keyPassword = System.getenv("MONITOR_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = if (System.getenv("MONITOR_KEYSTORE") != null)
                signingConfigs.getByName("release") else signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    lint {
        abortOnError = false
        checkReleaseBuilds = false
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")

    implementation(platform("androidx.compose:compose-bom:2024.10.01"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")

    implementation("androidx.security:security-crypto:1.1.0-alpha06")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
}
