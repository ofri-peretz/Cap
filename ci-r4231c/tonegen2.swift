// tonegen <output device name | default> <frequency> [seconds]: plays a sine tone into one output device,
// the way a virtual-mic app writes processed speech into its hidden sink. Built into an LSUIElement .app so
// it is a real application to ScreenCaptureKit and CoreAudio, like Hex.
import AVFoundation
import AppKit
import CoreAudio
import Foundation

func prop(_ sel: AudioObjectPropertySelector, _ scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(mSelector: sel, mScope: scope, mElement: kAudioObjectPropertyElementMain)
}

func devices() -> [AudioDeviceID] {
    var a = prop(kAudioHardwarePropertyDevices)
    var size: UInt32 = 0
    AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, &size)
    var ids = [AudioDeviceID](repeating: 0, count: Int(size) / MemoryLayout<AudioDeviceID>.size)
    AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, &size, &ids)
    return ids
}

func name(_ id: AudioDeviceID) -> String {
    var a = prop(kAudioObjectPropertyName)
    var n: Unmanaged<CFString>?
    var size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
    AudioObjectGetPropertyData(id, &a, 0, nil, &size, &n)
    return (n?.takeRetainedValue() as String?) ?? "?"
}

let args = CommandLine.arguments
let target = args.count > 1 ? args[1] : "default"
let freq = args.count > 2 ? Double(args[2]) ?? 1000 : 1000
let seconds = args.count > 3 ? Double(args[3]) ?? 3600 : 3600

let engine = AVAudioEngine()
func byUID(_ uid: String) -> AudioDeviceID? {
    var a = prop(kAudioHardwarePropertyTranslateUIDToDevice)
    var cfUID = uid as CFString
    var id = AudioDeviceID(0)
    var size = UInt32(MemoryLayout<AudioDeviceID>.size)
    let st = withUnsafeMutablePointer(to: &cfUID) { p in
        AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a, UInt32(MemoryLayout<CFString>.size), p, &size, &id)
    }
    return st == 0 && id != 0 ? id : nil
}
if target != "default" {
    let found = target.hasPrefix("uid:") ? byUID(String(target.dropFirst(4))) : devices().first(where: { name($0) == target })
    guard var id = found else {
        FileHandle.standardError.write("no device \(target)\n".data(using: .utf8)!)
        exit(2)
    }
    let unit = engine.outputNode.audioUnit!
    let st = AudioUnitSetProperty(unit, kAudioOutputUnitProperty_CurrentDevice, kAudioUnitScope_Global, 0, &id,
                                  UInt32(MemoryLayout<AudioDeviceID>.size))
    if st != 0 {
        FileHandle.standardError.write("set device failed \(st)\n".data(using: .utf8)!)
        exit(1)
    }
}
let format = engine.outputNode.inputFormat(forBus: 0)
let rate = format.sampleRate
var phase = 0.0
let step = 2 * Double.pi * freq / rate
let source = AVAudioSourceNode { _, _, frames, buffers -> OSStatus in
    let list = UnsafeMutableAudioBufferListPointer(buffers)
    for f in 0..<Int(frames) {
        let v = Float(sin(phase) * 0.5)
        phase += step
        if phase > 2 * Double.pi { phase -= 2 * Double.pi }
        for b in list {
            let p = b.mData!.assumingMemoryBound(to: Float.self)
            let ch = Int(b.mNumberChannels)
            for c in 0..<ch { p[f * ch + c] = v }
        }
    }
    return noErr
}
let mono = AVAudioFormat(standardFormatWithSampleRate: rate, channels: 1)!
engine.attach(source)
engine.connect(source, to: engine.mainMixerNode, format: mono)
do { try engine.start() } catch {
    FileHandle.standardError.write("start failed \(error)\n".data(using: .utf8)!)
    exit(1)
}
print("playing \(freq) Hz to \(target) at \(rate) Hz")
setvbuf(stdout, nil, _IOLBF, 0)
if args.count > 5, let stopAfter = Double(args[5]) {
    DispatchQueue.main.asyncAfter(deadline: .now() + stopAfter) {
        engine.stop()
        print("audio engine stopped after \(stopAfter) s; window stays")
    }
}
var keep: [AnyObject] = []
// layout: none | win (red, on-screen) | win2 (red + blue) | status (menu bar item only) | statusoff (menu bar item +
// an ordered-out window) | winoff (red on-screen + an ordered-out window)
let layout = args.count > 4 ? args[4] : "none"
if layout != "none" {
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    func mk(_ title: String, _ x: CGFloat, _ color: NSColor, _ show: Bool) {
        let w = NSWindow(contentRect: NSRect(x: x, y: 500, width: 300, height: 200), styleMask: [.titled], backing: .buffered, defer: false)
        w.title = title
        w.backgroundColor = color
        w.isReleasedWhenClosed = false
        if show { w.orderFrontRegardless() } else { w.orderFrontRegardless(); w.orderOut(nil) }
        keep.append(w)
    }
    if layout.hasPrefix("win") { mk("WriterRed", 900, NSColor(red: 1, green: 0, blue: 0, alpha: 1), true) }
    if layout == "bluewinoff" { mk("WriterBlue", 400, NSColor(red: 0, green: 0, blue: 1, alpha: 1), true); mk("WriterHidden", 600, NSColor(red: 0, green: 1, blue: 0, alpha: 1), false) }
    if layout == "win2" { mk("WriterBlue", 1250, NSColor(red: 0, green: 0, blue: 1, alpha: 1), true) }
    if layout.hasPrefix("status") {
        let item = NSStatusBar.system.statusItem(withLength: 60)
        item.button?.title = "VMW"
        keep.append(item)
    }
    if layout == "statusoff" || layout == "winoff" { mk("WriterHidden", 600, NSColor(red: 0, green: 1, blue: 0, alpha: 1), false) }
    if layout == "winoff2show" {
        // Two off-screen windows; the first (green) is shown after 11 s (mid-recording), like a restored window.
        mk("WriterShown", 600, NSColor(red: 0, green: 1, blue: 0, alpha: 1), false)
        mk("WriterHidden2", 300, NSColor(red: 1, green: 1, blue: 0, alpha: 1), false)
        let shown = keep[keep.count - 2] as! NSWindow
        DispatchQueue.main.asyncAfter(deadline: .now() + 11) { shown.orderFrontRegardless() }
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { exit(0) }
    app.run()
}
DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { exit(0) }
dispatchMain()
