# dp - ALKA: tests the real helpers used by card/controlsd/selfdrived (not a copy of the logic)
import itertools

from openpilot.common.test import OpenpilotTestCase

from openpilot.cereal import log

EventName = log.OnroadEvent.EventName
from opendbc.car.structs import car
from opendbc.safety import ALTERNATIVE_EXPERIENCE
from openpilot.selfdrive.controls.lib.alka import alka_active, alka_blocked_by_events, alka_enabled, alka_supported
from openpilot.selfdrive.selfdrived.events import Events, ET, EVENTS
from openpilot.selfdrive.selfdrived.state import StateMachine

GearShifter = car.CarState.GearShifter
CAL = log.ExtrinsicsCalibration.Status


def make_cs(available=True, gear=GearShifter.drive, seatbelt_unlatched=False, door_open=False):
  return car.CarState(cruiseState={"available": available}, gearShifter=gear,
                      seatbeltUnlatched=seatbelt_unlatched, doorOpen=door_open)


def make_cp(safety_model, alt_exp=0):
  return car.CarParams(safetyConfigs=[car.CarParams.SafetyConfig(safetyModel=safety_model)], alternativeExperience=alt_exp)


class TestALKAHelpers(OpenpilotTestCase):
  def test_flag_value_matches_panda(self):
    # must match ALT_EXP_ALKA in opendbc/safety/declarations.h
    assert ALTERNATIVE_EXPERIENCE.ALKA == 1024

  def test_supported_only_vw_mqb(self):
    for model in car.CarParams.SafetyModel.schema.enumerants.values():
      assert alka_supported(make_cp(model)) == (model == car.CarParams.SafetyModel.volkswagen), model
    assert not alka_supported(car.CarParams())

  def test_enabled_from_alternative_experience(self):
    vw = car.CarParams.SafetyModel.volkswagen
    assert alka_enabled(make_cp(vw, ALTERNATIVE_EXPERIENCE.ALKA))
    assert not alka_enabled(make_cp(vw, 0))
    assert not alka_enabled(make_cp(vw, ALTERNATIVE_EXPERIENCE.ALLOW_AEB))

  def test_active_truth_table(self):
    gears = (GearShifter.drive, GearShifter.park, GearShifter.neutral, GearShifter.reverse, GearShifter.sport)
    cals = (CAL.calibrated, CAL.uncalibrated, CAL.recalibrating, CAL.invalid)
    for enabled, available, gear, cal, belt, door in itertools.product((True, False), (True, False), gears, cals, (False, True), (False, True)):
      expected = (enabled and available and gear in (GearShifter.drive, GearShifter.sport) and cal == CAL.calibrated
                  and not belt and not door)
      got = alka_active(enabled, make_cs(available, gear, belt, door), cal, [])
      assert got == expected, (enabled, available, gear, cal, belt, door)


def events_msg(*names):
  events = Events()
  for name in names:
    events.add(name)
  return events.to_msg()


class TestALKAEvents(OpenpilotTestCase):
  # B review, medium 3: disengage-level events stop ALKA, noEntry-only events don't
  def test_every_event(self):
    for name, alerts in EVENTS.items():
      blocking = ET.SOFT_DISABLE in alerts or ET.IMMEDIATE_DISABLE in alerts
      assert alka_blocked_by_events(events_msg(name)) == blocking, name
      assert alka_active(True, make_cs(), CAL.calibrated, events_msg(name)) == (not blocking), name

  def test_examples(self):
    assert not alka_blocked_by_events([])
    assert not alka_blocked_by_events(events_msg(EventName.pedalPressed))  # noEntry + userDisable only
    assert alka_blocked_by_events(events_msg(EventName.pedalPressed, EventName.controlsMismatch))
    # in openpilot 1.0 the last DM level is a permanent alert only, so it does not stop ALKA (documented, not changed here)
    assert not alka_blocked_by_events(events_msg(EventName.driverUnresponsive3))
    assert not alka_blocked_by_events(events_msg(EventName.driverDistracted3))

  def test_some_events_block(self):
    assert any(ET.SOFT_DISABLE in a for a in EVENTS.values())
    assert any(ET.IMMEDIATE_DISABLE in a for a in EVENTS.values())


class TestALKAStateMachine(OpenpilotTestCase):
  def test_warnings_only_with_alka(self):
    for alka in (False, True):
      sm = StateMachine(alka=alka)
      sm.update(Events())
      assert (ET.WARNING in sm.current_alert_types) == alka
