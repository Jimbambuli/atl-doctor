# SPDX-License-Identifier: GPL-3.0-or-later
"""Missing native pieces in a log: libraries that do not load, symbols that do not resolve, EGL and audio errors."""
from __future__ import annotations

import re

from ..findings import Finding, Klass, Occurrence

# (category, pattern whose group 1 names the piece, class)
PATTERNS: list[tuple[str, re.Pattern, Klass]] = [
    ("dlopen", re.compile(r'dlopen failed: library "([^"]+)"'), Klass.MISSING),
    ("dlopen", re.compile(r'couldn\'t find "([^"]+\.so)"'), Klass.MISSING),
    ("dlopen", re.compile(r"([\w.+-]+\.so[\w.]*): cannot open shared object file"), Klass.MISSING),
    ("symbol", re.compile(r'cannot locate symbol "([^"]+)"'), Klass.MISSING),
    ("symbol", re.compile(r"undefined symbol: (\S+)"), Klass.MISSING),
    ("egl", re.compile(r"\b(EGL_BAD_\w+)"), Klass.OTHER),
    ("egl", re.compile(r"\b(egl\w+) failed", re.I), Klass.OTHER),
    ("audio", re.compile(r"\b(AAudio|OpenSL ?ES|AudioTrack|AudioRecord)\w*.*(?:error|fail|not supported)", re.I),
     Klass.OTHER),
    ("audio", re.compile(r"^(ALSA) lib .*(?:Unknown|error|fail|cannot)", re.I), Klass.OTHER),
]
TITLES = {"dlopen": "native library does not load: {}", "symbol": "native symbol not found: {}",
          "egl": "EGL error: {}", "audio": "audio error ({})"}
SUGGEST = {"dlopen": "Provide the library (or the one it depends on) in ATL's native search path.",
           "symbol": "Implement the missing native symbol in ATL's NDK libraries.",
           "egl": "Check ATL's EGL/surface glue for this call.",
           "audio": "Check ATL's audio backend for this API."}


def native_findings(text: str, side: str, phase: str = "start", phase_index: int = 0) -> list[Finding]:
    """One finding per missing piece, counted per log line (first matching pattern of a line wins)."""
    found: dict[str, Finding] = {}
    for line in text.splitlines():
        body = re.sub(r"^\s*[VDIWEF]/[^:]*:\s?", "", line)  # logcat prefix
        for cat, rx, klass in PATTERNS:
            m = rx.search(body)
            if not m:
                continue
            what = m.group(1)
            what = "ALSA" if cat == "audio" and what.upper() == "ALSA" else what
            key = f"{cat}:{what}"
            if key not in found:
                found[key] = Finding("native", key, klass, TITLES[cat].format(what), SUGGEST[cat],
                                     [Occurrence(phase, phase_index, side, 0)], {"line": body.strip()[:200]})
            o = found[key].occurrences[0]
            found[key].occurrences[0] = Occurrence(o.phase, o.phase_index, o.side, o.count + 1)
            break
    return list(found.values())


# --- where a native crash happened: addresses of the log mapped onto /proc/PID/maps ---

_MAPS_LINE = re.compile(r"^([0-9a-f]+)-([0-9a-f]+)\s+(\S+)\s+([0-9a-f]+)\s+\S+\s+\d+\s*(.*)$")
# register/frame addresses a fault handler or a tombstone-style backtrace prints: "pc 00007f12...", "rip 0x...", "#01 pc ..."
_PC = re.compile(r"\b(?:pc|rip|RIP:?)\s+(?:0x)?([0-9a-f]{6,16})\b")
_FAULT = re.compile(r"fault addr (0x[0-9a-fA-F]+)")


def parse_maps(text: str) -> list[tuple[int, int, int, str]]:
    """(start, end, file offset, path) of every mapping that is readable; anonymous ones have an empty path."""
    out = []
    for line in text.splitlines():
        m = _MAPS_LINE.match(line)
        if m:
            out.append((int(m.group(1), 16), int(m.group(2), 16), int(m.group(4), 16), m.group(5).strip()))
    return out


def locate_address(maps: list[tuple[int, int, int, str]], addr: int) -> str:
    """"libfoo.so+0x1a2b" (offset in the file), "[heap]", "anonymous memory" or "unmapped"."""
    for start, end, off, path in maps:
        if start <= addr < end:
            if not path:
                return "anonymous memory"
            if path.startswith("["):
                return path
            return f"{path.rsplit('/', 1)[-1]}+{off + addr - start:#x}"
    return "unmapped"


def crash_locations(log_text: str, maps_text: str) -> list[str]:
    """For the first "Fatal signal" of the log: where the faulting instruction and the fault address are, as far
    as the lines after it say (pc/rip and fault addr). Empty without such addresses."""
    maps = parse_maps(maps_text)
    lines = log_text.splitlines()
    first = next((i for i, ln in enumerate(lines) if "Fatal signal" in ln), None)
    if first is None or not maps:
        return []
    out: list[str] = []
    for ln in lines[first:first + 40]:
        f = _FAULT.search(ln)
        if f and int(f.group(1), 16) >= 0x1000:  # the null page says nothing about a module
            out.append(f"fault address in {locate_address(maps, int(f.group(1), 16))}")
        for p in _PC.finditer(ln):
            out.append(f"pc in {locate_address(maps, int(p.group(1), 16))}")
    return list(dict.fromkeys(out))[:6]
