package com.toutic.jarvisneo2;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.Bundle;
import android.view.KeyEvent;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.io.ByteArrayOutputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;

public class MainActivity extends Activity {
    private WebView wv;
    private SharedPreferences prefs;
    private volatile boolean recording = false;

    @SuppressLint("SetJavaScriptEnabled")
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getSharedPreferences("jarvis", MODE_PRIVATE);
        wv = new WebView(this);
        setContentView(wv);
        WebSettings s = wv.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        wv.setWebViewClient(new WebViewClient() {
            @Override public void onReceivedError(WebView v, int c, String d, String u) {
                if (u != null && !u.startsWith("file:")) setup();
            }
        });
        wv.addJavascriptInterface(new Liaison(), "Liaison");
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 7);
        }
        String addr = prefs.getString("server", "");
        if (addr.isEmpty()) setup(); else wv.loadUrl("http://" + addr + "/");
    }

    private void setup() {
        wv.loadUrl("file:///android_asset/app.html?saved=" + prefs.getString("server", ""));
    }

    private class Liaison {
        @JavascriptInterface public void save(String addr) {
            prefs.edit().putString("server", addr == null ? "" : addr.trim()).apply();
        }
        @JavascriptInterface public boolean micOk() {
            return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        }
        @JavascriptInterface public boolean recStart() {
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 7);
                return false;
            }
            if (recording) return true;
            recording = true;
            final String addr = prefs.getString("server", "");
            new Thread(new Runnable() { public void run() {
                try {
                    int min = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
                    AudioRecord ar = new AudioRecord(MediaRecorder.AudioSource.MIC, 16000,
                        AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(min, 8192));
                    ar.startRecording();
                    ByteArrayOutputStream buf = new ByteArrayOutputStream();
                    short[] tmp = new short[1600];
                    long start = System.currentTimeMillis();
                    while (recording && System.currentTimeMillis() - start < 30000) {
                        int n = ar.read(tmp, 0, tmp.length);
                        if (n > 0) {
                            ByteBuffer bb = ByteBuffer.allocate(n * 2).order(ByteOrder.LITTLE_ENDIAN);
                            for (int i = 0; i < n; i++) bb.putShort(tmp[i]);
                            buf.write(bb.array(), 0, n * 2);
                        }
                    }
                    try { ar.stop(); } catch (Exception e) {}
                    ar.release();
                    byte[] pcm = buf.toByteArray();
                    if (pcm.length > 2000) post(addr, wav(pcm));
                } catch (Exception e) {}
            }}).start();
            return true;
        }
        @JavascriptInterface public void recStop() { recording = false; }
    }

    private static byte[] wav(byte[] pcm) {
        int total = 44 + pcm.length;
        ByteBuffer h = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN);
        h.put((byte)'R'); h.put((byte)'I'); h.put((byte)'F'); h.put((byte)'F');
        h.putInt(total - 8);
        h.put((byte)'W'); h.put((byte)'A'); h.put((byte)'V'); h.put((byte)'E');
        h.put((byte)'f'); h.put((byte)'m'); h.put((byte)'t'); h.put((byte)' ');
        h.putInt(16); h.putShort((short)1); h.putShort((short)1);
        h.putInt(16000); h.putInt(32000); h.putShort((short)2); h.putShort((short)16);
        h.put((byte)'d'); h.put((byte)'a'); h.put((byte)'t'); h.put((byte)'a');
        h.putInt(pcm.length);
        byte[] out = new byte[total];
        System.arraycopy(h.array(), 0, out, 0, 44);
        System.arraycopy(pcm, 0, out, 44, pcm.length);
        return out;
    }

    private static void post(String addr, byte[] wav) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL("http://" + addr + "/api/parle/audio").openConnection();
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "audio/wav");
            c.setFixedLengthStreamingMode(wav.length);
            c.setConnectTimeout(4000);
            c.setReadTimeout(8000);
            OutputStream os = c.getOutputStream();
            os.write(wav);
            os.flush();
            os.close();
            c.getResponseCode();
        } catch (Exception e) {
        } finally {
            if (c != null) c.disconnect();
        }
    }

    @Override public boolean onKeyDown(int k, KeyEvent e) {
        if (k == KeyEvent.KEYCODE_BACK && wv != null && wv.canGoBack() && !wv.getUrl().startsWith("file:")) {
            wv.goBack(); return true;
        }
        return super.onKeyDown(k, e);
    }
}
