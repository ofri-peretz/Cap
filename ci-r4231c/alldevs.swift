// alldevs: every CoreAudio device incl. hidden ones: name, uid, transport, hidden, in/out streams.
import CoreAudio
func a(_ s: AudioObjectPropertySelector, _ sc: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> AudioObjectPropertyAddress { .init(mSelector: s, mScope: sc, mElement: kAudioObjectPropertyElementMain) }
func ids(_ o: AudioObjectID, _ s: AudioObjectPropertySelector, _ sc: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> [AudioObjectID] { var ad = a(s, sc); var z: UInt32 = 0; guard AudioObjectGetPropertyDataSize(o, &ad, 0, nil, &z) == 0 else { return [] }; var v = [AudioObjectID](repeating: 0, count: Int(z)/4); AudioObjectGetPropertyData(o, &ad, 0, nil, &z, &v); return v }
func u(_ o: AudioObjectID, _ s: AudioObjectPropertySelector) -> UInt32 { var ad = a(s); var v: UInt32 = 0; var z = UInt32(4); AudioObjectGetPropertyData(o, &ad, 0, nil, &z, &v); return v }
func str(_ o: AudioObjectID, _ s: AudioObjectPropertySelector) -> String { var ad = a(s); var n: Unmanaged<CFString>?; var z = UInt32(MemoryLayout<Unmanaged<CFString>?>.size); guard AudioObjectGetPropertyData(o, &ad, 0, nil, &z, &n) == 0 else { return "" }; return (n?.takeRetainedValue() as String?) ?? "" }
func cc(_ v: UInt32) -> String { String(bytes: [UInt8(v>>24&255),UInt8(v>>16&255),UInt8(v>>8&255),UInt8(v&255)], encoding: .ascii) ?? "?" }
func byUID(_ uid: String) -> AudioObjectID {
  var ad = a(kAudioHardwarePropertyTranslateUIDToDevice); var cf = uid as CFString; var id = AudioObjectID(0); var z = UInt32(4)
  _ = withUnsafeMutablePointer(to: &cf) { p in AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &ad, UInt32(MemoryLayout<CFString>.size), p, &z, &id) }
  return id
}
let extra = CommandLine.arguments.dropFirst().map(byUID).filter { $0 != 0 }
for d in ids(AudioObjectID(kAudioObjectSystemObject), kAudioHardwarePropertyDevices) + extra {
  print("\(d)\t\(str(d, kAudioObjectPropertyName))\tuid=\(str(d, kAudioDevicePropertyDeviceUID))\t\(cc(u(d, kAudioDevicePropertyTransportType)))\thidden=\(u(d, kAudioDevicePropertyIsHidden))\tin=\(ids(d, kAudioDevicePropertyStreams, kAudioObjectPropertyScopeInput).count) out=\(ids(d, kAudioDevicePropertyStreams, kAudioObjectPropertyScopeOutput).count)")
}
