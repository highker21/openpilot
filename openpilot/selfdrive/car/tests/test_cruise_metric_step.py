# dp: metric set-speed steps (short press ±5, long press ±10, aligned to multiples); imperial unchanged
from openpilot.common.test import OpenpilotTestCase
from opendbc.car.structs import car
from openpilot.selfdrive.car.cruise import VCruiseHelper, CRUISE_LONG_PRESS, IMPERIAL_INCREMENT

ButtonEvent = car.CarState.ButtonEvent
ButtonType = car.CarState.ButtonEvent.Type


class TestCruiseMetricStep(OpenpilotTestCase):
  def setup_method(self):
    self.helper = VCruiseHelper(car.CarParams(pcmCruise=False))

  def _cs(self, events=()):
    CS = car.CarState(cruiseState={"available": True})
    CS.buttonEvents = list(events)
    return CS

  def _short_press(self, btn, is_metric):
    self.helper.update_v_cruise(self._cs([ButtonEvent(type=btn, pressed=True)]), enabled=True, is_metric=is_metric)
    self.helper.update_v_cruise(self._cs([ButtonEvent(type=btn, pressed=False)]), enabled=True, is_metric=is_metric)

  def _hold(self, btn, is_metric, frames):
    self.helper.update_v_cruise(self._cs([ButtonEvent(type=btn, pressed=True)]), enabled=True, is_metric=is_metric)
    for _ in range(frames):
      self.helper.update_v_cruise(self._cs(), enabled=True, is_metric=is_metric)

  def _set(self, kph):
    self.helper.v_cruise_kph = float(kph)

  def test_metric_short_press(self):
    cases = [
      (ButtonType.accelCruise, 60, 65),
      (ButtonType.accelCruise, 63, 65),  # aligns up to the next multiple of 5
      (ButtonType.decelCruise, 65, 60),
      (ButtonType.decelCruise, 63, 60),  # aligns down
    ]
    for btn, start, expected in cases:
      self._set(start)
      self._short_press(btn, is_metric=True)
      assert self.helper.v_cruise_kph == expected, (btn, start, self.helper.v_cruise_kph)

  def test_metric_long_press(self):
    cases = [
      (ButtonType.accelCruise, 60, 70),
      (ButtonType.accelCruise, 63, 70),  # aligns up to the next multiple of 10
      (ButtonType.decelCruise, 70, 60),
      (ButtonType.decelCruise, 67, 60),  # aligns down
    ]
    for btn, start, expected in cases:
      self._set(start)
      self._hold(btn, is_metric=True, frames=CRUISE_LONG_PRESS)
      assert self.helper.v_cruise_kph == expected, (btn, start, self.helper.v_cruise_kph)
      # release after a long press doesn't add another short-press step
      self.helper.update_v_cruise(self._cs([ButtonEvent(type=btn, pressed=False)]), enabled=True, is_metric=True)
      assert self.helper.v_cruise_kph == expected

  def test_imperial_unchanged(self):
    self._set(80.0)
    self._short_press(ButtonType.accelCruise, is_metric=False)
    assert round(self.helper.v_cruise_kph, 1) == round(80.0 + IMPERIAL_INCREMENT, 1)
