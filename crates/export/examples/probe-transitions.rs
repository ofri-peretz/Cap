use std::{path::PathBuf, time::Instant};

use cap_export::{
    ExporterBase,
    mp4::{ExportCompression, Mp4ExportSettings},
};
use cap_project::{ProjectConfiguration, XY};

#[tokio::main]
async fn main() {
    let args: Vec<String> = std::env::args().collect();
    let project = PathBuf::from(&args[1]);
    let config_path = PathBuf::from(&args[2]);
    let output = PathBuf::from(&args[3]);
    let fps: u32 = args[4].parse().unwrap();
    let config: ProjectConfiguration =
        serde_json::from_slice(&std::fs::read(&config_path).unwrap()).unwrap();
    let base = ExporterBase::builder(project)
        .with_config(config)
        .with_output_path(output.clone())
        .build()
        .await
        .unwrap();
    let total = base.total_frames(fps);
    let settings = Mp4ExportSettings {
        fps,
        resolution_base: XY::new(1280, 720),
        compression: ExportCompression::Web,
        custom_bpp: None,
        force_ffmpeg_decoder: false,
        optimize_filesize: false,
    };
    let started = Instant::now();
    let mut last = 0u32;
    let path = settings
        .export(base, move |frame| {
            last = frame;
            true
        })
        .await
        .unwrap();
    println!(
        "{}",
        serde_json::json!({
            "total_frames": total,
            "export_ms": started.elapsed().as_millis() as u64,
            "path": path,
        })
    );
}
