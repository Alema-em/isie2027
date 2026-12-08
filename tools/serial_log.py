"""Capture ESP32 Serial with auto-reconnect; DTR/RTS low to avoid USB auto-reset.

  python tools/serial_log.py COM5 data/S0_smoke/device_serial.log
"""

from __future__ import annotations

import datetime
import sys
import time

try:
    import serial
except ImportError as exc:
    raise SystemExit("pip install pyserial") from exc


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("usage: python serial_log.py COMx path/to/device_serial.log")
    port, out = sys.argv[1], sys.argv[2]
    lost_noted = False
    with open(out, "a", encoding="utf-8") as f:

        def note(msg: str) -> None:
            ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
            f.write(f"{ts} {msg}\n")
            f.flush()
            print(msg)

        while True:
            try:
                s = serial.Serial()
                s.port = port
                s.baudrate = 115200
                s.timeout = 1
                s.dtr = False
                s.rts = False
                s.open()
                lost_noted = False
                note(f"# PORT_OPEN {port}")
                while True:
                    line = s.readline().decode("utf-8", "replace").strip()
                    if line:
                        note(line)
            except (serial.SerialException, OSError) as exc:
                if not lost_noted:
                    note(f"# PORT_LOST {exc}")
                    lost_noted = True
                time.sleep(2)


if __name__ == "__main__":
    main()
