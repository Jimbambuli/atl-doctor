# SPDX-License-Identifier: GPL-3.0-or-later
from atl_doctor.findings import Klass
from atl_doctor.sources.native import native_findings

LOG = """\
E/linker  ( 1234): dlopen failed: library "libfoo.so" not found
java.lang.UnsatisfiedLinkError: dlopen failed: library "libfoo.so" not found
libbar.so: cannot open shared object file: No such file or directory
CANNOT LINK EXECUTABLE: cannot locate symbol "AAssetManager_open" referenced by "libgame.so"
symbol lookup error: /x/libgame.so: undefined symbol: ANativeWindow_lock
W/EGL     ( 1234): eglCreateWindowSurface failed: EGL_BAD_NATIVE_WINDOW
E/AAudio  ( 1234): AAudioStream_requestStart() returned AAUDIO_ERROR_INTERNAL
ALSA lib pcm.c:2722:(snd_pcm_open_noupdate) Unknown PCM default
I/Other: everything fine
"""


def _by_key(fs):
    return {f.key: f for f in fs}


def test_native_findings_kinds_and_counts():
    fs = _by_key(native_findings(LOG, "atl"))
    assert fs["dlopen:libfoo.so"].total_count == 2 and fs["dlopen:libfoo.so"].klass == Klass.MISSING
    assert "dlopen:libbar.so" in fs
    assert "symbol:AAssetManager_open" in fs and "symbol:ANativeWindow_lock" in fs
    assert "egl:EGL_BAD_NATIVE_WINDOW" in fs
    assert "audio:AAudio" in fs and "audio:ALSA" in fs
    assert all(f.kind == "native" for f in fs.values()) and len(fs) == 7


def test_native_findings_nothing_in_a_clean_log():
    assert native_findings("I/Other: everything fine\nE/Foo: some error\n", "atl") == []


def test_native_findings_side_and_example_line():
    f = native_findings('dlopen failed: library "libfoo.so" not found\n', "android")[0]
    assert f.occurrences[0].side == "android"
    assert "libfoo.so" in f.details["line"]


MAPS = """\
7f0000001000-7f0000005000 r-xp 00000000 08:01 11 /usr/lib/libfoo.so
7f0000005000-7f0000006000 r--p 00004000 08:01 11 /usr/lib/libfoo.so
7f1000000000-7f1000100000 rw-p 00000000 00:00 0
55d000000000-55d000100000 rw-p 00000000 00:00 0 [heap]
"""


def test_locate_address():
    from atl_doctor.sources.native import locate_address, parse_maps
    m = parse_maps(MAPS)
    assert locate_address(m, 0x7f0000002345) == "libfoo.so+0x1345"
    assert locate_address(m, 0x7f0000005010) == "libfoo.so+0x4010"
    assert locate_address(m, 0x7f1000000010) == "anonymous memory"
    assert locate_address(m, 0x55d000000010) == "[heap]"
    assert locate_address(m, 0x10) == "unmapped"


def test_crash_locations_from_log_after_fatal_signal():
    from atl_doctor.sources.native import crash_locations
    log = ("noise pc 00007f0000002345\\n" * 0 + "Fatal signal 11 (SIGSEGV), code 1 (SEGV_MAPERR), fault addr 0x7f1000000010\\n"
           "  #00 pc 00007f0000002345  /usr/lib/libfoo.so\\n  rip 0x7f0000002345\\n").replace("\\n", "\n")
    assert crash_locations(log, MAPS) == ["fault address in anonymous memory", "pc in libfoo.so+0x1345"]
    assert crash_locations("pc 00007f0000002345\n", MAPS) == []  # nothing before a fatal signal counts
    assert crash_locations(log, "") == []


def test_capture_crash_site_uses_the_maps_dump(tmp_path):
    import shutil
    from atl_doctor.capture import MAPS_CRASH, Capture
    from pathlib import Path
    d = tmp_path / "c"
    shutil.copytree(Path(__file__).parent / "data/capture-atl", d)
    (d / "atl.log").write_text("Fatal signal 11 (SIGSEGV), code 1 (SEGV_MAPERR), fault addr 0x8\n  #00 pc 00007f0000002345\n")
    (d / MAPS_CRASH).write_text(MAPS)
    from atl_doctor.sources import load_capture_findings
    _, fs = load_capture_findings(Capture.open(d), None, set())
    f = next(f for f in fs if f.id == "crash:signal:SIGSEGV")
    assert f.details["native_site"] == ["pc in libfoo.so+0x1345"]
    assert "pc in libfoo.so+0x1345" in f.details["site"]


def test_fatal_signal_is_found_in_new_log_bytes(tmp_path):
    from atl_doctor.record_atl import _fatal_in_log
    p = tmp_path / "atl.log"
    p.write_text("hello\n")
    pos, seen = _fatal_in_log(p, 0)
    assert not seen
    p.write_text("hello\nFatal signal 11 (SIGSEGV)\n")
    assert _fatal_in_log(p, pos)[1] and not _fatal_in_log(p, p.stat().st_size)[1]
