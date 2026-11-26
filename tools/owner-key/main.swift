// obai-owner-key — the project owner's Secure Enclave signing key.
//
// The private key never leaves the Secure Enclave. The key file only holds an
// SE-wrapped blob that is useless on another Mac. Every signature requires user
// presence (Touch ID, or the login password as fallback), so no process can sign
// without the owner physically confirming.
//
//   obai-owner-key create --key FILE          create a key (no prompt); prints the public key JSON
//   obai-owner-key public --key FILE          print the public key JSON
//   obai-owner-key sign   --key FILE --reason TEXT   sign stdin bytes; prints {"signature": base64 DER}
//
// Output is JSON on stdout; errors are JSON on stderr with a non-zero exit.
import CryptoKit
import Foundation
import LocalAuthentication
import Security

func fail(_ code: String, _ message: String, _ status: Int32 = 2) -> Never {
    let obj = ["error": code, "message": message]
    if let d = try? JSONSerialization.data(withJSONObject: obj) {
        FileHandle.standardError.write(d)
        FileHandle.standardError.write("\n".data(using: .utf8)!)
    }
    exit(status)
}

func emit(_ obj: [String: Any]) {
    guard let d = try? JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys]) else { exit(3) }
    FileHandle.standardOutput.write(d)
    FileHandle.standardOutput.write("\n".data(using: .utf8)!)
}

func arg(_ name: String) -> String? {
    let a = CommandLine.arguments
    guard let i = a.firstIndex(of: name), i + 1 < a.count else { return nil }
    return a[i + 1]
}

func publicJSON(_ key: P256.Signing.PublicKey) -> [String: Any] {
    return ["public_key": key.x963Representation.base64EncodedString(),
            "algorithm": "ecdsa-p256-sha256", "origin": "secure-enclave", "presence": "user-presence"]
}

func loadKey(_ path: String, context: LAContext? = nil) -> SecureEnclave.P256.Signing.PrivateKey {
    guard let raw = FileManager.default.contents(atPath: path),
          let obj = try? JSONSerialization.jsonObject(with: raw) as? [String: Any],
          let b64 = obj["key_blob"] as? String, let blob = Data(base64Encoded: b64) else {
        fail("not_found", "no owner key at \(path); run `obai owner create-key`")
    }
    do {
        return try SecureEnclave.P256.Signing.PrivateKey(dataRepresentation: blob, authenticationContext: context)
    } catch {
        fail("key_unusable", "the owner key cannot be used on this Mac: \(error)")
    }
}

guard CommandLine.arguments.count >= 2 else { fail("usage", "usage: obai-owner-key create|public|sign --key FILE") }
guard SecureEnclave.isAvailable else { fail("unavailable", "this Mac has no Secure Enclave") }
guard let keyPath = arg("--key") else { fail("usage", "--key FILE is required") }

switch CommandLine.arguments[1] {
case "create":
    if FileManager.default.fileExists(atPath: keyPath) {
        fail("conflict", "an owner key already exists at \(keyPath); it is never overwritten")
    }
    var err: Unmanaged<CFError>?
    guard let ac = SecAccessControlCreateWithFlags(nil, kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
                                                   [.privateKeyUsage, .userPresence], &err) else {
        fail("unavailable", "cannot create access control")
    }
    do {
        let key = try SecureEnclave.P256.Signing.PrivateKey(accessControl: ac)
        var obj = publicJSON(key.publicKey)
        obj["key_blob"] = key.dataRepresentation.base64EncodedString()
        obj["note"] = "Secure Enclave-wrapped OntologyBuilder owner key. Useless on any other Mac."
        let dir = (keyPath as NSString).deletingLastPathComponent
        try FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let data = try JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys, .prettyPrinted])
        guard FileManager.default.createFile(atPath: keyPath, contents: data,
                                             attributes: [.posixPermissions: 0o600]) else {
            fail("io", "cannot write \(keyPath)")
        }
        emit(publicJSON(key.publicKey))
    } catch {
        fail("unavailable", "Secure Enclave key creation failed: \(error)")
    }
case "public":
    emit(publicJSON(loadKey(keyPath).publicKey))
case "sign":
    guard let reason = arg("--reason"), !reason.isEmpty else { fail("usage", "--reason TEXT is required") }
    let message = FileHandle.standardInput.readDataToEndOfFile()
    guard !message.isEmpty else { fail("usage", "nothing to sign on stdin") }
    let ctx = LAContext()
    ctx.localizedReason = reason
    let key = loadKey(keyPath, context: ctx)
    do {
        let sig = try key.signature(for: message)  // SHA-256 of the message, ECDSA P-256; prompts for presence
        emit(["signature": sig.derRepresentation.base64EncodedString()])
    } catch {
        fail("presence_denied", "the owner did not confirm (cancelled or failed): \(error)", 4)
    }
default:
    fail("usage", "unknown command \(CommandLine.arguments[1])")
}
