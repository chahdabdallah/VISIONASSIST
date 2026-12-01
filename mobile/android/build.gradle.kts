allprojects {
    repositories {
        google()
        mavenCentral()
    }
}

val newBuildDir: Directory =
    rootProject.layout.buildDirectory
        .dir("../../build")
        .get()
rootProject.layout.buildDirectory.value(newBuildDir)

// Flutter audio plug-ins currently request nearby, but different, Android
// Gradle and Kotlin plug-in versions. Build every Android subproject with the
// versions selected by this application so a single compatible toolchain is
// used for camera streaming, audio capture, and audio playback.
gradle.beforeProject {
    buildscript.configurations.configureEach {
        resolutionStrategy.eachDependency {
            if (requested.group == "com.android.tools.build" && requested.name == "gradle") {
                useVersion("9.1.0")
                because("All Android plug-ins use the application's Android Gradle Plugin 9.1.0.")
            }
            if (
                requested.group == "org.jetbrains.kotlin" &&
                (requested.name == "kotlin-gradle-plugin" || requested.name == "kotlin-gradle-plugin-api") &&
                requested.version == "2.2.10"
            ) {
                useVersion("2.4.0")
                because("All Android plug-ins use the application's Kotlin Gradle Plugin 2.4.0.")
            }
        }
    }
}

subprojects {
    val newSubprojectBuildDir: Directory = newBuildDir.dir(project.name)
    project.layout.buildDirectory.value(newSubprojectBuildDir)
}
subprojects {
    project.evaluationDependsOn(":app")
}

tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}
