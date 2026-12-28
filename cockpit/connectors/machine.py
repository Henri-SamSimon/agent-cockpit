"""This computer: its own name, how busy the processor is, how full the memory is.

COMMAND only reads. The ssh connector runs the same text on other computers, so both are read the same way.
"""
import platform
import re

from cockpit.connectors.run import run
from cockpit.model import HUB

COMMAND = """
PATH=$PATH:/usr/sbin:/sbin
uname -s
if [ "$(uname -s)" = Darwin ]; then
  scutil --get ComputerName 2>/dev/null || hostname -s
  sysctl -n hw.ncpu hw.memsize hw.pagesize
  echo "cpu $(ps -A -o %cpu= | awk '{s+=$1} END {print s}')"
  vm_stat
else
  uname -n
  head -n 1 /proc/stat; sleep 0.5; head -n 1 /proc/stat
  cat /proc/meminfo
fi
"""
BUSY = 25      # percent of the processor from which a machine counts as working


def read(settings):
    found = parse(run(["sh", "-c", COMMAND], LC_ALL="C"))
    return answer("machine:this", found.pop("name") or platform.node(), found, "this computer")


def answer(id, name, numbers, detail):
    busy = numbers.get("Processor %", 0) >= BUSY
    return {"nodes": [{"id": id, "kind": "machine", "name": name, "state": "working" if busy else "idle", "detail": detail, "numbers": numbers}],
            "links": [{"from": HUB, "to": id, "label": "runs on"}]}


def parse(text):
    """{"name", "Processor %", "Memory %"} from what COMMAND printed; a number that cannot be read is left out."""
    lines = text.strip().splitlines()
    if len(lines) < 2:
        raise ValueError("the computer gave no numbers")
    found = {"name": lines[1].strip()}
    cpu, memory = _mac(lines[2:]) if lines[0] == "Darwin" else _linux(lines[2:])
    for name, share in (("Processor %", cpu), ("Memory %", memory)):
        if share is not None:
            found[name] = max(0, min(100, round(100 * share)))
    return found


def _mac(lines):
    try:
        cores, size, page = (int(line) for line in lines[:3])
        cpu = float(lines[3].split()[1].replace(",", ".")) / 100 / cores
    except (ValueError, IndexError):
        return None, None
    pages = {name: int(n) for name, n in re.findall(r'^"?([^":\n]+)"?:\s+(\d+)\.$', "\n".join(lines[4:]), re.M)}
    # as the Activity Monitor counts: app memory + wired + compressed
    try:
        used = pages["Anonymous pages"] - pages["Pages purgeable"] + pages["Pages wired down"] + pages["Pages occupied by compressor"]
    except KeyError:
        return cpu, None
    return cpu, used * page / size


def _linux(lines):
    ticks = [[int(n) for n in line.split()[1:9]] for line in lines if line.startswith("cpu ")]
    cpu = None
    if len(ticks) == 2:
        spent = [b - a for a, b in zip(*ticks)]
        cpu = 1 - (spent[3] + spent[4]) / sum(spent) if sum(spent) else 0      # 3 and 4: idle, waiting for a disk
    sizes = {name: int(n) for name, n in re.findall(r"^(\w+):\s+(\d+) kB$", "\n".join(lines), re.M)}
    if not sizes.get("MemTotal") or "MemAvailable" not in sizes:
        return cpu, None
    return cpu, 1 - sizes["MemAvailable"] / sizes["MemTotal"]
