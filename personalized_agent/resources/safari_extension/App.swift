// THE APPLICATION THE SAFARI EXTENSION COMES IN (Safari takes an extension only inside an application). Opened, it
// opens Safari's Settings at the extension - where the user turns it on - and is gone; it shows no window of its own.
// Settings > General's Safari row opens it (platform_layer/safari_extension.py `open_settings`).
import Foundation
import SafariServices

let extensionId = (Bundle.main.object(forInfoDictionaryKey: "WMExtensionIdentifier") as? String) ?? ""
let finished = DispatchSemaphore(value: 0)
SFSafariApplication.showPreferencesForExtension(withIdentifier: extensionId) { _ in
    finished.signal()
}
_ = finished.wait(timeout: .now() + 10)
exit(0)
