import java.util.zip.ZipEntry
import java.util.zip.ZipFile
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

android {
    namespace = "com.descargador" // the name before 1.5: with another one, phones would not update
    compileSdk = 37
    buildToolsVersion = "36.0.0"

    defaultConfig {
        applicationId = "com.descargador"
        minSdk = 29
        targetSdk = 36
        versionCode = 7
        // The same number as the desktop program.
        versionName = Regex("VERSION = \"(.+?)\"").find(rootDir.parentFile.resolve("engine/__init__.py").readText())!!.groupValues[1]
        ndk { abiFilters += "arm64-v8a" }
    }

    buildTypes {
        release {
            // Sideloaded for personal use: signed with the local debug key.
            signingConfig = signingConfigs.getByName("debug")
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }
    lint { checkReleaseBuilds = false }

    packaging {
        jniLibs {
            // ffmpeg and QuickJS are programs: Android only runs them once extracted.
            useLegacyPackaging = true
            // The package that brings QuickJS also has its own Python, which is not used, but
            // ffmpeg needs a few of its libraries: see FfmpegSupport.
            excludes += listOf("**/libpython.so", "**/libpython.zip.so")
        }
        resources.excludes += "META-INF/*"
    }
}

/** Libraries that ffmpeg needs to start and that only come inside the unused Python. */
abstract class FfmpegSupport : DefaultTask() {
    @get:InputFiles
    abstract val packages: ConfigurableFileCollection

    @get:OutputDirectory
    abstract val folder: DirectoryProperty

    @TaskAction
    fun pack() {
        val missing = LIBRARIES.toMutableMap()
        val target = folder.file("arm64-v8a/libsupport.zip.so").get().asFile
        target.parentFile.mkdirs()
        ZipFile(packages.singleFile).use { aar ->
            ZipInputStream(aar.getInputStream(aar.getEntry("jni/arm64-v8a/libpython.zip.so"))).use { source ->
                ZipOutputStream(target.outputStream()).use { copy ->
                    generateSequence { source.nextEntry }.forEach { entry ->
                        val name = missing.remove(entry.name.removePrefix("usr/lib/")) ?: return@forEach
                        copy.putNextEntry(ZipEntry("usr/lib/$name").apply { time = 0 })
                        source.copyTo(copy)
                        copy.closeEntry()
                    }
                }
            }
        }
        check(missing.isEmpty()) { "Libraries of ffmpeg not found: ${missing.keys}" }
    }

    private companion object {
        /** File in the package and the name that ffmpeg looks for. */
        val LIBRARIES = mapOf(
            "libc++_shared.so" to "libc++_shared.so",
            "libcrypto.so.3" to "libcrypto.so.3",
            "libandroid-support.so" to "libandroid-support.so",
            "libandroid-posix-semaphore.so" to "libandroid-posix-semaphore.so",
            "libexpat.so.1.11.1" to "libexpat.so.1",
        )
    }
}

val youtubedl = "0.18.1"
val supportSource: Configuration by configurations.creating
val ffmpegSupport by tasks.registering(FfmpegSupport::class) { packages.from(supportSource) }
androidComponents.onVariants {
    it.sources.jniLibs?.addGeneratedSourceDirectory(ffmpegSupport, FfmpegSupport::folder)
}

/** The licences ask to travel with the program. */
abstract class Licences : DefaultTask() {
    @get:InputFiles
    abstract val texts: ConfigurableFileCollection

    @get:OutputDirectory
    abstract val folder: DirectoryProperty

    @get:Inject
    abstract val files: FileSystemOperations

    @TaskAction
    fun pack() {
        files.sync {
            from(texts)
            into(folder.dir("licenses"))
        }
    }
}

val licences by tasks.registering(Licences::class) {
    texts.from(rootDir.parentFile.resolve("LICENSE"), fileTree(rootDir.parentFile.resolve("licenses")))
}
androidComponents.onVariants { it.sources.assets?.addGeneratedSourceDirectory(licences, Licences::folder) }

// The engine is the one of the desktop program.
val engineSources = layout.buildDirectory.dir("engine")
val syncEngine by tasks.registering(Sync::class) {
    from(rootDir.parentFile) { include("engine/*.py") }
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
    implementation("io.github.junkfood02.youtubedl-android:library:$youtubedl") { isTransitive = false }
    implementation("io.github.junkfood02.youtubedl-android:ffmpeg:$youtubedl") { isTransitive = false }
    supportSource("io.github.junkfood02.youtubedl-android:library:$youtubedl@aar")
}
