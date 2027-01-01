plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

android {
    namespace = "app.dincharya"
    compileSdk = 37
    defaultConfig {
        applicationId = "app.dincharya"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.11.0"
    }
    buildTypes {
        debug { applicationIdSuffix = ".dev" }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures { compose = true }
}

// Only the debug app app.dincharya.dev exists in M11; the personal app and its key belong to the release milestone.
androidComponents {
    beforeVariants(selector().withBuildType("release")) { it.enable = false }
}

dependencies {
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.material3)
    implementation(libs.activity.compose)
}
