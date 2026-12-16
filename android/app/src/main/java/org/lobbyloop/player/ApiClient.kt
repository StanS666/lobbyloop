package org.lobbyloop.player

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

class ApiClient(private val baseUrl: String, private val token: String) {
    private val http = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.MINUTES)
        .callTimeout(15, TimeUnit.MINUTES)
        .build()

    fun syncBody(screenId: String): String {
        val encoded = URLEncoder.encode(screenId, "UTF-8")
        return get("/api/tv/sync?screen_id=$encoded")
    }

    fun download(path: String, dest: File) {
        dest.parentFile?.mkdirs()
        val response = http.newCall(request(path)).execute()
        response.use {
            if (!it.isSuccessful) throw IOException("HTTP ${it.code}")
            val body = it.body ?: throw IOException("HTTP ${it.code}")
            dest.outputStream().use { out -> body.byteStream().copyTo(out) }
        }
    }

    fun heartbeat(payload: JSONObject) {
        post("/api/tv/heartbeat", payload)
    }

    fun ack(screenId: String, ids: List<Long>, results: JSONArray) {
        val body = JSONObject()
            .put("screen_id", screenId)
            .put("command_ids", JSONArray(ids))
            .put("results", results)
        post("/api/tv/ack", body)
    }

    private fun get(path: String): String {
        val response = http.newCall(request(path)).execute()
        response.use {
            val text = it.body?.string().orEmpty()
            if (!it.isSuccessful) throw IOException("HTTP ${it.code} $text")
            return text
        }
    }

    private fun post(path: String, payload: JSONObject) {
        val body = payload.toString().toRequestBody(JSON)
        val call = request(path).newBuilder().post(body).build()
        http.newCall(call).execute().use {
            if (!it.isSuccessful) throw IOException("HTTP ${it.code}")
        }
    }

    private fun request(path: String): Request {
        val builder = Request.Builder().url(resolve(path))
        if (token.isNotBlank()) builder.header("X-TV-Token", token)
        return builder.build()
    }

    private fun resolve(path: String): String {
        if (path.startsWith("http://") || path.startsWith("https://")) return path
        return baseUrl.trimEnd('/') + "/" + path.trimStart('/')
    }

    companion object {
        private val JSON = "application/json; charset=utf-8".toMediaType()
    }
}
