import pathlib, subprocess, sys

root = pathlib.Path(sys.argv[1])
subprocess.run([sys.executable, str(pathlib.Path(__file__).with_name("diag_edit.py")), str(root)], check=True)
session = root / "apps/desktop-gpui/src/session.rs"
text = session.read_text()
old = "                if let Some(paused) = outcome.paused {"
n = text.count(old)
if n != 2:
    raise SystemExit(f"session.rs: expected 2 pause outcome sites, found {n}")
text = text.replace(old, "                tracing::warn!(\"WINENC_DIAG pause_control paused={:?} error={:?}\", outcome.paused, outcome.error);\n" + old)
session.write_text(text)
print("session.rs: patched 2 pause outcome sites")

deeplink = root / "apps/desktop-gpui/src/deeplink.rs"
text = deeplink.read_text()
for old in ("    #[cfg(debug_assertions)]\n    PauseRecording,\n", "    #[cfg(debug_assertions)]\n    ResumeRecording,\n",
            "            #[cfg(debug_assertions)]\n            DeepLinkAction::PauseRecording => {\n",
            "            #[cfg(debug_assertions)]\n            DeepLinkAction::ResumeRecording => {\n"):
    if text.count(old) != 1:
        raise SystemExit(f"deeplink.rs: {old!r} found {text.count(old)} times")
    text = text.replace(old, old.replace("#[cfg(debug_assertions)]\n", "", 1).replace("    \n", "", 1) if False else old.split("\n", 1)[1])
deeplink.write_text(text)
print("deeplink.rs: pause and resume actions enabled")
