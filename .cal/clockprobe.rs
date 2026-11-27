// Prints std::time::Instant (what Cap's token cache uses) against the wall clock and
// CLOCK_BOOTTIME (/proc/uptime) every 5 s, and a GAP line when the wall clock moved
// more than Instant did.
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
fn boot() -> f64 {
    std::fs::read_to_string("/proc/uptime").ok()
        .and_then(|s| s.split_whitespace().next().and_then(|v| v.parse().ok()))
        .unwrap_or(-1.0)
}
fn main() {
    let start = Instant::now();
    let wall0 = SystemTime::now();
    let (mut last_i, mut last_w) = (start, wall0);
    loop {
        let (i, w) = (Instant::now(), SystemTime::now());
        let wall = w.duration_since(UNIX_EPOCH).unwrap().as_secs_f64();
        let di = i.duration_since(last_i).as_secs_f64();
        let dw = w.duration_since(last_w).unwrap_or_default().as_secs_f64();
        println!("wall={wall:.3} instant_since_start={:.3} wall_since_start={:.3} boottime={:.2}",
            i.duration_since(start).as_secs_f64(),
            w.duration_since(wall0).unwrap_or_default().as_secs_f64(), boot());
        if dw - di > 5.0 {
            println!("GAP wall_advanced={dw:.3} instant_advanced={di:.3} frozen={:.3}", dw - di);
        }
        (last_i, last_w) = (i, w);
        std::thread::sleep(Duration::from_secs(5));
    }
}
