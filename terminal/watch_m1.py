"""Read only known M1 diagnostics from the P4 USB Serial/JTAG port."""
import re
import sys
import time
import serial
from serial.tools.list_ports import comports


def monitor(seconds):
    deadline = time.monotonic() + seconds
    seen = set()
    pattern = re.compile(r'M1_(?:CHECK step=\d+ value=NAS CPU  (?:--|\d+)%|READY(?: stack_free=\d+)?|EXIT(?: stack_free=\d+)?|SMOKE_FAIL step=\d+|SMOKE_PASS|OFFLINE|REPLY\s+NAS CPU  \d+%)|Guru Meditation Error|Stack canary watchpoint triggered|assert failed|Backtrace:(?: 0x[0-9a-fA-F]+:0x[0-9a-fA-F]+)+|ESP-ROM:esp32p4|M1 startup failed|Lua callback failed|Brownout detector|Rebooting\.\.\.|Stack protection fault')
    while time.monotonic() < deadline:
        ports = [p.device for p in comports() if (p.vid, p.pid) == (0x303a, 0x1001)]
        if len(ports) != 1:
            time.sleep(.15)
            continue
        try:
            with serial.Serial(port=None, baudrate=115200, timeout=.3) as uart:
                uart.port = ports[0]
                uart.dtr = uart.rts = False
                uart.open()
                while time.monotonic() < deadline:
                    text = uart.read_until(size=2048).decode('utf-8', 'ignore')
                    for match in pattern.finditer(text):
                        tag = match.group()
                        if tag not in seen or tag.startswith('M1_'):
                            print(tag, flush=True)
                        seen.add(tag)
        except serial.SerialException:
            time.sleep(.2)
    return int('M1_SMOKE_PASS' not in seen or any(t.startswith(('Guru','assert','Stack','M1_SMOKE_FAIL','Rebooting')) for t in seen))


if __name__ == '__main__':
    sys.exit(monitor(int(sys.argv[1]) if len(sys.argv) > 1 else 35))
