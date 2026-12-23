// THE EXTENSION'S LINE TO THE AGENT, IN SAFARI (the user, 2026-12-21: "safari是不是也要一个extension呢" - "你做吧").
//
// Safari starts no program of ours for an extension's messages, as Chrome, Edge and Firefox do
// (platform_layer/native_host.py): each `browser.runtime.sendNativeMessage` of background.js is handed to
// this, inside Safari's own sandbox. It hands the message on to the agent running on this computer - its own
// local API (POST /api/extension/message), with the installation's key - and gives back what the agent
// answered. Where the agent is and its key: the one file the agent writes for this
// (platform_layer/safari_extension.py `write_link`), the only file outside its sandbox it may read
// (its entitlements). Nothing goes anywhere but 127.0.0.1.
import Foundation
import SafariServices

/// Where the agent leaves its address and key for this, under the user's own home (not the sandbox's).
private func linkFile() -> URL {
    var home = NSHomeDirectory()
    if let entry = getpwuid(getuid()), let dir = entry.pointee.pw_dir {
        home = String(cString: dir)
    }
    return URL(fileURLWithPath: home)
        .appendingPathComponent("Library/Application Support/WaterMelon/safari_link.json")
}

private func said(_ error: String) -> [String: Any] {
    return ["ok": false, "error": error]
}

@objc(SafariWebExtensionHandler)
final class SafariWebExtensionHandler: NSObject, NSExtensionRequestHandling {
    func beginRequest(with context: NSExtensionContext) {
        let item = context.inputItems.first as? NSExtensionItem
        let message = item?.userInfo?[SFExtensionMessageKey]
        forward(message) { answer in
            let reply = NSExtensionItem()
            reply.userInfo = [SFExtensionMessageKey: answer]
            context.completeRequest(returningItems: [reply], completionHandler: nil)
        }
    }

    private func forward(_ message: Any?, done: @escaping ([String: Any]) -> Void) {
        guard let message = message, JSONSerialization.isValidJSONObject(["message": message]) else {
            done(said("not a message of the agent's")); return
        }
        guard let data = try? Data(contentsOf: linkFile()),
              let link = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let base = link["base"] as? String, let key = link["key"] as? String,
              let url = URL(string: base + "/api/extension/message") else {
            done(said("the agent is not running on this computer")); return
        }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 4)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(key, forHTTPHeaderField: "X-PA-Key")
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["message": message])
        URLSession.shared.dataTask(with: request) { body, _, error in
            if error != nil {
                done(said("the agent is not running on this computer")); return
            }
            if let body = body, let answer = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any] {
                done(answer)
            } else {
                done(said("the agent's answer could not be read"))
            }
        }.resume()
    }
}
