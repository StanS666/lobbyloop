# LobbyLoop · 循环展播

[![Build and test](https://github.com/cao-alter/lobbyloop/actions/workflows/build.yml/badge.svg)](https://github.com/cao-alter/lobbyloop/actions/workflows/build.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-18775f)](LICENSE)

Self-hosted digital signage for Android TV. Upload images and videos in a web dashboard, choose which screens should play them, and schedule a campaign to take over the daily rotation. The player caches media and evaluates the schedule locally when the server is offline.

网页后台和电视播放器均使用简体中文。后台使用 FastAPI 和 SQLite，可在一台电脑或 NAS 上运行。适合先用模拟电视试播，再接入局域网中的 Android TV。

| 01 · Open studio | 02 · Design talks |
| --- | --- |
| ![First scheduled slide on Android TV](docs/open-studio.png) | ![Second scheduled slide on Android TV](docs/design-talks.png) |

These frames were captured on an Android TV 14 emulator with a three-second rotation. [See the offline playback test](docs/playback.md), or download the two images above to try the same playlist.

## Try it without a TV / 无电视试跑

From the repository root, use Python 3.12 and a POSIX shell. Install FFmpeg and FFprobe for thumbnails and media metadata.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements-dev.txt
python -m pytest -q
export ADMIN_PASSWORD="$(openssl rand -hex 24)"
export TV_API_TOKEN="$(openssl rand -hex 24)"
export DATA_DIR="$(mktemp -d)"
PYTHONPATH=backend python -m app &
server_pid=$!
```

When the server is ready, run these commands **in the same shell**. The smoke test creates a playlist on `main`, downloads a sample image, sends a heartbeat, and requests a blackout and resume. Use it only with a disposable instance. To browse the dashboard before stopping the server, open `http://127.0.0.1:8780` and sign in using the generated `ADMIN_PASSWORD`.

```sh
BASE_URL=http://127.0.0.1:8780 python scripts/smoke.py
kill "$server_pid"
```

## Deploy the dashboard / 部署后台

1. Copy `.env.example` to `.env`. Set `ADMIN_PASSWORD` and `TV_API_TOKEN` to **different** random strings. Run `openssl rand -hex 24` twice to generate them. Keep `.env` private.
2. For local access, leave `BIND_ADDRESS=127.0.0.1`. For TV access, set it to the server’s IP on a trusted LAN. Set `TZ` to the desired scheduling time zone.
3. Run `docker compose up --build --wait`. Visit `http://127.0.0.1:8780` for local mode, or use the configured address and port. Sign in with `ADMIN_PASSWORD`. The named volume `lobbyloop-data` holds the database, uploads and any ADB authorizations. `docker compose down` stops the service and preserves this volume.

**第一次播放：** 打开「素材」上传一张横图，在「排期」新建并启用一份排期，勾选默认屏幕 `main`，加入图片并保存。日期和时段留空即可全天播放。给活动建立另一份排期，设置日期并勾选「独占」，有活动内容可播时就会替换日常轮播。

## Android TV

Use JDK 17, Android SDK Platform 35 and Build Tools 35.0.0. Set `ANDROID_HOME`, then:

```sh
cd android
./gradlew testDebugUnitTest assembleDebug
```

Install `app/build/outputs/apk/debug/app-debug.apk` on a test TV (Android 7.0+). The application ID is `org.lobbyloop.player`. Debug builds use the developer’s local signing key. Release builds are unsigned; keep private signing material outside this repository.

在电视上输入服务器的局域网地址（含协议和端口）、屏幕编号 `main` 和 `TV_API_TOKEN`，点击「测试连接」后保存。按菜单键或连续按五次方向上键可重新打开设置。先完成一次同步，再测试离线轮播。

For an Android TV emulator, run `adb reverse tcp:8780 tcp:8780` with the emulator as the only connected device. Enter `http://127.0.0.1:8780` in the player. A physical TV on the LAN needs the server’s actual address instead.

To test offline playback, schedule two images for three seconds each. Wait for both to appear, then disconnect the player from the server. Both images should keep alternating. The offline banner should disappear after eight seconds, even when a slide changes. Reconnect and check that the next successful sync updates the dashboard heartbeat. See [the playback checks](docs/playback.md).

Blackout hides content but may leave the panel powered. Hardware sleep and wake depend on the TV firmware, network and optional ADB, Wake-on-LAN or Xiaomi LAN support. Basic playback does not require remote power control.

## License

[MIT](LICENSE) © 2026 cao-alter. See [third-party components](THIRD_PARTY.md) for dependency and distribution notes.
