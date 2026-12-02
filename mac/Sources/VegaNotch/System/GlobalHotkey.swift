import Carbon
import Foundation

/// Registers a global system hotkey via Carbon HIToolbox (`⌥Space` by default)
/// without requiring Accessibility permissions.
@MainActor
public final class GlobalHotkey {
    /// FourCharCode `"VEGA"` (`0x56454741`) used to tag VEGA's Carbon hotkey events.
    private nonisolated static let signature: OSType = 0x56454741

    private static var nextIdentifier: UInt32 = 1
    private static var handlers: [UInt32: @MainActor () -> Void] = [:]

    private final class CarbonHandles: @unchecked Sendable {
        let id: UInt32
        var hotKeyRef: EventHotKeyRef?
        var eventHandlerRef: EventHandlerRef?

        init(id: UInt32) {
            self.id = id
        }

        func unregister() {
            if let hotKeyRef {
                UnregisterEventHotKey(hotKeyRef)
                self.hotKeyRef = nil
            }
            if let eventHandlerRef {
                RemoveEventHandler(eventHandlerRef)
                self.eventHandlerRef = nil
            }
        }
    }

    private let handles: CarbonHandles
    public private(set) var isRegistered: Bool = false

    /// Registers a global hotkey. Defaults to `⌥Space` (`optionKey` + `kVK_Space`).
    public init(
        keyCode: UInt32 = UInt32(kVK_Space),
        modifiers: UInt32 = UInt32(optionKey),
        onTrigger: @escaping @MainActor () -> Void
    ) {
        let id = Self.nextIdentifier
        Self.nextIdentifier &+= 1
        self.handles = CarbonHandles(id: id)

        Self.handlers[id] = onTrigger
        register(keyCode: keyCode, modifiers: modifiers)
    }

    deinit {
        let handles = self.handles
        let id = handles.id
        Task { @MainActor in
            handles.unregister()
            GlobalHotkey.handlers.removeValue(forKey: id)
        }
    }

    /// Unregisters the global hotkey and removes its Carbon event handler.
    public func unregister() {
        handles.unregister()
        Self.handlers.removeValue(forKey: handles.id)
        isRegistered = false
    }

    private func register(keyCode: UInt32, modifiers: UInt32) {
        var eventType = EventTypeSpec(
            eventClass: OSType(kEventClassKeyboard),
            eventKind: UInt32(kEventHotKeyPressed)
        )

        let callback: EventHandlerUPP = { _, event, _ in
            guard let event else { return OSStatus(eventNotHandledErr) }

            var hotKeyID = EventHotKeyID()
            let status = GetEventParameter(
                event,
                EventParamName(kEventParamDirectObject),
                EventParamType(typeEventHotKeyID),
                nil,
                MemoryLayout<EventHotKeyID>.size,
                nil,
                &hotKeyID
            )

            guard status == noErr, hotKeyID.signature == GlobalHotkey.signature else {
                return OSStatus(eventNotHandledErr)
            }

            let triggeredID = hotKeyID.id
            Task { @MainActor in
                GlobalHotkey.dispatch(id: triggeredID)
            }
            return noErr
        }

        var handlerRef: EventHandlerRef?
        let installStatus = InstallEventHandler(
            GetApplicationEventTarget(),
            callback,
            1,
            &eventType,
            nil,
            &handlerRef
        )

        guard installStatus == noErr, let handlerRef else {
            Self.handlers.removeValue(forKey: handles.id)
            return
        }
        handles.eventHandlerRef = handlerRef

        let hotKeyID = EventHotKeyID(signature: Self.signature, id: handles.id)
        var hotKeyRef: EventHotKeyRef?
        let registerStatus = RegisterEventHotKey(
            keyCode,
            modifiers,
            hotKeyID,
            GetApplicationEventTarget(),
            0,
            &hotKeyRef
        )

        guard registerStatus == noErr, let hotKeyRef else {
            handles.unregister()
            Self.handlers.removeValue(forKey: handles.id)
            return
        }

        handles.hotKeyRef = hotKeyRef
        isRegistered = true
    }

    private static func dispatch(id: UInt32) {
        handlers[id]?()
    }
}
