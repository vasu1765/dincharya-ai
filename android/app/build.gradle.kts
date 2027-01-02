import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

android {
    namespace = "app.dincharya"
    compileSdk = 37
    defaultConfig {
        applicationId = "app.dincharya"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.12.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
    // Two apps beside each other on the phone: debug is the owner's own app with real data, lab is the one that tests and agents use.
    buildTypes {
        // the word before :// in the link of personal-api.py pair, so that it opens only the app it was made for
        debug { applicationIdSuffix = ".dev"; manifestPlaceholders["pairing"] = "dincharya" }
        create("lab") { initWith(getByName("debug")); applicationIdSuffix = ".test"; manifestPlaceholders["pairing"] = "dincharya-lab" }
    }
    testBuildType = "lab"
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures { compose = true }
    // only the languages of the app. The libraries also bring a pseudo language, which a phone in English was given: invisible signs around every word
    androidResources { localeFilters += listOf("en", "en-rIN", "hi", "b+hi+Latn") }
    // build.py puts tests/fixtures/api-v1 of the repository here: the same examples as the Python tests.
    // In the debug app, for local tests, previews and the phone; never in the app the owner uses daily.
    sourceSets.named("debug") {
        resources.directories.add("../fixtures")
        res.directories.add("src/personal/res")                          // its name
    }
    sourceSets.named("lab") {                                             // the same as debug, with its own name and icon in src/lab/res
        kotlin.directories.add("src/debug/java")
        res.directories.add("src/debug/res")
        resources.directories.add("../fixtures")
    }

    // android-tools/rehearse.py: the journeys of the phone on the computer, against the service named in this private file
    val journeys = providers.gradleProperty("journeys").orNull?.let { path -> Properties().apply { file(path).reader().use(::load) } }
    if (journeys != null) sourceSets.named("test") { kotlin.directories.add("src/androidTest/java/app/dincharya/e2e") }

    testOptions.unitTests {
        isIncludeAndroidResources = true
        all { test ->
            // verify (default): compare with src/test/screenshots. record: write new pictures into -PscreensDir
            val mode = providers.gradleProperty("screens").getOrElse("verify")
            val pictures = providers.gradleProperty("screensDir").getOrElse("src/test/screenshots")
            test.maxParallelForks = 1
            test.maxHeapSize = "1g"
            test.systemProperty("roborazzi.test.$mode", "true")
            test.systemProperty("dincharya.screens", pictures)
            test.systemProperty("maven.repo.local", gradle.gradleUserHomeDir.resolve("robolectric").path)
            journeys?.forEach { (name, value) -> test.systemProperty("journey.$name", value) }
            test.inputs.files(fileTree("src/test/screenshots")).withPropertyName("screenshots")
            if (mode == "record") test.outputs.upToDateWhen { false }
            test.outputs.cacheIf { mode == "verify" }
            test.testLogging { events("failed"); exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.SHORT }
        }
    }
}

// Only app.dincharya.dev and app.dincharya.test exist; the release app and its key belong to the release milestone.
androidComponents {
    beforeVariants(selector().withBuildType("release")) { it.enable = false }
}

dependencies {
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.material3)
    implementation(libs.activity.compose)
    implementation(libs.lifecycle.viewmodel.compose)
    implementation(libs.lifecycle.runtime.compose)
    implementation(libs.navigation.compose)
    implementation(libs.serialization.json)
    implementation(libs.coroutines.android)
    implementation(libs.okhttp)
    debugImplementation(libs.compose.ui.test.manifest)
    "labImplementation"(libs.compose.ui.test.manifest)

    testImplementation(libs.junit)
    testImplementation(libs.robolectric)
    testImplementation(libs.roborazzi)
    testImplementation(libs.roborazzi.compose)
    testImplementation(libs.mockwebserver)
    testImplementation(libs.okhttp.tls)
    testImplementation(libs.coroutines.test)
    testImplementation(libs.androidx.test.core)
    testImplementation(libs.androidx.test.junit)
    testImplementation(platform(libs.compose.bom))
    testImplementation(libs.compose.ui.test.junit4)

    androidTestImplementation(platform(libs.compose.bom))
    androidTestImplementation(libs.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.test.runner)
    androidTestImplementation(libs.androidx.test.junit)
}
