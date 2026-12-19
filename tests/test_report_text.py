# SPDX-License-Identifier: GPL-3.0-or-later
from atl_doctor.findings import Finding, Klass, Occurrence
from atl_doctor.report import Report, render_text


def test_fix_first_excludes_other():
    r = Report("log", {}, [], ["p"], [Finding("stublog", "a:b", Klass.OTHER, "x"),
                                      Finding("missing", "a#b", Klass.MISSING, "y")])
    txt = render_text(r)
    fix = txt.split("Fix first")[1].split("\n\n")[0]
    assert "y" in fix and "  x  " not in fix


def test_empty_sections_omitted_and_order():
    r = Report("log", {}, [], ["p"], [Finding("crash", "signal:SIGSEGV", Klass.CRASH, "c")])
    txt = render_text(r)
    assert "Memory growth" not in txt and txt.index("Environment") < txt.index("Fix first") < txt.index("Crashes")


def test_exception_sides():
    e = Finding("exc", "k", Klass.EXC_ATL_ONLY, "boom", occurrences=[Occurrence("p", 0, "android")])
    assert "only Android" in render_text(Report("record", {}, [], ["p"], [e]))


def test_run_summary_says_how_the_run_ended():
    from atl_doctor.findings import Finding, Klass
    from atl_doctor.report import Report, render_text, run_summary

    sig = Finding("crash", "signal:SIGSEGV", Klass.CRASH, "fatal signal SIGSEGV")
    d = run_summary([sig], 139, "SIGSEGV", True, 0)
    assert d == {"outcome": "crashed (fatal signal SIGSEGV)", "first_crash_finding": "fatal signal SIGSEGV", "frames": 0}
    assert run_summary([], 0, None, True, 12)["outcome"] == "ran to the end of the recording"
    assert run_summary([], 3, None, True, None)["outcome"] == "ended with exit status 3"
    assert run_summary([], None, None, False, None)["outcome"] == "recording interrupted"
    text = render_text(Report("record", {}, [], [], [sig], {"run": d}))
    assert text.startswith("Run\n  outcome: crashed (fatal signal SIGSEGV)\n")
    assert "frames drawn: 0 (the app never drew)" in text
