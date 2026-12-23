plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.ttsdocreader.mobile"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.ttsdocreader.mobile"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    sourceSets {
        getByName("main") {
            // The identical React frontend build (built with VITE_BASE=./).
            assets.srcDirs("../../frontend/dist")
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.webkit:webkit:1.12.1")
    // PDF text extraction (pure-Java PDFBox port, fully offline)
    implementation("com.tom-roush:pdfbox-android:2.0.27.0")
    // HTML parsing
    implementation("org.jsoup:jsoup:1.18.3")
    // sherpa-onnx (Kokoro offline TTS, bundled espeak/lexicon frontend)
    implementation("com.xdcobra.sherpa:sherpa-onnx:1.13.8-1")

    testImplementation("junit:junit:4.13.2")
}
