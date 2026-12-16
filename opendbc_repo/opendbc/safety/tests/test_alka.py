#!/usr/bin/env python3
"""
ALKA (Always-on Lane Keeping Assist), ported from dragonpilot 0.11.1 onto openpilot 1.0 for VW MQB only.

Lateral control is allowed when controls_allowed, or when all of these hold:
  alka_allowed (set by the safety mode init, VW MQB only)
  ALT_EXP_ALKA in alternative_experience (user toggle)
  lkas_on (follows the existing acc_main_on from TSK_06.TSK_Status, 2..5 = main on)
  vehicle_moving
"""
import unittest

from opendbc.car.structs import CarParams
from opendbc.car.volkswagen.values import VolkswagenSafetyFlags
from opendbc.safety import ALTERNATIVE_EXPERIENCE
from opendbc.safety.tests.libsafety import libsafety_py
from opendbc.safety.tests.common import CANPackerSafety


class TestALKAVolkswagenMQB(unittest.TestCase):
  SAFETY_PARAM = 0

  def setUp(self):
    self.packer = CANPackerSafety("vw_mqb")
    self.safety = libsafety_py.libsafety
    self.safety.set_safety_hooks(CarParams.SafetyModel.volkswagen, self.SAFETY_PARAM)
    self.safety.init_tests()
    self.safety.set_alternative_experience(ALTERNATIVE_EXPERIENCE.ALKA)

  def tearDown(self):
    self.assertFalse(self.safety.safety_redundancy_fault)

  # *** helpers ***
  def _rx(self, msg):
    return self.safety.safety_rx_hook(msg)

  def _tx(self, msg):
    return self.safety.safety_tx_hook(msg)

  def _speed_msg(self, speed):
    values = {"ESP_%s_Radgeschw_02" % s: speed for s in ["HL", "HR", "VL", "VR"]}
    return self.packer.make_can_msg_safety("ESP_19", 0, values)

  def _set_vehicle_moving(self, moving: bool):
    for _ in range(6):
      self._rx(self._speed_msg(10.0 if moving else 0.0))

  def _tsk_status_msg(self, status):
    return self.packer.make_can_msg_safety("TSK_06", 0, {"TSK_Status": status})

  def _torque_driver_msg(self, torque):
    values = {"EPS_Lenkmoment": abs(torque), "EPS_VZ_Lenkmoment": torque < 0}
    return self.packer.make_can_msg_safety("LH_EPS_03", 0, values)

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"HCA_01_LM_Offset": abs(torque), "HCA_01_LM_OffSign": torque < 0, "HCA_01_Sendestatus": steer_req}
    return self.packer.make_can_msg_safety("HCA_01", 0, values)

  def _reset_safety_hooks(self):
    self.safety.set_safety_hooks(self.safety.get_current_safety_mode(), self.safety.get_current_safety_param())

  def _prime_torque(self):
    self.safety.set_desired_torque_last(0)
    self.safety.set_rt_torque_last(0)
    for _ in range(6):
      self._rx(self._torque_driver_msg(0))

  def _alka_ready(self):
    self._rx(self._tsk_status_msg(2))
    self._set_vehicle_moving(True)
    self.safety.set_controls_allowed(False)
    self._prime_torque()

  # *** tests ***
  def test_alka_allowed_for_vw_mqb(self):
    self.assertTrue(self.safety.get_alka_allowed())

  def test_lat_control_allowed_with_forced_state(self):
    # same conditions set directly, independent of CAN parsing
    self.safety.set_controls_allowed(False)
    self.safety.set_lkas_on(True)
    self.safety.set_vehicle_moving(True)
    self.assertTrue(self.safety.get_lat_control_allowed())

  def test_lkas_on_follows_acc_main(self):
    for status in range(8):
      self._rx(self._tsk_status_msg(status))
      expected = status in (2, 3, 4, 5)
      self.assertEqual(expected, self.safety.get_acc_main_on(), f"{status=}")
      self.assertEqual(expected, self.safety.get_lkas_on(), f"{status=}")

  def test_lkas_on_not_tracked_without_flag(self):
    self.safety.set_alternative_experience(ALTERNATIVE_EXPERIENCE.DEFAULT)
    self._rx(self._tsk_status_msg(2))
    self.assertTrue(self.safety.get_acc_main_on())
    self.assertFalse(self.safety.get_lkas_on())

  def test_flag_required_even_if_lkas_on(self):
    # the ALT_EXP_ALKA check in lat_control_allowed() must hold on its own
    self.safety.set_alternative_experience(ALTERNATIVE_EXPERIENCE.DEFAULT)
    self.safety.set_controls_allowed(False)
    self.safety.set_lkas_on(True)
    self.safety.set_vehicle_moving(True)
    self.assertFalse(self.safety.get_lat_control_allowed())

  def test_lat_control_allowed_conditions(self):
    self.safety.set_controls_allowed(False)
    for flag in (ALTERNATIVE_EXPERIENCE.DEFAULT, ALTERNATIVE_EXPERIENCE.ALKA):
      for main in (0, 2):
        for moving in (False, True):
          with self.subTest(flag=flag, main=main, moving=moving):
            self._reset_safety_hooks()
            self.safety.set_alternative_experience(flag)
            self._rx(self._tsk_status_msg(main))
            self._set_vehicle_moving(moving)
            expected = flag == ALTERNATIVE_EXPERIENCE.ALKA and main == 2 and moving
            self.assertEqual(expected, self.safety.get_lat_control_allowed())
            self.assertFalse(self.safety.get_controls_allowed())

  def test_steering_allowed_without_controls_allowed(self):
    self._alka_ready()
    self.assertTrue(self._tx(self._torque_cmd_msg(4)))
    self.assertFalse(self.safety.get_controls_allowed())

  def test_steering_blocked_without_flag(self):
    self.safety.set_alternative_experience(ALTERNATIVE_EXPERIENCE.DEFAULT)
    self._alka_ready()
    self.assertFalse(self._tx(self._torque_cmd_msg(4)))
    self.assertTrue(self._tx(self._torque_cmd_msg(0)))

  def test_steering_blocked_when_acc_main_off(self):
    self._alka_ready()
    self._rx(self._tsk_status_msg(0))
    self._prime_torque()
    self.assertFalse(self._tx(self._torque_cmd_msg(4)))
    self.assertTrue(self._tx(self._torque_cmd_msg(0)))

  def test_steering_blocked_when_stopped(self):
    self._alka_ready()
    self._set_vehicle_moving(False)
    self._prime_torque()
    self.assertFalse(self._tx(self._torque_cmd_msg(4)))
    self.assertTrue(self._tx(self._torque_cmd_msg(0)))

  def test_alka_keeps_torque_limits(self):
    # ALKA only widens *when* steering is allowed, never *how much*
    self._alka_ready()
    self.assertFalse(self._tx(self._torque_cmd_msg(301)))  # above max torque (300)
    self._prime_torque()
    self.assertFalse(self._tx(self._torque_cmd_msg(50)))  # above rate up (4)

  def test_alka_does_not_set_controls_allowed(self):
    self._alka_ready()
    for _ in range(10):
      self._tx(self._torque_cmd_msg(0))
      self._rx(self._tsk_status_msg(2))
    self.assertFalse(self.safety.get_controls_allowed())

  def test_stopped_blocks_with_and_without_blinker(self):
    # TG2391: waiting to turn while stopped. panda doesn't read the blinker; vehicle_moving=false alone blocks ALKA torque
    for left, right in ((0, 0), (1, 0), (0, 1), (1, 1)):
      with self.subTest(left=left, right=right):
        self._alka_ready()
        self._set_vehicle_moving(False)
        self._rx(self.packer.make_can_msg_safety("Blinkmodi_02", 0, {"Comfort_Signal_Left": left, "Comfort_Signal_Right": right}))
        self.assertFalse(self.safety.get_vehicle_moving())
        self.assertFalse(self.safety.get_lat_control_allowed())
        self._prime_torque()
        self.assertFalse(self._tx(self._torque_cmd_msg(4)))
        self.assertTrue(self._tx(self._torque_cmd_msg(0)))

  # *** RX check failures (B review, major 1) ***
  LAG_US = 1000000

  def _ticked_alka_ready(self, stale=-1, age=0):
    # all RX checks valid and fresh (except `stale`, aged `age` us), then one safety tick
    self._alka_ready()
    self.safety.set_timer(2 * self.LAG_US)
    self.safety.set_rx_checks_received(stale, age)
    self.safety.safety_tick()

  def test_rx_checks_valid_keeps_alka(self):
    self._ticked_alka_ready()
    self.assertTrue(self.safety.get_lat_control_allowed())
    self.assertTrue(self._tx(self._torque_cmd_msg(4)))

  def test_rx_lagging_blocks_alka(self):
    for stale in range(self.safety.get_rx_checks_len()):
      for age, allowed in ((self.LAG_US, True), (self.LAG_US + 1, False)):
        with self.subTest(stale=stale, age=age):
          self.safety.set_safety_hooks(self.safety.get_current_safety_mode(), self.SAFETY_PARAM)
          self.safety.set_alternative_experience(ALTERNATIVE_EXPERIENCE.ALKA)
          self._ticked_alka_ready(stale, age)
          self.assertEqual(allowed, self.safety.get_lat_control_allowed())
          self.assertEqual(allowed, self.safety.get_lkas_on())
          self._prime_torque()
          self.assertEqual(allowed, self._tx(self._torque_cmd_msg(4)))
          self.assertTrue(self._tx(self._torque_cmd_msg(0)))

  def test_rx_checks_invalid_gates_alka_alone(self):
    # even if lkas_on were restored, invalid RX checks must still block ALKA until the next valid tick
    self._ticked_alka_ready(stale=0, age=self.LAG_US + 1)
    self.safety.set_lkas_on(True)
    self.safety.set_vehicle_moving(True)
    self.assertFalse(self.safety.get_lat_control_allowed())
    self._prime_torque()
    self.assertFalse(self._tx(self._torque_cmd_msg(4)))

  def test_bad_checksum_blocks_alka(self):
    self._ticked_alka_ready()
    addr, dat, bus = self.packer.make_can_msg("TSK_06", 0, {"TSK_Status": 2})
    bad = bytearray(dat)
    bad[0] ^= 0xFF  # CHECKSUM
    self.assertFalse(self._rx(libsafety_py.make_CANPacket(addr, bus, bytes(bad))))
    self.safety.safety_tick()
    self.assertFalse(self.safety.get_lat_control_allowed())
    self.assertFalse(self.safety.get_lkas_on())
    self._prime_torque()
    self.assertFalse(self._tx(self._torque_cmd_msg(4)))

  def test_wrong_counters_block_alka(self):
    self._ticked_alka_ready()
    for _ in range(10):  # repeated counter, more than MAX_WRONG_COUNTERS
      self._rx(self.packer.make_can_msg_safety("TSK_06", 0, {"TSK_Status": 2, "COUNTER": 3}))
    self.safety.safety_tick()
    self.assertFalse(self.safety.get_lat_control_allowed())
    self.assertFalse(self.safety.get_lkas_on())
    self._prime_torque()
    self.assertFalse(self._tx(self._torque_cmd_msg(4)))

  def test_reset_on_safety_init(self):
    self._rx(self._tsk_status_msg(2))
    self.assertTrue(self.safety.get_lkas_on())
    self._reset_safety_hooks()
    self.assertFalse(self.safety.get_lkas_on())
    self.assertTrue(self.safety.get_alka_allowed())


class TestALKAVolkswagenMQBLong(TestALKAVolkswagenMQB):
  SAFETY_PARAM = VolkswagenSafetyFlags.LONG_CONTROL


class TestALKANotAllowedOtherModes(unittest.TestCase):
  """Only VW MQB enables ALKA in this port; every other mode must keep alka_allowed false."""

  def test_other_modes(self):
    safety = libsafety_py.libsafety
    for mode in CarParams.SafetyModel.schema.enumerants.values():
      if mode == CarParams.SafetyModel.volkswagen:
        continue
      with self.subTest(mode=mode):
        safety.set_safety_hooks(mode, 0)
        safety.set_alternative_experience(ALTERNATIVE_EXPERIENCE.ALKA)
        safety.set_lkas_on(True)
        safety.set_vehicle_moving(True)
        self.assertFalse(safety.get_alka_allowed())
        safety.set_controls_allowed(False)
        self.assertFalse(safety.get_lat_control_allowed())


if __name__ == "__main__":
  unittest.main()
