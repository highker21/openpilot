"""
dp - turn pause: HUD hint while lateral control is paused for a signalled turn (ported from highker21 8501d7c).

Runs the same TurnPause logic as controlsd on the UI's carState, so the hint tracks what controlsd does up to
message timing. Shown only while openpilot is engaged or ALKA could be steering; after LONG_PAUSE_S paused while
moving it turns into a red warning.
"""
import time

import raylib_nb as rl

from openpilot.selfdrive.controls.lib.alka import alka_enabled
from openpilot.selfdrive.controls.lib.turn_pause import TurnPause, turn_pause_time, turn_signal
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.lib.text_measure import measure_text_cached

FONT_SIZE = 44
PARAMS_INTERVAL_S = 1.
HINT_BG = rl.Color(0, 0, 0, 166)
HINT_TEXT = rl.Color(255, 200, 0, 255)
WARN_BG = rl.Color(201, 34, 49, 230)


class TurnPauseHud:
  def __init__(self):
    self._tp = TurnPause()
    self._enabled = False
    self._params_read = -1e9

  def _paused(self) -> bool:
    wall = time.monotonic()  # only throttles the param read
    if wall - self._params_read > PARAMS_INTERVAL_S:
      self._params_read = wall
      self._enabled = ui_state.params.get_bool("dp_lat_turn_pause")
    if not ui_state.received_since_started("carState"):
      self._tp.reset()
      return False
    sm = ui_state.sm
    cs = sm['carState']
    paused = self._tp.update(self._enabled, turn_signal(cs.leftBlinker, cs.rightBlinker), cs.vEgo, cs.steeringAngleDeg, turn_pause_time(sm))
    alka_on = ui_state.CP is not None and alka_enabled(ui_state.CP) and cs.cruiseState.available
    return paused and (sm['selfdriveState'].enabled or alka_on)

  def render(self, rect: rl.Rectangle, font: rl.Font) -> None:
    if not self._paused():
      return
    long_pause = self._tp.long_pause()
    text = tr("STEER ASSIST PAUSED") if long_pause else tr("TURN PAUSE")
    size = measure_text_cached(font, text, FONT_SIZE)
    x = rect.x + rect.width / 2 - size.x / 2
    y = rect.y + 330
    rl.draw_rectangle_rounded(rl.Rectangle(x - 24, y - 8, size.x + 48, size.y + 16), 0.35, 10, WARN_BG if long_pause else HINT_BG)
    rl.draw_text_ex(font, text, rl.Vector2(x, y), FONT_SIZE, 0, rl.WHITE if long_pause else HINT_TEXT)
