# Probe 4500 (temporary, deleted after use): the cases, sourced by the
# workflow after it defines run_case <name> <limit> <saved_pro> <record_secs> <shots>.
# Extra knobs come from the environment of each call.
side=$1
if [ -z "${PROBE_ONLY_LOWDISK:-}" ]; then
PROBE_SERVER_UPGRADED=0 run_case free 20 0 45 1.5,12,18.5,25
PROBE_SERVER_UPGRADED=0 PROBE_PLAN_CHECKED_AGO=60 run_case stale 20 1 40 1.5,25
PROBE_SERVER_UPGRADED=0 PROBE_FLIP_AT=3 run_case elsewhere 20 0 35 4,25
PROBE_SERVER_UPGRADED=0 PROBE_FLIP_AT=3 PROBE_ORGS_DELAY_MS=17000 PROBE_APP_ENV=CAP_GPUI_AUTO_SETTINGS=license run_case elsewhere_slow 20 0 35 4,25
PROBE_SERVER_UPGRADED=0 PROBE_FLIP_AT=8 PROBE_CLICK_AT=8.5 PROBE_APP_ENV=CAP_GPUI_AUTO_SETTINGS=license run_case click 20 0 35 7,12,25
PROBE_SERVER_UPGRADED=0 PROBE_SWITCH_AT=2 run_case switch 20 0 40 4,25
PROBE_SERVER_UPGRADED=0 PROBE_SWITCH_AT=2 PROBE_SWITCH_SAME_USER=1 run_case resign 20 0 40 4,25
run_case nolimit 0 1 35 3,25
PROBE_MODE=studio run_case studio 0 1 25 3
if [ "$side" != base ]; then
	PROBE_PLAN_RACE=1 PROBE_APP_ENV=CAP_GPUI_AUTO_SETTINGS=license run_case race 20 0 35 4,25
	PROBE_PLAN_RACE=1 PROBE_APP_ENV=CAP_GPUI_AUTO_SETTINGS=license run_case race2 20 0 35 4,25
	PROBE_SERVER_UPGRADED=0 PROBE_APP_ENV=CAP_PROBE_FAIL_FIRST_STOP=1 run_case failstop 20 0 50 21,25
fi
fi
if [ -n "${LOWDISK_DIR:-}" ]; then
	PROBE_SERVER_UPGRADED=0 PROBE_FILL_AT=17 SANDBOX_DIR="$LOWDISK_DIR/a" run_case lowdisk 20 0 45 25
	PROBE_FILL_AT=8 SANDBOX_DIR="$LOWDISK_DIR/b" run_case lowdisk_nolimit 0 1 45 25
fi
