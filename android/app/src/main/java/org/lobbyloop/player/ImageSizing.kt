package org.lobbyloop.player

/**
 * Some TV players have only 2 GB of RAM. A decoded 4K bitmap is ~33 MB in RGB_8888 and
 * a second copy during a transition is enough to get the process killed.
 * We subsample so the long edge stays at 1920 on low-RAM devices and decode as RGB_565.
 */
object ImageSizing {
    fun sampleSize(srcW: Int, srcH: Int, reqW: Int, reqH: Int): Int {
        var sample = 1
        if (srcW <= 0 || srcH <= 0 || reqW <= 0 || reqH <= 0) return 1
        while (srcW / (sample * 2) >= reqW && srcH / (sample * 2) >= reqH) {
            sample *= 2
        }
        return sample
    }

    fun targetPixels(displayW: Int, displayH: Int, lowMemory: Boolean): Pair<Int, Int> {
        val cap = if (lowMemory) 1920 else 2560
        val width = displayW.coerceAtLeast(1)
        val height = displayH.coerceAtLeast(1)
        val longEdge = maxOf(width, height)
        if (longEdge <= cap) return width to height
        val scale = cap.toFloat() / longEdge
        return (width * scale).toInt().coerceAtLeast(1) to (height * scale).toInt().coerceAtLeast(1)
    }
}
