package es.rodi.vision;

import android.app.Activity;
import android.nfc.NfcAdapter;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

// Lee el número de serie de la tarjeta NFC del técnico. Web NFC no existe dentro del WebView de la app.
@CapacitorPlugin(name = "NfcReader")
public class NfcReaderPlugin extends Plugin {
    private static final int FLAGS = NfcAdapter.FLAG_READER_NFC_A | NfcAdapter.FLAG_READER_NFC_B
            | NfcAdapter.FLAG_READER_NFC_F | NfcAdapter.FLAG_READER_NFC_V | NfcAdapter.FLAG_READER_SKIP_NDEF_CHECK;

    @PluginMethod
    public void isAvailable(PluginCall call) {
        NfcAdapter adapter = NfcAdapter.getDefaultAdapter(getContext());
        JSObject result = new JSObject();
        result.put("available", adapter != null);
        result.put("enabled", adapter != null && adapter.isEnabled());
        call.resolve(result);
    }

    // Espera una tarjeta y devuelve su UID en hexadecimal en minúsculas separado por ':', el mismo formato que Web NFC.
    @PluginMethod
    public void scan(PluginCall call) {
        Activity activity = getActivity();
        NfcAdapter adapter = NfcAdapter.getDefaultAdapter(activity);
        if (adapter == null || !adapter.isEnabled()) {
            call.reject("NFC no disponible o desactivado", "nfc_unavailable");
            return;
        }
        // enableReaderMode y disableReaderMode tienen que ir en el hilo principal.
        activity.runOnUiThread(() -> adapter.enableReaderMode(activity, tag -> {
            activity.runOnUiThread(() -> adapter.disableReaderMode(activity));
            JSObject result = new JSObject();
            result.put("serialNumber", toHex(tag.getId()));
            call.resolve(result);
        }, FLAGS, null));
    }

    @PluginMethod
    public void stop(PluginCall call) {
        Activity activity = getActivity();
        NfcAdapter adapter = NfcAdapter.getDefaultAdapter(activity);
        if (adapter != null) activity.runOnUiThread(() -> adapter.disableReaderMode(activity));
        call.resolve();
    }

    private static String toHex(byte[] id) {
        StringBuilder hex = new StringBuilder();
        for (int i = 0; i < id.length; i++) {
            if (i > 0) hex.append(':');
            hex.append(String.format("%02x", id[i]));
        }
        return hex.toString();
    }
}
