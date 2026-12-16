"""One-shot checklist the owner runs on the store LAN, ideally inside the container.

Non-destructive unless --sleep, --wakeup, or --wol is passed. Those flags send
real power commands. The script prints what it could and could not prove.
"""

from __future__ import annotations

import argparse
import sys

from app import adb_client, mitv, power_control, wol


def _line(ok: bool | None, text: str) -> None:
    mark = {True: "通过", False: "失败", None: "说明"}[ok]
    print(f"[{mark}] {text}")


def checklist() -> None:
    print("循环展播 · 现场核验")
    print("在店内、电视和服务器在同一局域网时做一次。深度待机后的结果，和亮屏时不一样。")
    print()
    print("1. 电视：设置 → 关于，连续点版本号，打开开发者选项。")
    print("2. 打开 USB 调试。若有「网络调试」或「无线调试」，也打开。")
    print("3. 澎湃 OS 上的「无线调试」经常要配对码，和传统的 5555 端口不是一回事。")
    print("   电脑用 USB 连上电视后执行 adb tcpip 5555，服务器才能 adb connect。重启电视后可能要重做。")
    print("4. 第一次连接时，电视上点「允许」，并勾选始终允许。密钥写在数据卷的 .android 目录，不要删数据卷。")
    print("5. 应用管理里如果有自启动或后台限制，把「循环展播」放行。")
    print("6. 不要把本应用设成默认桌面，也不要停用系统桌面 com.mitv.tvhome，否则可能黑屏。")
    print("   开机后由服务器访问电视的 6095 端口，把「循环展播」拉到前台。")
    print("7. 节能、屏保、自动休眠建议关掉，改由排期里的开关机时间控制。")
    print("8. 打开自动对时。播放器和服务器按服务器配置的时区计算时段。")
    print("9. 澎湃 OS 3 没有设备管理员。播放器里这个按钮会隐藏，不要找这个开关。")
    print("10. 网络唤醒要在电视已经息屏、最好插网线时另测一次。亮屏时发送成功，不能证明待机能唤醒。")
    print()


def run_checks(ip: str, port: int, mac: str | None, sleep: bool, wakeup: bool, do_wol: bool) -> int:
    failures = 0
    ping_ok, ping_detail = adb_client.ping_host(ip)
    tcp_ok = adb_client.tcp_open(ip, port)
    _line(ping_ok, f"ping {ip}：{ping_detail}")
    _line(tcp_ok, f"TCP {ip}:{port} " + ("开着" if tcp_ok else "没开"))
    if not ping_ok and not tcp_ok:
        failures += 1
        _line(False, "电视 IP 目前不通。确认网段、网线，以及电视没有关网卡。")
    adb = adb_client.connect_state(ip, port)
    _line(adb.ok, "网络 ADB：" + adb.detail)
    if not adb.ok:
        failures += 1
        _line(None, "若上面是连不上：电脑 USB 连接电视后执行 adb tcpip 5555，电视上点允许并勾选始终允许。")
    alive = adb_client.tcp_open(ip, mitv.PORT, timeout=1.5)
    _line(alive, f"小米 6095 " + ("开着，亮屏时可以拉起播放器" if alive else "没开。深度待机后这是正常的，亮屏时应打开"))
    if sleep:
        result = power_control.drive_panel(ip, port, "asleep", preferred="adb_power")
        _line(result["success"], "ADB 休眠：" + result["message"])
        if not result["success"]:
            failures += 1
    else:
        _line(None, "未测试 ADB 休眠。确认可以息屏后，再加 --sleep 跑一次。")
    if wakeup:
        result = power_control.drive_panel(ip, port, "awake", preferred="adb_power")
        _line(result["success"], "ADB 唤醒：" + result["message"])
        if not result["success"]:
            failures += 1
    else:
        _line(None, "未测试 ADB 唤醒。请在息屏后加 --wakeup。待机后如果 ADB 端口消失，这一步会失败，这是正常限制。")
    if do_wol:
        if not mac:
            _line(False, "加了 --wol 但没有 --mac")
            failures += 1
        else:
            try:
                message = wol.send_magic_packet(mac, ip)
                _line(None, message + " 请看电视有没有亮。")
            except (ValueError, RuntimeError) as exc:
                _line(False, str(exc))
                failures += 1
    else:
        _line(None, "未发送网络唤醒包。待机后用 --mac 和 --wol 再试。服务器只能证明包已发出。")
    print()
    if failures:
        print(f"有 {failures} 项失败。管理页里的方法状态要以这次现场结果为准。")
    else:
        print("网络和 ADB 基本可用。休眠、唤醒、网络唤醒仍要在待机状态下各做一次，才算数。")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="循环展播现场核验")
    parser.add_argument("--ip", help="电视 IP，例如 192.0.2.20")
    parser.add_argument("--port", type=int, default=5555)
    parser.add_argument("--mac", default="", help="电视 MAC，用于 --wol")
    parser.add_argument("--sleep", action="store_true", help="发送休眠键")
    parser.add_argument("--wakeup", action="store_true", help="发送唤醒键")
    parser.add_argument("--wol", action="store_true", help="发送网络唤醒包")
    args = parser.parse_args(argv)
    checklist()
    if not args.ip:
        print("还没有检查具体电视。加上 --ip 192.168.x.x 才会探测。")
        return 0
    return run_checks(args.ip, args.port, args.mac or None, args.sleep, args.wakeup, args.wol)


if __name__ == "__main__":
    sys.exit(main())
