import java.util.Properties

plugins {
    id("com.android.application")
    id("kotlin-android")
    id("dev.flutter.flutter-gradle-plugin")
}

val keystoreProperties = Properties()
val keystorePropertiesFile = rootProject.file("key.properties")
if (keystorePropertiesFile.exists()) {
    keystoreProperties.load(keystorePropertiesFile.inputStream())
}

android {
    namespace = "com.example.fuelsense_app"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = "27.0.12077973"

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_17.toString()
    }

    val releaseKeyAlias = keystoreProperties.getProperty("keyAlias")
    val releaseKeyPassword = keystoreProperties.getProperty("keyPassword")
    val releaseStoreFilePath = keystoreProperties.getProperty("storeFile")
    val releaseStorePassword = keystoreProperties.getProperty("storePassword")
    val releaseStoreFile = releaseStoreFilePath?.let { rootProject.file(it) }
    val hasReleaseSigning =
        releaseKeyAlias?.isNotBlank() == true &&
        releaseKeyPassword?.isNotBlank() == true &&
        releaseStoreFile?.exists() == true &&
        releaseStorePassword?.isNotBlank() == true

    signingConfigs {
        if (hasReleaseSigning) {
            create("release") {
                keyAlias = requireNotNull(releaseKeyAlias)
                keyPassword = requireNotNull(releaseKeyPassword)
                storeFile = requireNotNull(releaseStoreFile)
                storePassword = requireNotNull(releaseStorePassword)
            }
        }
    }

    defaultConfig {
        applicationId = "pk.zuhaib.fuelsense"
        minSdk = flutter.minSdkVersion
        targetSdk = 36
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    buildTypes {
        release {
            signingConfig = if (hasReleaseSigning) {
                signingConfigs.getByName("release")
            } else {
                signingConfigs.getByName("debug")
            }
        }
    }
}

flutter {
    source = "../.."
}
