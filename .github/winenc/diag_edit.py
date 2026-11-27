import pathlib, sys

root = pathlib.Path(sys.argv[1])
seg = root / "crates/enc-ffmpeg/src/mux/segmented_stream.rs"


def sub(path, old, new):
    text = path.read_text()
    n = text.count(old)
    if n != 1:
        raise SystemExit(f"{path.name}: {old[:70]!r} found {n} times")
    path.write_text(text.replace(old, new, 1))
    print(f"{path.name}: patched {old.strip()[:50]!r}")


sub(seg, """    fn write_packet(&mut self, packet: ffmpeg::Packet) -> Result<(), ffmpeg::Error> {
        let result = self.inner.write_packet(packet);
        self.failed |= result.is_err();
        result
    }""", """    fn write_packet(&mut self, packet: ffmpeg::Packet) -> Result<(), ffmpeg::Error> {
        let started = std::time::Instant::now();
        let result = self.inner.write_packet(packet);
        let elapsed = started.elapsed();
        if elapsed >= std::time::Duration::from_millis(100) {
            tracing::warn!("WINENC_DIAG write_packet_ms={} thread={:?}", elapsed.as_millis(), std::thread::current().name());
        }
        self.failed |= result.is_err();
        result
    }""")

sub(seg, """        let mut sink = SinkProbe::new(&mut self.mux);
        let result = self.encoder.queue_frame_to(frame, timestamp, &mut sink);
        let sink_failed = sink.failed;""", """        let diag_started = std::time::Instant::now();
        let mut sink = SinkProbe::new(&mut self.mux);
        let result = self.encoder.queue_frame_to(frame, timestamp, &mut sink);
        let sink_failed = sink.failed;
        let diag_encode = diag_started.elapsed();""")

sub(seg, """        self.mux.frame_queued();

        Ok(())
    }""", """        let diag_bookkeeping_started = std::time::Instant::now();
        self.mux.frame_queued();
        let diag_bookkeeping = diag_bookkeeping_started.elapsed();
        if diag_encode + diag_bookkeeping >= std::time::Duration::from_millis(100) {
            tracing::warn!(
                "WINENC_DIAG queue_frame_ms={} encode_and_write_ms={} bookkeeping_ms={} ts_ms={} thread={:?}",
                (diag_encode + diag_bookkeeping).as_millis(),
                diag_encode.as_millis(),
                diag_bookkeeping.as_millis(),
                timestamp.as_millis(),
                std::thread::current().name()
            );
        }

        Ok(())
    }""")

text = seg.read_text()
old = """        if scan {
            ledger.flush_pending_segments();
        }
    }
}"""
if text.count(old) == 1:
    sub(seg, old, """        if scan {
            let diag_started = std::time::Instant::now();
            ledger.flush_pending_segments();
            let elapsed = diag_started.elapsed();
            if elapsed >= std::time::Duration::from_millis(100) {
                tracing::warn!("WINENC_DIAG helper_scan_ms={} next_index={} dir={}", elapsed.as_millis(), ledger.current_index, ledger.base_path.display());
            }
        }
    }
}""")
else:
    print("no background bookkeeping in this tree")

h264 = root / "crates/enc-ffmpeg/src/video/h264.rs"
sub(h264, """    #[cfg(debug_assertions)]
    if let Some(order) = debug_encoder_order() {""", """    if let Some(order) = debug_encoder_order() {""")
sub(h264, """#[cfg(debug_assertions)]
fn debug_encoder_order()""", """fn debug_encoder_order()""")

text = seg.read_text()
old_finish = """        let encoder_tail_lost = self.encoder_tail_lost;
        let ledger = self.bookkeeping.reclaim();
        ledger.try_notify_init_segment();
        ledger.finalize_pending_tmp_files();
        ledger.flush_pending_segments();

        ledger.collect_orphaned_segments();
"""
if text.count(old_finish) == 1:
    sub(seg, """    fn finish(&mut self, flush_result: Result<(), ffmpeg::Error>) -> Result<(), FinishError> {
        let trailer_result = self.output.write_trailer()""", """    fn finish(&mut self, flush_result: Result<(), ffmpeg::Error>) -> Result<(), FinishError> {
        let diag_t0 = std::time::Instant::now();
        let trailer_result = self.output.write_trailer()""")
    sub(seg, old_finish, """        let encoder_tail_lost = self.encoder_tail_lost;
        tracing::warn!("WINENC_DIAG finish_trailer_ms={}", diag_t0.elapsed().as_millis());
        let diag_t1 = std::time::Instant::now();
        let ledger = self.bookkeeping.reclaim();
        tracing::warn!("WINENC_DIAG finish_reclaim_ms={} next_index={} dir={}", diag_t1.elapsed().as_millis(), ledger.current_index, ledger.base_path.display());
        let diag_t2 = std::time::Instant::now();
        ledger.try_notify_init_segment();
        ledger.finalize_pending_tmp_files();
        tracing::warn!("WINENC_DIAG finish_tmp_ms={}", diag_t2.elapsed().as_millis());
        let diag_t3 = std::time::Instant::now();
        ledger.flush_pending_segments();
        tracing::warn!("WINENC_DIAG finish_scan_ms={} next_index={}", diag_t3.elapsed().as_millis(), ledger.current_index);
        let diag_t4 = std::time::Instant::now();

        ledger.collect_orphaned_segments();
        tracing::warn!("WINENC_DIAG finish_orphans_ms={}", diag_t4.elapsed().as_millis());
""")
    sub(seg, """        ledger.finalize_manifest(encoder_tail_lost)?;

        Ok(())""", """        let diag_t4 = std::time::Instant::now();
        let finalized = ledger.finalize_manifest(encoder_tail_lost);
        tracing::warn!("WINENC_DIAG finish_manifest_ms={}", diag_t4.elapsed().as_millis());
        finalized?;

        Ok(())""")
    sub(seg, """        let finished = self.mux.finish(
            |mux| {
                let mut sink = SinkProbe::new(mux);
                let result = encoder.flush_to(&mut sink);""", """        let finished = self.mux.finish(
            |mux| {
                let mut sink = SinkProbe::new(mux);
                let diag_flush = std::time::Instant::now();
                let result = encoder.flush_to(&mut sink);
                tracing::warn!("WINENC_DIAG finish_flush_ms={}", diag_flush.elapsed().as_millis());""")
