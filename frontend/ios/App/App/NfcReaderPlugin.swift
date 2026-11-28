import Capacitor
import CoreNFC
import UIKit

// Lee el número de serie de la tarjeta NFC del técnico con CoreNFC: el mismo plugin que en Android
// (android/.../NfcReaderPlugin.java), con la misma respuesta { serialNumber: "04:60:50:b0:8f:61:80" }.
// Necesita un iPhone 7 o posterior y la capacidad «NFC Tag Reading» (cuenta de Apple Developer de pago).
@objc(NfcReaderPlugin)
public class NfcReaderPlugin: CAPPlugin, CAPBridgedPlugin, NFCTagReaderSessionDelegate {
    public let identifier = "NfcReaderPlugin"
    public let jsName = "NfcReader"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "isAvailable", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "scan", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "stop", returnType: CAPPluginReturnPromise),
    ]

    private var session: NFCTagReaderSession?
    private var pending: CAPPluginCall?

    @objc func isAvailable(_ call: CAPPluginCall) {
        let available = NFCTagReaderSession.readingAvailable
        call.resolve(["available": available, "enabled": available])
    }

    // iOS muestra su propia hoja «Listo para escanear»; se cierra al leer la tarjeta o al cancelar.
    @objc func scan(_ call: CAPPluginCall) {
        guard NFCTagReaderSession.readingAvailable else {
            call.reject("NFC no disponible en este iPhone", "nfc_unavailable")
            return
        }
        pending?.reject("Lectura sustituida por otra", "nfc_cancelled")
        pending = call
        DispatchQueue.main.async {
            self.session?.invalidate()
            self.session = NFCTagReaderSession(pollingOption: [.iso14443, .iso15693], delegate: self, queue: nil)
            self.session?.alertMessage = "Acerca tu tarjeta de técnico a la parte superior del iPhone."
            self.session?.begin()
        }
    }

    @objc func stop(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            self.session?.invalidate()
            self.session = nil
        }
        pending?.reject("Lectura cancelada", "nfc_cancelled")
        pending = nil
        call.resolve()
    }

    public func tagReaderSessionDidBecomeActive(_ session: NFCTagReaderSession) {}

    // Fin de la sesión sin tarjeta: cancelada, tiempo agotado o error. Si ya se leyó, no queda nada pendiente.
    public func tagReaderSession(_ session: NFCTagReaderSession, didInvalidateWithError error: Error) {
        pending?.reject(error.localizedDescription, "nfc_cancelled")
        pending = nil
        self.session = nil
    }

    public func tagReaderSession(_ session: NFCTagReaderSession, didDetect tags: [NFCTag]) {
        guard let tag = tags.first else { return }
        session.connect(to: tag) { error in
            if error != nil {
                session.invalidate(errorMessage: "No se ha podido leer la tarjeta. Vuelve a intentarlo.")
                return
            }
            let id: Data
            switch tag {
            case .miFare(let card): id = card.identifier        // NTAG / MIFARE: las tarjetas de la demo
            case .iso7816(let card): id = card.identifier
            case .iso15693(let card): id = card.identifier
            case .feliCa(let card): id = card.currentIDm
            @unknown default:
                session.invalidate(errorMessage: "Tarjeta no compatible.")
                return
            }
            // Hexadecimal en minúsculas separado por ':', el mismo formato que Web NFC y Android.
            let serial = id.map { String(format: "%02x", $0) }.joined(separator: ":")
            self.pending?.resolve(["serialNumber": serial])
            self.pending = nil
            session.alertMessage = "Tarjeta leída"
            session.invalidate()
        }
    }
}
