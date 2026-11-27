"""Probe 4500 round h (afbf6a78a7): add the same-second plan race, a second
account and an injectable unconfirmed stop. argv[1] = repo root."""
import pathlib, sys

root = pathlib.Path(sys.argv[1]) / "apps/desktop-gpui/src"
what = sys.argv[2]


def edit(rel, pairs):
    p = root / rel
    s = p.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (rel, a)
        s = s.replace(a, b)
    p.write_text(s)


if what == "tests": edit("upload/verify_tests.rs", [
    ('''pub(super) const OWNER: &str = "verify-owner";''',
     '''pub(super) const OWNER: &str = "verify-owner";
pub(super) const PROBE_ALT_KEY: &str = "probe-alt-key";
pub(super) static PROBE_PLAN_RACE: AtomicBool = AtomicBool::new(false);
static PROBE_PLAN_SEQ: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
pub(super) static PROBE_RACE_ANSWERED: std::sync::Mutex<Vec<(u64, std::time::Instant, i64, bool)>> =
    std::sync::Mutex::new(Vec::new());
pub(super) static PROBE_ALT_HITS: std::sync::Mutex<Vec<(std::time::Instant, String)>> =
    std::sync::Mutex::new(Vec::new());
fn probe_race_answered(index: u64) -> Option<std::time::Instant> {
    PROBE_RACE_ANSWERED
        .lock()
        .unwrap()
        .iter()
        .find(|(i, ..)| *i == index)
        .map(|(_, at, ..)| *at)
}'''),
    ('''            let orgs_request = head.path.starts_with("/api/desktop/organizations");
            let received = std::time::Instant::now();
            if orgs_request {''',
     '''            let orgs_request = head.path.starts_with("/api/desktop/organizations");
            let received = std::time::Instant::now();
            // Same-second race: the first plan request (update_auth_plan) is
            // held until the second (update_plan_only) arrives, then both are
            // answered just after a second boundary, free first and Pro 150 ms
            // later, and that first caller's organizations request is answered
            // 150 ms after the Pro plan. All three land in one wall-clock second.
            if PROBE_PLAN_RACE.load(Ordering::SeqCst)
                && head.method == "GET"
                && head.path == "/api/desktop/plan"
            {
                let index = PROBE_PLAN_SEQ.fetch_add(1, Ordering::SeqCst) + 1;
                drop(in_flight.take());
                if index == 1 {
                    for _ in 0..4000 {
                        if PROBE_PLAN_SEQ.load(Ordering::SeqCst) >= 2 {
                            break;
                        }
                        tokio::time::sleep(Duration::from_millis(10)).await;
                    }
                    let millis = chrono::Utc::now().timestamp_subsec_millis() as u64;
                    tokio::time::sleep(Duration::from_millis(1000 - millis + 50)).await;
                } else if index == 2 {
                    for _ in 0..4000 {
                        if probe_race_answered(1).is_some() {
                            break;
                        }
                        tokio::time::sleep(Duration::from_millis(5)).await;
                    }
                    tokio::time::sleep(Duration::from_millis(150)).await;
                }
                in_flight = Some(InFlight::new(&self.activity));
                let upgraded = index >= 2;
                PROBE_PLAN_HITS.lock().unwrap().push((std::time::Instant::now(), upgraded));
                PROBE_RACE_ANSWERED.lock().unwrap().push((
                    index,
                    std::time::Instant::now(),
                    chrono::Utc::now().timestamp_millis(),
                    upgraded,
                ));
                self.record(&head, 200);
                let payload = serde_json::to_vec(&json!({ "upgraded": upgraded })).unwrap();
                if respond(&mut stream, 200, &[("Content-Type".into(), "application/json".into())], &payload)
                    .await
                    .is_err()
                {
                    return;
                }
                drop(in_flight);
                continue;
            }
            if orgs_request && PROBE_PLAN_RACE.load(Ordering::SeqCst) {
                drop(in_flight.take());
                for _ in 0..4000 {
                    if probe_race_answered(2).is_some() {
                        break;
                    }
                    tokio::time::sleep(Duration::from_millis(5)).await;
                }
                tokio::time::sleep(Duration::from_millis(150)).await;
                in_flight = Some(InFlight::new(&self.activity));
            }
            if orgs_request {'''),
    ('''        if head.headers.get("authorization").map(String::as_str)
            != Some(format!("Bearer {}", state.api_key.unwrap_or(API_KEY)).as_str())
        {''',
     '''        let alt_account = head.headers.get("authorization").map(String::as_str)
            == Some(format!("Bearer {PROBE_ALT_KEY}").as_str());
        if alt_account {
            PROBE_ALT_HITS
                .lock()
                .unwrap()
                .push((std::time::Instant::now(), format!("{} {path}", head.method)));
        }
        if !alt_account
            && head.headers.get("authorization").map(String::as_str)
                != Some(format!("Bearer {}", state.api_key.unwrap_or(API_KEY)).as_str())
        {'''),
    ('''                let upgraded = PROBE_UPGRADED.load(Ordering::SeqCst);
                PROBE_PLAN_HITS''',
     '''                // The second account is always Pro.
                let upgraded = alt_account || PROBE_UPGRADED.load(Ordering::SeqCst);
                PROBE_PLAN_HITS'''),
])

if what == "tests": edit("upload/real_app_tests.rs", [
    ('''    PROBE_PLAN_HITS.lock().unwrap().clear();
    PROBE_ORG_HITS.lock().unwrap().clear();''',
     '''    PROBE_PLAN_HITS.lock().unwrap().clear();
    PROBE_ORG_HITS.lock().unwrap().clear();
    super::verify_tests::PROBE_PLAN_RACE.store(var("PROBE_PLAN_RACE") == "1", Ordering::SeqCst);
    let switch_at: Option<f64> = var("PROBE_SWITCH_AT").parse().ok();
    let mut switched_at = None;'''),
    ('''            if let Some(at) = click_at
                && clicked_at.is_none()''',
     '''            if let Some(at) = switch_at
                && switched_at.is_none()
                && now - started >= at
            {
                // What signing in to another account writes
                // (auth::process_auth_data): new key + user, plan unknown.
                let path = sandbox.path("store");
                let mut store: Value = serde_json::from_slice(&std::fs::read(&path).unwrap()).unwrap();
                store["auth"]["secret"] = json!({ "api_key": super::verify_tests::PROBE_ALT_KEY });
                store["auth"]["user_id"] = json!("probe-alt-user");
                store["auth"]["plan"] = Value::Null;
                let tmp = sandbox.path("store.probe-tmp");
                std::fs::write(&tmp, serde_json::to_vec(&store).unwrap()).unwrap();
                std::fs::rename(&tmp, &path).unwrap();
                switched_at = Some(now - started);
            }
            if let Some(at) = click_at
                && clicked_at.is_none()'''),
    ('''        "auto-record stop requested",
        "recording finished",''',
     '''        "auto-record stop requested",
        "probe: injecting an unconfirmed stop",
        "Capture cleanup is unconfirmed",
        "recording finished",'''),
    ('''        "recording started dir=",
    ]
    .into_iter()''',
     '''        "recording started dir=",
        "probe: injecting an unconfirmed stop",
        "Capture cleanup is unconfirmed",
    ]
    .into_iter()'''),
    ('''        "panicked": log.contains("panicked at"),''',
     '''        "panicked": log.contains("panicked at"),
        "switched_account_s_after_start": switched_at,
        "plan_race": super::verify_tests::PROBE_PLAN_RACE.load(Ordering::SeqCst),
        "race_answers": super::verify_tests::PROBE_RACE_ANSWERED.lock().unwrap().iter().map(|(index, at, unix_ms, upgraded)| json!({
            "index": index,
            "s_after_start": started.map(|started| ((at.duration_since(t0).as_secs_f64() - started) * 1000.0).round() / 1000.0),
            "unix_ms": unix_ms,
            "upgraded": upgraded,
        })).collect::<Vec<_>>(),
        "org_answered_unix_ms": PROBE_ORG_HITS.lock().unwrap().iter().map(|(_, answered)| {
            unix_at_launch + (answered.duration_since(t0).as_millis() as i64)
        }).collect::<Vec<_>>(),
        "alt_account_requests": super::verify_tests::PROBE_ALT_HITS.lock().unwrap().iter().map(|(at, what)| json!({
            "s_after_start": started.map(|started| ((at.duration_since(t0).as_secs_f64() - started) * 100.0).round() / 100.0),
            "request": what,
        })).collect::<Vec<_>>(),
        "injected_stop_s_after_start": rel("probe: injecting an unconfirmed stop"),
        "unconfirmed_s_after_start": rel("Capture cleanup is unconfirmed"),'''),
])

if what == "session": edit("session.rs", [
    ('''        #[cfg(target_os = "linux")]
        let retained_stop = active
            .instant_stop_handle(low_storage || recording_failed, recording_failed)
            .or_else(|| active.clean_studio_stop_handle(studio_progress, camera_snapshot));''',
     '''        // PROBE 4500 (not for main): the first stop reports an unconfirmed
        // capture stop and leaves the recording running.
        let probe_fail = std::env::var_os("CAP_PROBE_FAIL_FIRST_STOP").is_some()
            && !PROBE_STOP_FAILED.swap(true, std::sync::atomic::Ordering::SeqCst);
        #[cfg(target_os = "linux")]
        let retained_stop = if probe_fail {
            tracing::warn!("probe: injecting an unconfirmed stop");
            Some(Box::pin(async { (false, Err(anyhow::anyhow!("probe: injected unconfirmed stop"))) }) as recording::CaptureStopFuture)
        } else {
            active
            .instant_stop_handle(low_storage || recording_failed, recording_failed)
            .or_else(|| active.clean_studio_stop_handle(studio_progress, camera_snapshot))
        };'''),
    ('''        #[cfg(windows)]
        let retained_stop = recording_failed
            .then(|| active.failed_stop_handle())
            .or_else(|| active.clean_studio_stop_handle(studio_progress, camera_snapshot));
        #[cfg(target_os = "macos")]
        let retained_stop = recording_failed
            .then(|| active.failed_stop_handle())
            .or_else(|| active.clean_studio_stop_handle(studio_progress, camera_snapshot));''',
     '''        #[cfg(any(windows, target_os = "macos"))]
        let retained_stop = if probe_fail {
            tracing::warn!("probe: injecting an unconfirmed stop");
            Some(Box::pin(async { (false, Err(anyhow::anyhow!("probe: injected unconfirmed stop"))) }) as recording::CaptureStopFuture)
        } else {
            recording_failed
            .then(|| active.failed_stop_handle())
            .or_else(|| active.clean_studio_stop_handle(studio_progress, camera_snapshot))
        };'''),
])
if what == "session":
    p = root / "session.rs"
    s = p.read_text()
    s += "\nstatic PROBE_STOP_FAILED: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);\n"
    p.write_text(s)
print("ok", what)
