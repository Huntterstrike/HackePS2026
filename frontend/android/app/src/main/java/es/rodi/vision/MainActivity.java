package es.rodi.vision;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(NfcReaderPlugin.class);
        super.onCreate(savedInstanceState);
        // Guía por voz: los audios suenan solos (tras subir una foto o al acabar el dictado), no tras un toque.
        getBridge().getWebView().getSettings().setMediaPlaybackRequiresUserGesture(false);
    }
}
