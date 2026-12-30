// AGP 9 compiles Kotlin itself, so there is no separate Kotlin plugin.
plugins {
    alias(libs.plugins.android.application)
}

// Phones. For an emulator: -Pkhatt.processors=x86_64
val processors = providers.gradleProperty("khatt.processors").getOrElse("arm64-v8a")

// Other places than in the project are only for trying out parts that are not merged yet.
val webFolder = providers.gradleProperty("khatt.web").orElse("../web")
val engine: Directory = rootProject.layout.projectDirectory.dir(providers.gradleProperty("khatt.engine").getOrElse("engine"))

android {
    namespace = "xyz.murmurink.app"
    compileSdk = 37
    ndkVersion = "30.0.16248370"

    defaultConfig {
        applicationId = "xyz.murmurink.app"
        minSdk = 29 // Android 10
        targetSdk = 37
        versionCode = 4
        versionName = "0.1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk { abiFilters += processors.split(",") }
    }

    // The tests get an app of their own beside the user's, because they delete its data.
    buildTypes {
        create("check") {
            initWith(getByName("debug"))
            applicationIdSuffix = ".check"
        }
    }
    testBuildType = "check"

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_21
        targetCompatibility = JavaVersion.VERSION_21
    }

    androidResources.noCompress += listOf("tzf", "onnx", "bin", "json", "txt") // the native engine reads the models in place

    sourceSets["main"].kotlin.directories += engine.dir("kotlin").asFile.path
    sourceSets["main"].jniLibs.directories += engine.dir("build/jniLibs").asFile.path
    sourceSets["androidTest"].kotlin.directories += "../../tests/android/app/java"
}

abstract class CopyAssets : Sync() {
    @get:OutputDirectory
    abstract val assets: DirectoryProperty
}

// The page: the same files as the website, without its login and test pages.
val copyPage = tasks.register<CopyAssets>("copyPage") {
    from(rootProject.layout.projectDirectory.dir(webFolder)) {
        into("web")
        exclude("login*", "browser-test.html", "engine/samples", "engine/test-*", "engine/gpu-test.js")
        exclude("engine/learning/test*", "engine/learning/samples")
    }
    into(assets)
}

val copyModels = tasks.register<CopyAssets>("copyModels") {
    val models = engine.dir("build/models").asFile
    from(models) { into("models") }
    into(assets)
    doFirst { check(models.isDirectory) { "No models in $models. Build them first: uv run python android/engine/build.py" } }
}

androidComponents {
    onVariants { variant ->
        variant.sources.assets?.addGeneratedSourceDirectory(copyPage, CopyAssets::assets)
        variant.sources.assets?.addGeneratedSourceDirectory(copyModels, CopyAssets::assets)
    }
}

dependencies {
    implementation(libs.androidx.activity)
    implementation(libs.androidx.core)
    implementation(libs.androidx.webkit)

    androidTestImplementation(libs.test.runner)
    androidTestImplementation(libs.test.junit)
    androidTestImplementation(libs.test.uiautomator)
}
