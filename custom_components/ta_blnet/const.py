"""Constants."""
DOMAIN = "ta_blnet"
CONF_FAST = "fast_interval"  # seconds
CONF_SLOW = "slow_interval"  # minutes
DEFAULT_FAST = 60
DEFAULT_SLOW = 30
# Page groups without catalog entities (dedicated entities exist, or pure duplicates / menus).
SKIP_GROUPS = {"inputs", "outputs", "menu", "monitor", "overview"}
# Selects / text sensors that are enabled by default (everything else is opt-in).
SELECT_GROUPS = {"function", "time_program", "clock"}
TEXT_GROUPS = {"function", "clock", "version"}
