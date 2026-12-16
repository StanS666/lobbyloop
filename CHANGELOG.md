# Changelog

## [1.2.2](https://github.com/cao-alter/lobbyloop/releases/tag/v1.2.2) · 2026-12-16

First public source release of LobbyLoop.

- Schedule image and video playlists by screen, date, weekday and time window. An eligible exclusive playlist temporarily takes over the daily rotation.
- The Android TV player caches media, checks file hashes, and calculates playback windows locally while disconnected.
- Saving connection settings starts a sync immediately. Slide changes no longer interfere with the offline notice timer.
- The FastAPI dashboard accepts UTF-8 admin passwords. Docker Compose keeps uploads and SQLite data in a named volume.

**Verification:** [automated build and tests](https://github.com/cao-alter/lobbyloop/actions/runs/49757514208) and [Android TV 14 offline playback exercise](docs/playback.md). Physical power management varies by device.
