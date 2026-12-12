"""r2_bitrate.py: the picture's bitrate from what the headset reports back. No GStreamer.   pytest -q"""

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("r2_bitrate", Path(__file__).parents[1] / "scripts" / "r2_bitrate.py")
rb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rb)


def run(adapt, seconds, lost=0.0, rtt=0.03, t0=0.0):
    t = t0
    for _ in range(int(seconds)):
        t += 1.0
        adapt.update(t, lost, rtt)
    return t


def test_a_clean_link_climbs_to_the_most_and_stays():
    a = rb.BitrateAdapt(4000, 1500, 12000)
    run(a, 10)
    assert a.rate == pytest.approx(4000 * 1.08 ** 10, rel=0.01)
    run(a, 60, t0=10)
    assert a.rate == 12000


def test_heavy_loss_cuts_at_once_and_holds_before_climbing_again():
    a = rb.BitrateAdapt(10000, 1500, 12000)
    a.update(1.0, 0.0, 0.03)
    assert a.update(2.0, 0.30, 0.03) == pytest.approx(10000 * 1.08 * 0.85)
    low = a.rate
    run(a, 2, t0=2.0)                                  # clean again, but within the 3 s hold
    assert a.rate == low
    run(a, 3, t0=4.0)
    assert a.rate > low


def test_some_loss_holds_the_rate():
    a = rb.BitrateAdapt(6000, 1500, 12000)
    run(a, 10, lost=0.05)
    assert a.rate == 6000


def test_a_growing_round_trip_steps_down_before_anything_is_lost():
    a = rb.BitrateAdapt(8000, 1500, 12000)
    run(a, 5, rtt=0.03)
    before = a.rate
    a.update(6.0, 0.0, 0.10)
    assert a.update(7.0, 0.0, 0.20) == pytest.approx(before * 0.85, rel=0.1)


def test_a_round_trip_that_stays_high_is_not_cut_again_and_again():
    a = rb.BitrateAdapt(8000, 1500, 12000)
    run(a, 5, rtt=0.03)
    a.update(6.0, 0.0, 0.20)                          # stepped down once
    after = a.rate
    run(a, 10, rtt=0.20, t0=6.0)                       # high but no longer growing: climbs again after the hold
    assert a.rate > after


def test_never_below_the_least_nor_above_the_most():
    a = rb.BitrateAdapt(3000, 1500, 12000)
    run(a, 20, lost=0.9)
    assert a.rate == 1500
    assert rb.BitrateAdapt(50000, 1500, 12000).rate == 12000


def test_small_changes_are_not_passed_on():
    a = rb.BitrateAdapt(6000, 1500, 12000)
    assert a.update(1.0, 0.0, 0.03) is not None        # + 8 %
    assert a.update(1.2, 0.0, 0.03) is None            # 0.2 s: + 1.5 %, too small to tell the encoder


def test_the_link_report_counts_a_receiver_report_only_once():
    r = rb.LinkReport()
    assert r.read(0.2, 100, None, None, 0.03) == (None, 0.03)       # first report: nothing to compare with
    assert r.read(0.2, 200, None, None, 0.03)[0] == 0.2
    assert r.read(0.2, 200, None, None, 0.03)[0] is None             # the same report again


def test_the_link_report_takes_nacks_against_packets_sent():
    r = rb.LinkReport()
    r.read(0.0, 1, 10, 1000, 0.03)
    lost, _ = r.read(0.0, 2, 60, 2000, 0.03)                         # 50 asked for again out of 1000 sent
    assert lost == pytest.approx(0.05)
