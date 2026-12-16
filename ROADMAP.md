# Roadmap · 开发计划

These are proposed improvements. For shipped behavior, see the [changelog](CHANGELOG.md).

| Priority | Problem to solve | How to check it |
| --- | --- | --- |
| Playback reliability · 离线恢复 | Turn the [manual network recovery exercise](docs/playback.md) into a repeatable emulator test. | Restart offline, observe both cached slides, verify the notice clears, then verify the next heartbeat. |
| First run · 首次部署 | Make it easier to tell a wrong screen ID from an unreachable dashboard or a missing token. | A new operator can correct each configuration problem from the TV settings screen. |
| Screen health · 屏幕状态 | Help operators distinguish stale heartbeats from a player that is online but has no eligible content. | Display last successful sync, cache readiness and the reason for an idle screen. |
| Language support · 多语言 | Make the player and dashboard usable in English as well as Simplified Chinese. | Run the same first-playlist exercise in both languages, including error messages. |

Which of these would help your installation? [Describe the setup and the task](https://github.com/cao-alter/lobbyloop/issues/new/choose) using sample names and media.
