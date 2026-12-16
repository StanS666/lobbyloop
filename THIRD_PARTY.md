# Third-party components

This inventory covers the wrapper and primary direct dependencies. It is not a license manifest for a built APK or container image.

| Component | Used for | Upstream license |
| --- | --- | --- |
| [Gradle Wrapper 8.11.1](https://github.com/gradle/gradle/tree/v8.11.1) | Build bootstrap; scripts and wrapper JAR included | Apache-2.0, see `META-INF/LICENSE` in the JAR |
| [Kotlin](https://github.com/JetBrains/kotlin), [coroutines](https://github.com/Kotlin/kotlinx.coroutines), [AndroidX](https://github.com/androidx/androidx), [Media3](https://github.com/androidx/media), [OkHttp](https://github.com/square/okhttp) | Player UI, playback, sync | Apache-2.0; OkHttp also includes public suffix data under MPL-2.0 |
| [FastAPI](https://github.com/fastapi/fastapi), [Uvicorn](https://github.com/encode/uvicorn), [python-multipart](https://github.com/Kludex/python-multipart) | API and uploads | MIT, BSD-3-Clause, Apache-2.0 respectively |
| [SQLite](https://www.sqlite.org/copyright.html) | Local storage | Public domain |

The Dockerfile installs Debian packages for FFmpeg, FFprobe and ADB. Their binaries are not included in this source tree. For binary redistribution, review the actual resolved dependencies, notices, source obligations and [FFmpeg build configuration](https://ffmpeg.org/legal.html). Check [Android SDK terms](https://developer.android.com/studio/terms) separately for SDK tools.
