"""Wake-on-LAN magic packets.

Sending a packet is not proof the TV woke. Most Android TV standby modes cut
power to the network interface, and Xiaomi does not document WoL for this set.
"""

from __future__ import annotations

import socket

from app.validate import normalize_mac


def magic_packet(mac: str) -> bytes:
    normalized = normalize_mac(mac)
    if not normalized:
        raise ValueError("请先填写电视的 MAC 地址")
    body = bytes.fromhex(normalized.replace(":", ""))
    return b"\xff" * 6 + body * 16


def broadcast_targets(tv_ip: str | None) -> list[tuple[str, int]]:
    targets = [("255.255.255.255", 9), ("255.255.255.255", 7)]
    if tv_ip and tv_ip.count(".") == 3:
        parts = tv_ip.split(".")
        if all(part.isdigit() and 0 <= int(part) <= 255 for part in parts):
            directed = ".".join(parts[:3] + ["255"])
            targets.append((directed, 9))
            targets.append((tv_ip, 9))
    return targets


def send_magic_packet(mac: str, tv_ip: str | None = None) -> str:
    packet = magic_packet(mac)
    targets = broadcast_targets(tv_ip)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sent = 0
    errors: list[str] = []
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(2)
        for host, port in targets:
            try:
                sock.sendto(packet, (host, port))
                sent += 1
            except OSError as exc:
                errors.append(f"{host}:{port} {exc}")
    finally:
        sock.close()
    if sent == 0:
        detail = "；".join(errors) or "没有可用的发送地址"
        raise RuntimeError(f"魔术包发送失败：{detail}")
    return f"已向 {sent} 个地址发出魔术包。服务器无法确认电视是否亮起，需要你看一眼屏幕。"
