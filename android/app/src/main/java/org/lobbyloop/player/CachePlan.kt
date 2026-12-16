package org.lobbyloop.player

data class CacheEntry(
    val mediaId: String,
    val bytes: Long,
    val lastUsed: Long,
    val keep: Boolean,
)

/** Drop files that are not in the current playlist first, oldest first, until the cap fits. */
fun planEviction(entries: List<CacheEntry>, incoming: Long, maxBytes: Long): List<String> {
    var total = entries.sumOf { it.bytes } + incoming
    if (total <= maxBytes) return emptyList()
    val ordered = entries.sortedWith(compareBy<CacheEntry> { it.keep }.thenBy { it.lastUsed })
    val drop = mutableListOf<String>()
    for (entry in ordered) {
        if (total <= maxBytes) break
        drop += entry.mediaId
        total -= entry.bytes
    }
    return drop
}
