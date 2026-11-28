package es.rodi.vision;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(NfcReaderPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
