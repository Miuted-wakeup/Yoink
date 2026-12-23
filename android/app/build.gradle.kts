plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

android {
    namespace = "com.descargador"
    compileSdk = 37
    buildToolsVersion = "36.0.0"

    defaultConfig {
        applicationId = "com.descargador"
        minSdk = 29
        targetSdk = 36
        versionCode = 2
        versionName = "1.1"
        ndk { abiFilters += "arm64-v8a" }
    }

    buildTypes {
        release {
            // Sideloaded for personal use: signed with the local debug key, no code shrinking.
            signingConfig = signingConfigs.getByName("debug")
            isMinifyEnabled = false
        }
    }

    buildFeatures { compose = true }
    lint { checkReleaseBuilds = false }

    packaging {
        jniLibs {
            // ffmpeg and QuickJS are programs: Android only runs them once extracted.
            useLegacyPackaging = true
            // The package that brings QuickJS also has its own Python, which is not used.
            excludes += listOf("**/libpython.so", "**/libpython.zip.so")
        }
        resources.excludes += "META-INF/*"
    }
}

// The engine is the one of the desktop program, copied from the root of the repository.
val engineSources = layout.buildDirectory.dir("engine")
val syncEngine by tasks.registering(Sync::class) {
    from(rootDir.parentFile) { include("core.py", "media.py", "engines.py", "universal.py") }
    into(engineSources)
}
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("PythonSources") }
    .configureEach { dependsOn(syncEngine) }

chaquopy {
    defaultConfig {
        version = "3.11"
        buildPython(rootDir.parentFile.resolve(".venv/Scripts/python.exe").path)
        pip {
            install("yt-dlp==2026.12.12")
            install("yt-dlp-ejs==0.9.0")
            install("gallery-dl==1.32.23")
            install("mutagen")
        }
        // Read as files by yt-dlp, gallery-dl and the updater.
        extractPackages("yt_dlp_ejs")
    }
    sourceSets { getByName("main") { srcDir(engineSources) } }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.02.01"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.activity:activity-compose:1.8.2")
    implementation("androidx.core:core-ktx:1.19.0")
    implementation("io.github.junkfood02.youtubedl-android:library:0.18.1") { isTransitive = false }
    implementation("io.github.junkfood02.youtubedl-android:ffmpeg:0.18.1") { isTransitive = false }
}
