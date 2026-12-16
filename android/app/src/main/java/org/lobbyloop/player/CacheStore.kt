package org.lobbyloop.player

import android.content.Context
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest

/** Disk cache under device-protected storage. Cap is 2 GB of the TV's 32 GB. */
class CacheStore(context: Context) {
    private val root = context.createDeviceProtectedStorageContext().filesDir
    private val mediaDir = File(root, "media").apply { mkdirs() }
    private val playlistFile = File(root, "playlist.json")

    fun savePlaylist(raw: String) {
        val stripped = runCatching {
            val obj = JSONObject(raw)
            obj.put("commands", org.json.JSONArray())
            obj.toString()
        }.getOrDefault(raw)
        playlistFile.writeText(stripped)
    }

    fun loadPlaylistJson(): String? = if (playlistFile.exists()) playlistFile.readText() else null

    fun fileFor(mediaId: String, expectedSha: String): File? {
        val file = File(mediaDir, mediaId)
        val sidecar = File(mediaDir, "$mediaId.sha")
        if (!file.exists() || !sidecar.exists()) return null
        if (sidecar.readText().trim() != expectedSha) return null
        return file
    }

    fun cacheCount(): Int = mediaFiles().size

    fun cacheBytes(): Long = mediaFiles().sumOf { it.length() }

    fun clear() {
        mediaDir.listFiles()?.forEach { it.delete() }
        playlistFile.delete()
    }

    fun downloadMissing(api: ApiClient, items: List<Slide>, onReady: (String) -> Unit) {
        val keep = items.map { it.mediaId }.toSet()
        val entries = mediaFiles().map { file ->
            CacheEntry(file.name, file.length(), file.lastModified(), file.name in keep)
        }
        val incoming = items.filter { fileFor(it.mediaId, it.sha256) == null }.sumOf { it.sizeBytes }
        for (id in planEviction(entries, incoming, MAX_BYTES)) {
            File(mediaDir, id).delete()
            File(mediaDir, "$id.sha").delete()
        }
        for (item in items) {
            if (item.mediaId.isBlank() || item.url.isBlank()) continue
            if (fileFor(item.mediaId, item.sha256) != null) continue
            val partial = File(mediaDir, item.mediaId + ".partial")
            try {
                api.download(item.url, partial)
                val digest = sha256(partial)
                if (digest != item.sha256) {
                    partial.delete()
                    continue
                }
                val dest = File(mediaDir, item.mediaId)
                if (!partial.renameTo(dest)) {
                    partial.copyTo(dest, overwrite = true)
                    partial.delete()
                }
                File(mediaDir, item.mediaId + ".sha").writeText(item.sha256)
                onReady(item.mediaId)
            } catch (_: Exception) {
                partial.delete()
            }
        }
    }

    private fun mediaFiles(): List<File> {
        return mediaDir.listFiles()?.filter {
            it.isFile && !it.name.endsWith(".sha") && !it.name.endsWith(".partial")
        } ?: emptyList()
    }

    private fun sha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(1024 * 1024)
            while (true) {
                val read = input.read(buffer)
                if (read < 0) break
                digest.update(buffer, 0, read)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    companion object {
        const val MAX_BYTES = 2L * 1024 * 1024 * 1024
    }
}
