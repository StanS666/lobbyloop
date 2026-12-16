package org.lobbyloop.player

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import java.io.File

/** RGB_565 halves the bitmap versus ARGB_8888. Fine for ambience photos and price boards. */
fun decodeSampled(file: File, reqW: Int, reqH: Int): Bitmap? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(file.absolutePath, bounds)
    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
    val sample = ImageSizing.sampleSize(bounds.outWidth, bounds.outHeight, reqW, reqH)
    val options = BitmapFactory.Options().apply {
        inSampleSize = sample
        inPreferredConfig = Bitmap.Config.RGB_565
        inDither = true
    }
    return BitmapFactory.decodeFile(file.absolutePath, options)
}
