import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

// Where the signing key is, kept out of the repository: file, password, alias. Without it only debug builds work.
val signing = Properties().apply { rootProject.file("signing.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) } }

android {
    namespace = "app.kronos"
    compileSdk = 36
    defaultConfig {
        applicationId = "app.kronos"
        minSdk = 26
        targetSdk = 35
        versionCode = 15
        versionName = "2.3.1"
        // "-Pabis=x86_64" builds for the emulator.
        ndk { abiFilters += (findProperty("abis") as String? ?: "arm64-v8a").split(",") }
    }
    signingConfigs {
        if (signing.isNotEmpty()) create("own") {
            storeFile = file(signing.getProperty("file"))
            storePassword = signing.getProperty("password")
            keyAlias = signing.getProperty("alias")
            keyPassword = signing.getProperty("password")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.findByName("own")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    // prepare.py puts the page, the speech models and the assistant's Python code here.
    sourceSets.getByName("main").assets.srcDir("prepared/assets")
    androidResources { noCompress += listOf("onnx", "ort", "glb", "whl", "zip") }
}

chaquopy {
    defaultConfig {
        version = "3.13"
        pip {
            install("httpx==0.29.0")
            install("icalendar==7.3.3")
            install("recurring-ical-events==3.10.3")
            install("tzdata==2026.6")
        }
    }
    sourceSets.getByName("main") { srcDir("prepared/python") }
}

dependencies {
    implementation(files("libs/sherpa-onnx.aar"))
    implementation("androidx.core:core-ktx:1.17.0")
    implementation("androidx.webkit:webkit:1.14.0")
}
