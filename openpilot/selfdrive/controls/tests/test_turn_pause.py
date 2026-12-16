# dp - turn pause tests (ported from highker21 8501d7c test_turn_pause.py, threshold now TURN_PAUSE_SPEED_KPH=30)
from openpilot.common.constants import CV
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.lib.turn_pause import (TurnPause, turn_pause_time, turn_speed_ms, turn_signal, LONG_PAUSE_S, TURN_PAUSE_SPEED_KPH,
                                                         RESUME_STRAIGHT_S, FAST_RESUME_STRAIGHT_S)

KPH = CV.KPH_TO_MS


def run(tp, steps, enabled=True):
  """steps: list of (t, blinker, v_kph, angle_deg); returns paused state after each step."""
  return [tp.update(enabled, b, v * KPH, a, t) for t, b, v, a in steps]


class TestTurnPause(OpenpilotTestCase):
  # *** ported ***
  def test_blinker_below_turn_speed_pauses(self):
    assert run(TurnPause(), [(0., True, 20, 0)]) == [True]

  def test_blinker_above_turn_speed_does_not_pause(self):
    assert run(TurnPause(), [(0., True, 60, 0)]) == [False]

  def test_no_blinker_never_pauses_even_at_full_lock(self):
    assert run(TurnPause(), [(0., False, 15, 300), (1., False, 15, 450)]) == [False, False]

  def test_disabled_never_pauses(self):
    assert run(TurnPause(), [(0., True, 10, 90)], enabled=False) == [False]

  def test_blinker_off_but_wheel_still_turned_stays_paused(self):
    steps = [(0., True, 15, 0), (1., True, 15, 200), (2., False, 15, 30), (3., False, 15, 30)]
    assert run(TurnPause(), steps) == [True, True, True, True]

  def test_resumes_after_straight_for_half_second(self):
    steps = [(0., True, 15, 200), (1., False, 18, 5), (1.3, False, 20, 5), (1.5, False, 22, 5)]
    assert run(TurnPause(), steps) == [True, True, True, False]

  def test_straight_timer_restarts_if_wheel_moves(self):
    steps = [(0., True, 15, 200), (1., False, 18, 5), (1.4, False, 18, 15), (1.6, False, 18, 5), (2.0, False, 18, 5),
             (2.1, False, 18, 5)]
    assert run(TurnPause(), steps) == [True, True, True, True, True, False]

  def test_stays_paused_when_speeding_up_with_wheel_turned(self):
    # pulling out onto a main road: above turn speed but still turning -> keep paused
    steps = [(0., True, 15, 0), (1., True, 40, 60), (2., True, 50, 45)]
    assert run(TurnPause(), steps) == [True, True, True]

  def test_blinker_left_on_resumes_when_clearly_past_turn_speed_and_straight(self):
    fast = TURN_PAUSE_SPEED_KPH + 10 + 5  # above turn speed + 10 km/h margin
    steps = [(0., True, 15, 90), (5., True, fast, 3), (6., True, fast, 3), (7.0, True, fast, 3), (7.1, True, fast, 3)]
    assert run(TurnPause(), steps) == [True, True, True, False, False]

  def test_blinker_left_on_within_margin_stays_paused(self):
    # within the +10 km/h margin the fast path does not apply
    steps = [(0., True, 15, 90), (1., True, TURN_PAUSE_SPEED_KPH + 6, 3), (5., True, TURN_PAUSE_SPEED_KPH + 6, 3)]
    assert run(TurnPause(), steps) == [True, True, True]

  def test_long_pause_counts_only_moving_time(self):
    tp = TurnPause()
    t = 0.
    # 60 s waiting at the junction with the blinker on: no warning
    while t <= 60.:
      tp.update(True, True, 0., 0., t)
      t += 0.1
    assert tp.paused and not tp.long_pause()
    # then creeping/turning with the wheel turned for LONG_PAUSE_S + 1 s
    end = t + LONG_PAUSE_S + 1
    while t <= end:
      tp.update(True, True, 15 * KPH, 90., t)
      t += 0.1
    assert tp.long_pause()

  def test_long_pause_clears_on_resume(self):
    tp = TurnPause()
    t = 0.
    while t <= LONG_PAUSE_S + 2:
      tp.update(True, True, 15 * KPH, 90., t)
      t += 0.1
    assert tp.long_pause()
    for _ in range(10):
      tp.update(True, False, 20 * KPH, 0., t)
      t += 0.1
    assert not tp.paused and not tp.long_pause()

  def test_disable_while_paused_resets(self):
    tp = TurnPause()
    assert run(tp, [(0., True, 10, 90)]) == [True]
    assert run(tp, [(1., True, 10, 90)], enabled=False) == [False]
    assert not tp.paused

  # *** new (TG2391) ***
  def test_threshold_is_30_kph(self):
    assert TURN_PAUSE_SPEED_KPH == 30
    assert abs(turn_speed_ms() * CV.MS_TO_KPH - 30.) < 1e-6

  def test_threshold_both_sides(self):
    assert run(TurnPause(), [(0., True, 29.9, 0)]) == [True]
    assert run(TurnPause(), [(0., True, 30.1, 0)]) == [False]

  def test_single_side_vs_hazards(self):
    assert turn_signal(True, False) and turn_signal(False, True)
    assert not turn_signal(True, True) and not turn_signal(False, False)
    for left, right, expected in ((True, False, True), (False, True, True), (True, True, False), (False, False, False)):
      assert TurnPause().update(True, turn_signal(left, right), 10 * KPH, 0., 0.) == expected, (left, right)

  def test_lane_change_at_speed_never_pauses(self):
    # signalling above 30 km/h (lane change) for a long time never pauses
    tp = TurnPause()
    t = 0.
    while t <= 10.:
      assert not tp.update(True, True, 60 * KPH, 5., t)
      t += 0.1

  def test_resume_requires_blinker_off_and_straight(self):
    # blinker off but wheel turned: stays paused; blinker on and wheel straight (slow): stays paused
    assert run(TurnPause(), [(0., True, 15, 90), (1., False, 15, 45), (2., False, 15, 45)]) == [True, True, True]
    assert run(TurnPause(), [(0., True, 15, 90), (1., True, 15, 0), (2., True, 15, 0)]) == [True, True, True]
    # blinker off and straight, just under / at RESUME_STRAIGHT_S
    t0 = 1.
    assert run(TurnPause(), [(0., True, 15, 90), (t0, False, 15, 0), (t0 + RESUME_STRAIGHT_S - 0.01, False, 15, 0)]) == [True, True, True]
    assert run(TurnPause(), [(0., True, 15, 90), (t0, False, 15, 0), (t0 + RESUME_STRAIGHT_S, False, 15, 0)]) == [True, True, False]

  def test_fast_resume_timing(self):
    fast = TURN_PAUSE_SPEED_KPH + 10 + 1
    t0 = 1.
    steps = [(0., True, 15, 90), (t0, True, fast, 0), (t0 + FAST_RESUME_STRAIGHT_S - 0.01, True, fast, 0)]
    assert run(TurnPause(), steps) == [True, True, True]
    steps = [(0., True, 15, 90), (t0, True, fast, 0), (t0 + FAST_RESUME_STRAIGHT_S, True, fast, 0)]
    assert run(TurnPause(), steps) == [True, True, False]

  # *** deterministic time (B review v3) ***
  def test_time_comes_from_carstate_log_mono_time(self):
    class FakeSM:
      logMonoTime = {'carState': 12_345_678_901}
    assert abs(turn_pause_time(FakeSM()) - 12.345678901) < 1e-9

  def test_same_inputs_same_result(self):
    # the same timestamped sequence always gives the same pause trace (no wall clock involved)
    steps = [(i * 0.01, i < 300, 15. if i < 500 else 45., 90. if i < 400 else 0.) for i in range(800)]
    a = run(TurnPause(), steps)
    b = run(TurnPause(), steps)
    assert a == b and True in a and a[-1] is False

