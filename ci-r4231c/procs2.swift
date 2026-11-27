// procs2 [watch seconds]: every CoreAudio process object with running state and output/input devices
// (name, uid, transport, hidden, default, input streams). Reads only, no permission prompt.
import AppKit
import CoreAudio
import Foundation

func prop(_ sel: AudioObjectPropertySelector, _ scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(mSelector: sel, mScope: scope, mElement: kAudioObjectPropertyElementMain)
}
func list(_ obj: AudioObjectID, _ sel: AudioObjectPropertySelector, _ scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> [AudioObjectID] {
    var a = prop(sel, scope)
    var size: UInt32 = 0
    guard AudioObjectGetPropertyDataSize(obj, &a, 0, nil, &size) == 0 else { return [] }
    var ids = [AudioObjectID](repeating: 0, count: Int(size) / MemoryLayout<AudioObjectID>.size)
    AudioObjectGetPropertyData(obj, &a, 0, nil, &size, &ids)
    return ids
}
func u32(_ obj: AudioObjectID, _ sel: AudioObjectPropertySelector, _ scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> UInt32 {
    var a = prop(sel, scope)
    var v: UInt32 = 0
    var size = UInt32(4)
    AudioObjectGetPropertyData(obj, &a, 0, nil, &size, &v)
    return v
}
func str(_ obj: AudioObjectID, _ sel: AudioObjectPropertySelector) -> String {
    var a = prop(sel)
    var n: Unmanaged<CFString>?
    var size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
    guard AudioObjectGetPropertyData(obj, &a, 0, nil, &size, &n) == 0 else { return "" }
    return (n?.takeRetainedValue() as String?) ?? ""
}
func fourcc(_ v: UInt32) -> String {
    String(bytes: [UInt8(v >> 24 & 255), UInt8(v >> 16 & 255), UInt8(v >> 8 & 255), UInt8(v & 255)], encoding: .ascii) ?? "\(v)"
}
func dev(_ d: AudioObjectID, _ defOut: AudioObjectID) -> String {
    let ins = list(d, kAudioDevicePropertyStreams, kAudioObjectPropertyScopeInput).count
    return "\(str(d, kAudioObjectPropertyName)) uid=\(str(d, kAudioDevicePropertyDeviceUID)) [\(fourcc(u32(d, kAudioDevicePropertyTransportType)))\(u32(d, kAudioDevicePropertyIsHidden) != 0 ? " hidden" : "")\(d == defOut ? " default" : "") in-streams=\(ins)]"
}
func dump() {
    let t0 = Date()
    let sys = AudioObjectID(kAudioObjectSystemObject)
    let defOut = u32(sys, kAudioHardwarePropertyDefaultOutputDevice)
    let defSys = u32(sys, kAudioHardwarePropertyDefaultSystemOutputDevice)
    var lines = ["default output: \(str(defOut, kAudioObjectPropertyName)); system output: \(str(defSys, kAudioObjectPropertyName))"]
    let procs = list(sys, kAudioHardwarePropertyProcessObjectList)
    for p in procs {
        var pid: pid_t = 0
        var a = prop(kAudioProcessPropertyPID)
        var size = UInt32(4)
        AudioObjectGetPropertyData(p, &a, 0, nil, &size, &pid)
        let bundle = str(p, kAudioProcessPropertyBundleID)
        let run = u32(p, kAudioProcessPropertyIsRunning), ro = u32(p, kAudioProcessPropertyIsRunningOutput), ri = u32(p, kAudioProcessPropertyIsRunningInput)
        let outs = list(p, kAudioProcessPropertyDevices, kAudioObjectPropertyScopeOutput).map { dev($0, defOut) }
        let ins = list(p, kAudioProcessPropertyDevices, kAudioObjectPropertyScopeInput).map { dev($0, defOut) }
        let app = NSRunningApplication(processIdentifier: pid)
        if run == 0 && outs.isEmpty && ins.isEmpty { continue }
        lines.append("pid \(pid) \(bundle) app=\(app?.bundleIdentifier ?? "-") run=\(run) out=\(ro) in=\(ri) outdevs=\(outs) indevs=\(ins)")
    }
    lines.append(String(format: "%d process objects, %.2f ms", procs.count, Date().timeIntervalSince(t0) * 1000))
    print(lines.joined(separator: "\n"))
}
setvbuf(stdout, nil, _IOLBF, 0)
dump()
