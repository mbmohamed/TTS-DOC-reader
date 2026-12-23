pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
        // sherpa-onnx Android AAR (repackaged from k2-fsa/sherpa-onnx by
        // XDcobra's CI from upstream tags; see mobile/README.md provenance)
        maven { url = uri("https://xdcobra.github.io/maven/") }
    }
}
rootProject.name = "TTS-DOC-reader-mobile"
include(":app")
