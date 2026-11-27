// audiodev get | set-output <name> | list: reads or sets the default output device by name.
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

func channels(_ id: AudioDeviceID, _ scope: AudioObjectPropertyScope) -> Int {
    var a = prop(kAudioDevicePropertyStreamConfiguration, scope)
    var size: UInt32 = 0
    AudioObjectGetPropertyDataSize(id, &a, 0, nil, &size)
    let buf = UnsafeMutableRawPointer.allocate(byteCount: Int(size), alignment: 16)
    defer { buf.deallocate() }
    AudioObjectGetPropertyData(id, &a, 0, nil, &size, buf)
    let list = UnsafeMutableAudioBufferListPointer(buf.assumingMemoryBound(to: AudioBufferList.self))
    return list.reduce(0) { $0 + Int($1.mNumberChannels) }
}

func get(_ sel: AudioObjectPropertySelector) -> AudioDeviceID {
    var a = prop(sel)
    var id: AudioDeviceID = 0
    var size = UInt32(MemoryLayout<AudioDeviceID>.size)
    AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, &size, &id)
    return id
}

let args = CommandLine.arguments
switch args.count > 1 ? args[1] : "get" {
case "list":
    for d in devices() { print("\(d)\t\(name(d))\tin=\(channels(d, kAudioObjectPropertyScopeInput))\tout=\(channels(d, kAudioObjectPropertyScopeOutput))") }
case "set-output":
    guard args.count > 2, let d = devices().first(where: { name($0) == args[2] && channels($0, kAudioObjectPropertyScopeOutput) > 0 }) else { print("no such output"); exit(2) }
    var id = d
    for sel in [kAudioHardwarePropertyDefaultOutputDevice, kAudioHardwarePropertyDefaultSystemOutputDevice] {
        var a = prop(sel)
        let st = AudioObjectSetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, UInt32(MemoryLayout<AudioDeviceID>.size), &id)
        if st != 0 { print("set failed \(st)"); exit(1) }
    }
    print("output \(name(get(kAudioHardwarePropertyDefaultOutputDevice)))")
case "set-input":
    guard args.count > 2, let d = devices().first(where: { name($0) == args[2] && channels($0, kAudioObjectPropertyScopeInput) > 0 }) else { print("no such input"); exit(2) }
    var id = d
    var a = prop(kAudioHardwarePropertyDefaultInputDevice)
    let st = AudioObjectSetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, UInt32(MemoryLayout<AudioDeviceID>.size), &id)
    if st != 0 { print("set failed \(st)"); exit(1) }
    print("input \(name(get(kAudioHardwarePropertyDefaultInputDevice)))")
case "mute":
    guard args.count > 3, let d = devices().first(where: { name($0) == args[2] && channels($0, kAudioObjectPropertyScopeOutput) > 0 }) else { print("no such output"); exit(2) }
    var a = prop(kAudioDevicePropertyMute, kAudioObjectPropertyScopeOutput)
    var v: UInt32 = args[3] == "1" ? 1 : 0
    let st = AudioObjectSetPropertyData(d, &a, 0, nil, 4, &v)
    var r: UInt32 = 9; var sz = UInt32(4)
    AudioObjectGetPropertyData(d, &a, 0, nil, &sz, &r)
    print("mute \(args[2]) set status \(st) now \(r)")
default:
    print("output \(name(get(kAudioHardwarePropertyDefaultOutputDevice)))")
    print("system \(name(get(kAudioHardwarePropertyDefaultSystemOutputDevice)))")
    print("input \(name(get(kAudioHardwarePropertyDefaultInputDevice)))")
}
