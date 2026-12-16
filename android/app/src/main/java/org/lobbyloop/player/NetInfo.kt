package org.lobbyloop.player

import android.os.StatFs
import java.io.File
import java.net.Inet4Address
import java.net.NetworkInterface

fun localIpv4(): String {
    return try {
        val interfaces = NetworkInterface.getNetworkInterfaces() ?: return ""
        for (intf in interfaces) {
            for (address in intf.inetAddresses) {
                if (address is Inet4Address && !address.isLoopbackAddress) {
                    return address.hostAddress ?: ""
                }
            }
        }
        ""
    } catch (_: Exception) {
        ""
    }
}

fun freeBytes(dir: File): Long {
    return try {
        val stat = StatFs(dir.absolutePath)
        stat.availableBytes
    } catch (_: Exception) {
        0L
    }
}
