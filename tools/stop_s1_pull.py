"""Stop S1 gateway on Pi; pull gateway files without overwriting laptop serial."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = "192.168.18.245"
USER = "pi"
PASSWORD = "isie2027"
DEST = Path(r"C:\Users\Alema\OneDrive\Desktop\Design Project\isie2027\data\S1_baseline")
DEST.mkdir(parents=True, exist_ok=True)

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PASSWORD, timeout=20)


def run(cmd: str, timeout: int = 60) -> str:
    print(f"$ {cmd}")
    _i, o, e = c.exec_command(cmd, timeout=timeout, get_pty=True)
    out = o.read().decode(errors="replace")
    print(out[-2500:] if out else "")
    print(f"[exit {o.channel.recv_exit_status()}]")
    return out


run("tmux send-keys -t gw C-c || true; sleep 2; tmux kill-session -t gw 2>/dev/null || true; tmux ls || echo no_tmux")
run("wc -l ~/isie2027/data/S1_baseline/rx_log.csv ~/isie2027/data/S1_baseline/decisions.csv; timedatectl status | head -n 6; date -u +%Y-%m-%dT%H:%M:%SZ")

# Pull gateway artifacts only — NEVER overwrite device_serial.log
names = [
    "rx_log.csv",
    "decisions.csv",
    "rx_raw.jsonl",
    "gateway_stdout.log",
    "DATA.md",
]
with SCPClient(c.get_transport()) as scp:
    for name in names:
        remote = f"isie2027/data/S1_baseline/{name}"
        local = DEST / name
        try:
            scp.get(remote, str(local))
            print(f"GOT {name} ({local.stat().st_size} bytes)")
        except Exception as ex:
            print(f"MISS {name}: {ex}")
    # run_meta may have timestamped name
    _i, o, _e = c.exec_command("ls ~/isie2027/data/S1_baseline/run_meta_*.json 2>/dev/null", timeout=20)
    metas = o.read().decode().strip().split()
    for remote in metas:
        base = Path(remote).name
        scp.get(remote.replace("/home/pi/", ""), str(DEST / base) if not remote.startswith("isie") else str(DEST / base))
        # paths from ls are absolute; scp needs relative from home or absolute
    for remote in metas:
        base = Path(remote).name
        try:
            scp.get(f"isie2027/data/S1_baseline/{base}", str(DEST / base))
            print(f"GOT {base}")
        except Exception as ex:
            print(f"MISS {base}: {ex}")

# Push serial TO Pi as copy (append-safe destination name if exists — use same name only after logger stopped)
serial = DEST / "device_serial.log"
if serial.exists():
    with SCPClient(c.get_transport()) as scp:
        scp.put(str(serial), "isie2027/data/S1_baseline/device_serial.log")
    print(f"PUT device_serial.log -> Pi ({serial.stat().st_size} bytes)")

c.close()
print("S1_STOPPED_AND_PULLED")
