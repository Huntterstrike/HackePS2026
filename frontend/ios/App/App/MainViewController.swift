import Capacitor

// Registra los plugins propios de la app (en Android lo hace MainActivity.java).
class MainViewController: CAPBridgeViewController {
    override open func capacitorDidLoad() {
        bridge?.registerPluginInstance(NfcReaderPlugin())
    }
}
