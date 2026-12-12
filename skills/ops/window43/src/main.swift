import Cocoa
import Carbon
import ApplicationServices

// Window43 — snap the front window to a saved "reference" size/position with one hotkey.
//
//   Control+Option+3          snap the front window to the reference rect
//   Control+Option+Shift+3    capture the front window as the new reference rect
//
// Config: ~/.config/window43/config.json  (see config.example.json)

// MARK: - Config

struct HotkeyConfig: Codable {
    var keyCode: Int
    var control: Bool
    var option: Bool
    var command: Bool
    var shift: Bool
}

struct ScreenSize: Codable {
    var width: Double
    var height: Double
}

struct AppConfig: Codable {
    /// Reference rect in points. x/y are relative to the top-left corner of the screen
    /// the window was captured on (so on the main display they equal global coordinates).
    var x: Double
    var y: Double
    var width: Double
    var height: Double
    /// Size of the screen the reference was captured on. When the target screen has the
    /// same size the rect is applied as-is; otherwise Window43 falls back to "fit" mode
    /// (same aspect ratio, as large as the visible area allows, top-left aligned).
    var referenceScreen: ScreenSize?
    var hotkey: HotkeyConfig
    /// Hotkey that captures the front window as the new reference. Set to null to disable.
    var captureHotkey: HotkeyConfig?

    static let defaultSnapHotkey = HotkeyConfig(keyCode: 20, control: true, option: true, command: false, shift: false)
    static let defaultCaptureHotkey = HotkeyConfig(keyCode: 20, control: true, option: true, command: false, shift: true)

    // No reference captured yet: only the 4:3 aspect ratio is used (fit mode).
    static let `default` = AppConfig(
        x: 0, y: 0, width: 4, height: 3,
        referenceScreen: nil,
        hotkey: defaultSnapHotkey,
        captureHotkey: defaultCaptureHotkey
    )

    // Hand-written decoding so an older config without "captureHotkey" keeps working,
    // while an explicit "captureHotkey": null still disables it.
    init(x: Double, y: Double, width: Double, height: Double,
         referenceScreen: ScreenSize?, hotkey: HotkeyConfig, captureHotkey: HotkeyConfig?) {
        self.x = x; self.y = y; self.width = width; self.height = height
        self.referenceScreen = referenceScreen; self.hotkey = hotkey; self.captureHotkey = captureHotkey
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        x = try c.decode(Double.self, forKey: .x)
        y = try c.decode(Double.self, forKey: .y)
        width = try c.decode(Double.self, forKey: .width)
        height = try c.decode(Double.self, forKey: .height)
        referenceScreen = try c.decodeIfPresent(ScreenSize.self, forKey: .referenceScreen)
        hotkey = try c.decodeIfPresent(HotkeyConfig.self, forKey: .hotkey) ?? AppConfig.defaultSnapHotkey
        if c.contains(.captureHotkey) {
            captureHotkey = try c.decodeIfPresent(HotkeyConfig.self, forKey: .captureHotkey)
        } else {
            captureHotkey = AppConfig.defaultCaptureHotkey
        }
    }
}

// Override with WINDOW43_CONFIG=/path/to/config.json (handy for testing).
let configPath: String = {
    if let custom = ProcessInfo.processInfo.environment["WINDOW43_CONFIG"], !custom.isEmpty {
        return (custom as NSString).expandingTildeInPath
    }
    return (NSHomeDirectory() as NSString).appendingPathComponent(".config/window43/config.json")
}()
let configDir = (configPath as NSString).deletingLastPathComponent

func log(_ msg: String) {
    let ts = ISO8601DateFormatter().string(from: Date())
    fputs("[\(ts)] \(msg)\n", stderr)
    fflush(stderr)
}

func loadConfig() -> AppConfig {
    guard let data = FileManager.default.contents(atPath: configPath) else { return .default }
    do {
        return try JSONDecoder().decode(AppConfig.self, from: data)
    } catch {
        log("Could not parse \(configPath): \(error). Using defaults (4:3 fit mode).")
        return .default
    }
}

func saveConfig(_ cfg: AppConfig) -> Bool {
    do {
        try FileManager.default.createDirectory(atPath: configDir, withIntermediateDirectories: true)
        let enc = JSONEncoder()
        enc.outputFormatting = [.prettyPrinted, .sortedKeys]
        let data = try enc.encode(cfg)
        try data.write(to: URL(fileURLWithPath: configPath), options: .atomic)
        return true
    } catch {
        log("Failed to write \(configPath): \(error)")
        return false
    }
}

// MARK: - Accessibility helpers

func getAXPoint(_ element: AXUIElement, _ attr: String) -> CGPoint? {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, attr as CFString, &value) == .success,
          let axVal = value,
          CFGetTypeID(axVal) == AXValueGetTypeID() else { return nil }
    var pt = CGPoint.zero
    guard AXValueGetValue(axVal as! AXValue, .cgPoint, &pt) else { return nil }
    return pt
}

func getAXSize(_ element: AXUIElement, _ attr: String) -> CGSize? {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, attr as CFString, &value) == .success,
          let axVal = value,
          CFGetTypeID(axVal) == AXValueGetTypeID() else { return nil }
    var sz = CGSize.zero
    guard AXValueGetValue(axVal as! AXValue, .cgSize, &sz) else { return nil }
    return sz
}

@discardableResult
func setAXPoint(_ element: AXUIElement, _ point: CGPoint) -> AXError {
    var pt = point
    guard let val = AXValueCreate(.cgPoint, &pt) else { return .failure }
    return AXUIElementSetAttributeValue(element, kAXPositionAttribute as CFString, val)
}

@discardableResult
func setAXSize(_ element: AXUIElement, _ size: CGSize) -> AXError {
    var sz = size
    guard let val = AXValueCreate(.cgSize, &sz) else { return .failure }
    return AXUIElementSetAttributeValue(element, kAXSizeAttribute as CFString, val)
}

func getTargetWindow(for app: NSRunningApplication) -> (AXUIElement, AXUIElement)? {
    let appElem = AXUIElementCreateApplication(app.processIdentifier)

    var winRef: CFTypeRef?
    if AXUIElementCopyAttributeValue(appElem, kAXFocusedWindowAttribute as CFString, &winRef) == .success,
       let w = winRef {
        return (appElem, w as! AXUIElement)
    }
    if AXUIElementCopyAttributeValue(appElem, kAXMainWindowAttribute as CFString, &winRef) == .success,
       let w = winRef {
        return (appElem, w as! AXUIElement)
    }
    if AXUIElementCopyAttributeValue(appElem, kAXWindowsAttribute as CFString, &winRef) == .success,
       let list = winRef as? [AXUIElement], let first = list.first {
        return (appElem, first)
    }
    return nil
}

func isNativeFullScreen(_ window: AXUIElement) -> Bool {
    var fsVal: CFTypeRef?
    if AXUIElementCopyAttributeValue(window, "AXFullScreen" as CFString, &fsVal) == .success,
       let isFS = fsVal as? Bool, isFS {
        return true
    }
    return false
}

func ensureTrusted(prompt: Bool) -> Bool {
    if AXIsProcessTrusted() { return true }
    log("Accessibility not trusted yet. Enable Window43 in System Settings > Privacy & Security > Accessibility.")
    if prompt {
        let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        AXIsProcessTrustedWithOptions(opts)
    }
    return false
}

func findApp(named name: String?) -> NSRunningApplication? {
    if let name = name {
        return NSWorkspace.shared.runningApplications.first {
            $0.localizedName == name || $0.bundleIdentifier == name
        }
    }
    return NSWorkspace.shared.frontmostApplication
}

// MARK: - Geometry

/// The screen that contains the window's center, plus the main screen's height
/// (needed to convert between AppKit's bottom-left and Accessibility's top-left origin).
func screenForWindow(_ window: AXUIElement) -> (screen: NSScreen, primaryHeight: CGFloat)? {
    let screens = NSScreen.screens
    guard let primary = screens.first else { return nil }
    let primaryHeight = primary.frame.height
    var chosen = primary
    if let pos = getAXPoint(window, kAXPositionAttribute),
       let sz = getAXSize(window, kAXSizeAttribute) {
        let center = CGPoint(x: pos.x + sz.width / 2.0,
                             y: primaryHeight - (pos.y + sz.height / 2.0))
        if let matched = screens.first(where: { $0.frame.contains(center) }) {
            chosen = matched
        }
    }
    return (chosen, primaryHeight)
}

func targetRect(for window: AXUIElement, config: AppConfig) -> CGRect {
    guard let (screen, primaryHeight) = screenForWindow(window) else {
        return CGRect(x: config.x, y: config.y, width: config.width, height: config.height)
    }
    let sf = screen.frame
    let vf = screen.visibleFrame

    // 1) Reference captured on a screen of the same size: apply it exactly,
    //    relative to this screen's top-left corner.
    if let ref = config.referenceScreen,
       abs(sf.width - ref.width) < 2, abs(sf.height - ref.height) < 2 {
        let originX = sf.minX
        let originY = primaryHeight - sf.maxY
        return CGRect(x: originX + config.x, y: originY + config.y,
                      width: config.width, height: config.height)
    }

    // 2) Any other screen (or no reference yet): keep the reference aspect ratio and
    //    fill the visible area (below the menu bar, beside the Dock), top-left aligned.
    let ratio = config.width / max(config.height, 1.0)
    let visTopY = primaryHeight - vf.maxY
    let targetW = min(vf.width, round(vf.height * ratio))
    return CGRect(x: vf.minX, y: visTopY, width: targetW, height: vf.height)
}

// MARK: - Actions

func applyWindow43(targetAppName: String? = nil, promptIfUntrusted: Bool = true) -> Bool {
    guard ensureTrusted(prompt: promptIfUntrusted) else { return false }

    guard let app = findApp(named: targetAppName) else {
        log("No target application found.")
        return false
    }
    guard let (appElem, winElem) = getTargetWindow(for: app) else {
        log("No accessible window for \(app.localizedName ?? "unknown").")
        return false
    }
    if isNativeFullScreen(winElem) {
        log("Window is in native full-screen, skipping.")
        return false
    }

    let cfg = loadConfig()
    let rect = targetRect(for: winElem, config: cfg)

    // Temporarily disable AXEnhancedUserInterface for an instant Electron/Chromium snap.
    let enhancedAttr = "AXEnhancedUserInterface" as CFString
    var enhancedVal: CFTypeRef?
    let wasEnhanced = (AXUIElementCopyAttributeValue(appElem, enhancedAttr, &enhancedVal) == .success) &&
                      ((enhancedVal as? Bool) == true)
    if wasEnhanced {
        AXUIElementSetAttributeValue(appElem, enhancedAttr, kCFBooleanFalse)
    }
    defer {
        if wasEnhanced {
            AXUIElementSetAttributeValue(appElem, enhancedAttr, kCFBooleanTrue)
        }
    }

    setAXPoint(winElem, rect.origin)
    setAXSize(winElem, rect.size)
    setAXPoint(winElem, rect.origin)

    if let actualSize = getAXSize(winElem, kAXSizeAttribute),
       abs(actualSize.width - rect.width) > 2 || abs(actualSize.height - rect.height) > 2 {
        setAXSize(winElem, rect.size)
        setAXPoint(winElem, rect.origin)
    }

    let finalPos = getAXPoint(winElem, kAXPositionAttribute) ?? .zero
    let finalSize = getAXSize(winElem, kAXSizeAttribute) ?? .zero
    log("Applied to \(app.localizedName ?? "?") -> target=(\(Int(rect.origin.x)),\(Int(rect.origin.y)) \(Int(rect.width))x\(Int(rect.height))) actual=(\(Int(finalPos.x)),\(Int(finalPos.y)) \(Int(finalSize.width))x\(Int(finalSize.height)))")
    return true
}

/// Save the front window's current position and size as the reference rect.
func captureReference(targetAppName: String? = nil, promptIfUntrusted: Bool = true) -> Bool {
    guard ensureTrusted(prompt: promptIfUntrusted) else { return false }

    guard let app = findApp(named: targetAppName) else {
        log("No target application found.")
        return false
    }
    if app.processIdentifier == ProcessInfo.processInfo.processIdentifier {
        log("The front app is Window43 itself; focus the window you want to capture first.")
        return false
    }
    guard let (_, winElem) = getTargetWindow(for: app),
          let pos = getAXPoint(winElem, kAXPositionAttribute),
          let size = getAXSize(winElem, kAXSizeAttribute) else {
        log("No accessible window for \(app.localizedName ?? "unknown").")
        return false
    }
    if isNativeFullScreen(winElem) {
        log("Window is in native full-screen; exit full-screen before capturing.")
        return false
    }
    guard size.width >= 100, size.height >= 100 else {
        log("Window is too small to be a sensible reference (\(Int(size.width))x\(Int(size.height))).")
        return false
    }
    guard let (screen, primaryHeight) = screenForWindow(winElem) else {
        log("No screen found.")
        return false
    }

    let sf = screen.frame
    var cfg = loadConfig()
    cfg.x = Double(round(pos.x - sf.minX))
    cfg.y = Double(round(pos.y - (primaryHeight - sf.maxY)))
    cfg.width = Double(round(size.width))
    cfg.height = Double(round(size.height))
    cfg.referenceScreen = ScreenSize(width: Double(round(sf.width)), height: Double(round(sf.height)))

    guard saveConfig(cfg) else { return false }
    log("Captured reference from \(app.localizedName ?? "?"): (\(Int(cfg.x)),\(Int(cfg.y)) \(Int(cfg.width))x\(Int(cfg.height))) on a \(Int(sf.width))x\(Int(sf.height)) screen -> \(configPath)")
    return true
}

func printConfig() {
    let cfg = loadConfig()
    let enc = JSONEncoder()
    enc.outputFormatting = [.prettyPrinted, .sortedKeys]
    if let data = try? enc.encode(cfg), let s = String(data: data, encoding: .utf8) {
        print("# config file: \(configPath) (\(FileManager.default.fileExists(atPath: configPath) ? "found" : "not found, using defaults"))")
        print(s)
    }
    for (i, s) in NSScreen.screens.enumerated() {
        print("# screen \(i): \(Int(s.frame.width))x\(Int(s.frame.height)), visible \(Int(s.visibleFrame.width))x\(Int(s.visibleFrame.height))")
    }
}

// MARK: - Hotkeys

func carbonModifiers(from hk: HotkeyConfig) -> UInt32 {
    var mods: UInt32 = 0
    if hk.control { mods |= UInt32(controlKey) }
    if hk.option  { mods |= UInt32(optionKey) }
    if hk.command { mods |= UInt32(cmdKey) }
    if hk.shift   { mods |= UInt32(shiftKey) }
    return mods
}

let hotkeySignature = OSType(0x5734334B) // 'W43K'
let snapHotkeyID: UInt32 = 1
let captureHotkeyID: UInt32 = 2

final class HotkeyDaemon: NSObject, NSApplicationDelegate {
    private var snapRef: EventHotKeyRef?
    private var captureRef: EventHotKeyRef?
    private var eventHandlerRef: EventHandlerRef?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let cfg = loadConfig()
        var eventType = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))

        let callback: EventHandlerUPP = { _, event, _ in
            var hkID = EventHotKeyID()
            GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID),
                              nil, MemoryLayout<EventHotKeyID>.size, nil, &hkID)
            let id = hkID.id
            DispatchQueue.main.async {
                if id == captureHotkeyID {
                    let ok = captureReference(targetAppName: nil, promptIfUntrusted: true)
                    if ok { NSSound(named: "Pop")?.play() } else { NSSound.beep() }
                } else {
                    _ = applyWindow43(targetAppName: nil, promptIfUntrusted: true)
                }
            }
            return noErr
        }

        let installStatus = InstallEventHandler(GetApplicationEventTarget(), callback, 1, &eventType, nil, &eventHandlerRef)

        let regStatus = RegisterEventHotKey(
            UInt32(cfg.hotkey.keyCode), carbonModifiers(from: cfg.hotkey),
            EventHotKeyID(signature: hotkeySignature, id: snapHotkeyID),
            GetApplicationEventTarget(), 0, &snapRef)

        var capStatus: OSStatus = 0
        if let cap = cfg.captureHotkey {
            capStatus = RegisterEventHotKey(
                UInt32(cap.keyCode), carbonModifiers(from: cap),
                EventHotKeyID(signature: hotkeySignature, id: captureHotkeyID),
                GetApplicationEventTarget(), 0, &captureRef)
        }

        log("Started Window43 (bundle=\(Bundle.main.bundleIdentifier ?? "nil"), installStatus=\(installStatus), snapStatus=\(regStatus), captureStatus=\(capStatus), trusted=\(AXIsProcessTrusted()))")
    }
}

// MARK: - Entry point

let usage = """
Window43 — snap the front window to a saved reference size/position.

Run without arguments to start the hotkey daemon.

  --apply [--app NAME]              snap once (NAME = app name or bundle id; default: front app)
  --capture [--app NAME] [--delay S] save a window's frame as the reference (default delay 0s;
                                    use --delay 3 from a terminal, then click the target window)
  --show                            print the effective config and the connected screens
  --check-trust                     print whether Accessibility permission is granted
  --help                            this text
"""

let args = CommandLine.arguments

func optionValue(_ name: String) -> String? {
    if let idx = args.firstIndex(of: name), idx + 1 < args.count { return args[idx + 1] }
    return nil
}

if args.contains("--help") || args.contains("-h") {
    print(usage)
    exit(0)
}

if args.contains("--apply") {
    let ok = applyWindow43(targetAppName: optionValue("--app"), promptIfUntrusted: false)
    exit(ok ? 0 : 1)
}

if args.contains("--capture") {
    if let d = optionValue("--delay"), let secs = Double(d), secs > 0 {
        Thread.sleep(forTimeInterval: secs)
    }
    let ok = captureReference(targetAppName: optionValue("--app"), promptIfUntrusted: false)
    exit(ok ? 0 : 1)
}

if args.contains("--show") {
    printConfig()
    exit(0)
}

if args.contains("--check-trust") {
    let trusted = AXIsProcessTrusted()
    print("trusted=\(trusted) bundle=\(Bundle.main.bundleIdentifier ?? "nil")")
    exit(trusted ? 0 : 1)
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = HotkeyDaemon()
app.delegate = delegate
app.run()
