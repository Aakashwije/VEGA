import Foundation

/// Whether this app may read a file in a protected folder (Documents, Desktop, Downloads).
///
/// The first time an app reads one, macOS asks the user, and the read that triggered
/// the prompt blocks until they answer. `check` does that read on a background thread,
/// so the caller can stay responsive and say what it's waiting for.
public enum FolderAccess: Sendable, Equatable {
    case granted
    case denied

    /// Reads `url` on a background thread; returns once macOS lets the read through or refuses it.
    /// A missing file isn't an access problem, so it counts as granted.
    public static func check(_ url: URL) async -> FolderAccess {
        await withCheckedContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                continuation.resume(returning: read(url))
            }
        }
    }

    /// The blocking read itself.
    public static func read(_ url: URL) -> FolderAccess {
        let fd = open(url.path, O_RDONLY)
        if fd >= 0 {
            close(fd)
            return .granted
        }
        return errno == EPERM || errno == EACCES ? .denied : .granted
    }

    /// System Settings › Privacy & Security › Files and Folders.
    public static let settingsURL = URL(
        string: "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders")!
}
