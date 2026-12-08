import paramiko
from scp import SCPClient
from pathlib import Path

HOST = "192.168.18.245"
USER = "pi"
PASSWORD = "isie2027"
LOCAL = Path(r"C:\Users\Alema\OneDrive\Desktop\Design Project\isie2027")

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PASSWORD, timeout=20)


def run(cmd: str, timeout: int = 60) -> str:
    print(f"$ {cmd[:180]}")
    _i, o, e = c.exec_command(cmd, timeout=timeout, get_pty=True)
    out = o.read().decode(errors="replace")
    err = e.read().decode(errors="replace")
    code = o.channel.recv_exit_status()
    text = (out + ("\n" + err if err.strip() else "")).strip()
    if text:
        print(text[-3500:])
    print(f"[exit {code}]")
    return text


run("mkdir -p ~/isie2027/data/S1_baseline/photos")
run("tmux kill-session -t gw 2>/dev/null || true")

# sync gateway code + README + service + DATA template notes
with SCPClient(c.get_transport()) as scp:
    scp.put(str(LOCAL / "pi" / "shadow_gateway.py"), "isie2027/pi/shadow_gateway.py")
    scp.put(str(LOCAL / "pi" / "README_SMOKE.md"), "isie2027/pi/README_SMOKE.md")
    scp.put(str(LOCAL / "data" / "S1_baseline" / "DATA.md"), "isie2027/data/S1_baseline/DATA.md")
    scp.put(str(LOCAL / "data" / "S0_smoke" / "DATA.md"), "isie2027/data/S0_smoke/DATA.md")

run(
    "tmux new-session -d -s gw "
    "'cd ~/isie2027/pi && python3 shadow_gateway.py --mqtt --host 127.0.0.1 "
    "--period 60 --session S1_baseline --K 3 --zones 1 2>&1 | "
    "tee -a ~/isie2027/data/S1_baseline/gateway_stdout.log'"
)
run("sleep 4; tmux ls; timedatectl status | sed -n '1,8p'; hostname -I")
run("timeout 15 mosquitto_sub -h 127.0.0.1 -t 'zone/#' -v -C 2 || true")
run("sleep 2; wc -l ~/isie2027/data/S1_baseline/rx_log.csv 2>/dev/null; tail -n 3 ~/isie2027/data/S1_baseline/rx_log.csv 2>/dev/null || true")
c.close()
print("S1_GATEWAY_STARTED")
