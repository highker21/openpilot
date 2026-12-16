# dp - one-time param migrations (boss TG2394)
ALWAYS_ON_DM_MIGRATION_KEY = "dp_always_on_dm_v1"


def migrate_always_on_dm(params) -> bool:
  """Turn AlwaysOnDM on once for existing installs (new installs get it from the param default).
  After this runs the user's own setting is respected. Returns True if it changed anything."""
  if params.get_bool(ALWAYS_ON_DM_MIGRATION_KEY):
    return False
  params.put_bool("AlwaysOnDM", True, block=True)
  params.put_bool(ALWAYS_ON_DM_MIGRATION_KEY, True, block=True)
  return True
