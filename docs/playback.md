# Playback and network recovery

This exercise uses an Android TV emulator, a disposable server, and two images. It checks the player’s actual UI, not only the scheduling policy. It does not require network ADB, TV power management or physical display access.

## Verified on Android TV 14

Player 1.2.2 (API 34, 1280×720) displayed both images from a clean install. With the server disconnected, a cold start loaded the two images from disk. Both continued to rotate while the server’s last heartbeat remained unchanged. The offline notice disappeared without user input. Reconnecting produced a new heartbeat reporting `playing` and two cached files.

| Cold start without the server | After reconnection |
| --- | --- |
| ![Cached slide with the offline notice](offline.png) | ![The same slide with the notice dismissed](recovered.png) |

## Reproduce the test

1. Start the [Compose deployment](../README.md#deploy-the-dashboard--部署后台) using the default loopback binding. Leave the hardware control fields empty.
2. In **素材**, upload two distinct landscape images. In **排期**, create an enabled playlist for `main`. Leave all date and time limits blank and save. Add both images. Set each image’s duration to **3 seconds** and save each item.
3. With a single Android TV emulator connected, run `adb reverse tcp:8780 tcp:8780`. Install the debug APK and launch **循环展播**. Press Menu and enter `http://127.0.0.1:8780`, screen `main`, and the player token. **测试连接** should report two items. Choose **保存并返回**.
4. Watch both slides appear. Record the last heartbeat time in **总览**.
5. Run `adb reverse --remove tcp:8780`. Wait for the next sync (normally up to 60 seconds), or cold-start the player using the commands below to also check disk cache recovery.

   ```sh
   adb shell am force-stop org.lobbyloop.player
   adb shell am start -W -n org.lobbyloop.player/.MainActivity
   ```

6. Both images should still alternate. The banner **连不上服务器，继续播放已缓存的内容** should appear once and go away after eight seconds. Changing slides must not reset the banner timer.
7. Restore the connection with `adb reverse tcp:8780 tcp:8780`. Within the next successful retry the heartbeat should advance, the player should report two cached items and the banner should be hidden.

The player’s [sync and status handlers](../android/app/src/main/java/org/lobbyloop/player/MainActivity.kt) are separate from the slide timer. The [policy tests](../android/app/src/test/java/org/lobbyloop/player/PolicyTest.kt) cover offline scheduling, exclusive campaigns, and eviction order.
