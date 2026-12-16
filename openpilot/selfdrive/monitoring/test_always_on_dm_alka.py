# dp - TG2394: driver monitoring always on; with only ALKA steering (openpilot not engaged) DM still runs and escalates
from openpilot.common.params import Params
from openpilot.common.realtime import DT_DMON
from openpilot.common.test import OpenpilotTestCase
from openpilot.cereal import log
from openpilot.selfdrive.monitoring.policy import DriverMonitoring
from openpilot.selfdrive.monitoring.test_monitoring import msg_DISTRACTED, msg_NO_FACE_DETECTED
from openpilot.system.manager.dp_migrations import migrate_always_on_dm, ALWAYS_ON_DM_MIGRATION_KEY

AlertLevel = log.DriverMonitoringState.AlertLevel
SECONDS = 120


def run(always_on, msg, engaged=False):
  DM = DriverMonitoring(always_on=always_on)
  levels = []
  for _ in range(int(SECONDS / DT_DMON)):
    DM._update_states(msg, [0, 0, 0], 0, engaged, False)
    DM._update_events(False, engaged, False, False)
    levels.append(DM.alert_level)
  return levels, DM


class TestAlwaysOnDMWithALKA(OpenpilotTestCase):
  def test_always_on_escalates_when_not_engaged(self):
    for msg in (msg_DISTRACTED, msg_NO_FACE_DETECTED):
      levels, DM = run(True, msg)
      assert AlertLevel.one in levels and AlertLevel.two in levels
      # 1.0 behaviour: not engaged -> stops at orange (always_on_exemption), red only while engaged
      assert max(levels) == AlertLevel.two
      assert DM.get_state_packet().driverMonitoringState.alwaysOnLockout

  def test_off_does_nothing_when_not_engaged(self):
    for msg in (msg_DISTRACTED, msg_NO_FACE_DETECTED):
      levels, _ = run(False, msg)
      assert set(levels) == {AlertLevel.none}

  def test_engaged_reaches_red(self):
    levels, _ = run(True, msg_DISTRACTED, engaged=True)
    assert max(levels) == AlertLevel.three


class TestAlwaysOnDMDefault(OpenpilotTestCase):
  def test_default_is_on(self):
    params = Params()
    assert params.get_default_value("AlwaysOnDM") is True
    # what manager_init does for an unset param on a new install
    params.remove("AlwaysOnDM")
    params.put("AlwaysOnDM", params.get_default_value("AlwaysOnDM"), block=True)
    assert params.get_bool("AlwaysOnDM")

  def test_migration_turns_on_existing_install_once(self):
    params = Params()
    params.put_bool("AlwaysOnDM", False, block=True)  # existing install, off
    params.remove(ALWAYS_ON_DM_MIGRATION_KEY)
    assert migrate_always_on_dm(params)
    assert params.get_bool("AlwaysOnDM")
    # user turns it off afterwards: respected
    params.put_bool("AlwaysOnDM", False, block=True)
    assert not migrate_always_on_dm(params)
    assert not params.get_bool("AlwaysOnDM")
