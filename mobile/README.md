# Fusion for Android

Fusion plays local music and video on Android 8.0 (API 26) and later. This Android app uses Java and AndroidX Media3. It runs independently of the desktop app and does not require a server or internet access.

## Install and play

1. Download the [signed APK](https://github.com/kentoxicatd1/Fusion/releases/download/android-v1.1.0/Fusion-Android-1.1.0.apk) and open it using the phone's file manager. Choose **Update** if Fusion 1.0.0 is already installed. If prompted, allow that file manager to install the APK. You can turn the permission off again after installation.
2. In Fusion, tap **Add folder**, select a media folder and confirm **Use this folder**. Android restricts some top-level folders. You can select a subfolder or use **Choose files** instead.
3. Tap **Music** or **Videos** and select a track. The down arrow collapses playback to the mini player. Tap the mini player to return.
4. The three-dot menu beside a track adds it to a playlist or queue. Long-press a queue entry to move or remove it.
5. Tap the video to show seek, subtitle, audio and full-screen controls. Add a folder containing a video and a matching subtitle such as `movie.mp4` and `movie.srt`. Use **CC** to select the external track. Matching by filename works with Android's local storage provider.
6. **Settings** lets you manage sources, rescan after changing files, and switch between dark and light themes. Removing a source only releases the app's access. Playlists and playback positions stay in the app's private storage.

Media3 uses Android decoders. Formats and subtitle styling can differ from the desktop build. This version has no desktop library sync, floating video window, or desktop EQ preset import.

## Ten-band equalizer

<img src="equalizer.png" alt="Fusion's Android equalizer showing the response graph, preamp and ten frequency controls" width="320">

Open **Settings → Equalizer** or tap the waveform bars on **Now playing**. The upgrade starts flat because the previous system equalizer used different frequencies on each device. Library sources and playlists are preserved when updating in place.

- Adjust 31, 62, 125, 250 and 500 Hz, then 1, 2, 4, 8 and 16 kHz. Each band and the preamp have a ±12 dB range in 0.5 dB steps. Tap a gain number to zero that slider.
- Select any of the 11 desktop presets, or use the three-dot menu to save, rename and delete your own. **Reset** returns all sliders to zero. The top switch bypasses the EQ without erasing your settings. **Music only** bypasses the filters during videos.
- The response graph shows the selected gain before peak limiting. Fusion runs the ten peaking filters on decoded audio at the source sample rate, skipping frequencies at or above half that rate. A stereo-linked limiter controls peaks with immediate attack and a 50 ms release. The desktop app uses a fixed 48 kHz rate and FFmpeg's lookahead limiter, so peaks and high frequencies may sound different.

## Build on Windows without Android Studio

Use JDK 17, Android SDK Platform 36 and Android SDK Build Tools 36.0.0. Set `JAVA_HOME` to your JDK and `ANDROID_HOME` to your SDK. Run the included Gradle wrapper from the `mobile` directory.

```powershell
.\gradlew.bat testDebugUnitTest lintDebug assembleDebug
```

Install `build/outputs/apk/debug/Fusion-debug.apk` on a test device. Debug builds use a different signing key and cannot update a release installation.

To build a release, run `.\gradlew.bat assembleRelease`. The build looks for a PKCS12 keystore named `fusion-mobile.p12` with alias `fusion` and a `fusion-mobile.properties` file containing the `password` property in `%USERPROFILE%\.android`. Without signing configuration, Gradle produces an unsigned APK. Keep signing credentials outside the repository.

## License

Fusion uses the [project GPLv3 license](../LICENSE). The Android build uses [AndroidX Media3](https://github.com/androidx/media) and [AndroidX Activity](https://android.googlesource.com/platform/frameworks/support/+/androidx-main/activity/) under the Apache License 2.0.
