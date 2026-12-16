# dp - ALKA (Always-on Lane Keeping Assist), ported from dragonpilot 0.11.1 for VW MQB only.
# Lateral control runs whenever ACC main is on, without cruise being engaged.
# The panda safety layer enforces the same gate (lat_control_allowed() in opendbc/safety/lateral.h).
from openpilot.cereal import log
from opendbc.car.structs import car
from opendbc.safety import ALTERNATIVE_EXPERIENCE

GearShifter = car.CarState.GearShifter
ALKA_BLOCKED_GEARS = (GearShifter.park, GearShifter.neutral, GearShifter.reverse)

# only these safety models set alka_allowed in panda
ALKA_SAFETY_MODELS = (car.CarParams.SafetyModel.volkswagen,)


def alka_supported(CP) -> bool:
  return len(CP.safetyConfigs) > 0 and CP.safetyConfigs[-1].safetyModel in ALKA_SAFETY_MODELS


def alka_enabled(CP) -> bool:
  return bool(CP.alternativeExperience & ALTERNATIVE_EXPERIENCE.ALKA)


def alka_blocked_by_events(onroad_events) -> bool:
  # any event that would disengage openpilot (soft or immediate) also stops ALKA; noEntry-only events (e.g. pedal pressed) don't
  return any(e.softDisable or e.immediateDisable for e in onroad_events)


def alka_active(enabled: bool, CS, cal_status, onroad_events) -> bool:
  # lkas_on mirrors panda: VW MQB cruiseState.available is TSK_06.TSK_Status in (2, 3, 4, 5), same as panda's acc_main_on
  return (enabled and CS.cruiseState.available and CS.gearShifter not in ALKA_BLOCKED_GEARS and
          cal_status == log.ExtrinsicsCalibration.Status.calibrated and not CS.seatbeltUnlatched and not CS.doorOpen and
          not alka_blocked_by_events(onroad_events))


def lat_active(selfdrive_active: bool, alka_is_active: bool, CS, CP, turn_paused: bool = False) -> bool:
  # same as openpilot 1.0 controlsd, plus ALKA and turn pause; standstill always blocks (VW has no steerAtStandstill)
  standstill = abs(CS.vEgo) <= max(CP.minSteerSpeed, 0.3) or CS.standstill
  return ((selfdrive_active or alka_is_active) and not CS.steerFaultTemporary and not CS.steerFaultPermanent and
          (not standstill or CP.steerAtStandstill) and not turn_paused)
