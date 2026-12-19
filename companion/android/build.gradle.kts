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

subprojects {
    val newSubprojectBuildDir: Directory = newBuildDir.dir(project.name)
    project.layout.buildDirectory.value(newSubprojectBuildDir)
}
subprojects {
    project.evaluationDependsOn(":app")
}

// Android lint's release check crashes inside image_picker_android (a NoSuchMethodError in lint's own JavaDoc
// parser while reading that plugin's comments: a lint tool bug, not a finding), which failed assembleRelease.
// Skip lint's release check for that one plugin only; the app and every other plugin keep theirs.
subprojects {
    if (name == "image_picker_android") {
        tasks.configureEach {
            if (name.startsWith("lintVital")) enabled = false
        }
    }
}

tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}
