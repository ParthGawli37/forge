package app.forge.phone;

import android.content.Context;
import android.content.SharedPreferences;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.ArrayList;
import java.util.List;
import java.util.TimeZone;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Sends waiting messages to the PC. They stay on the phone until the PC says it has them. */
final class Sender {
    private static final int AT_ONCE = 100; // plus as many older ones for context
    private static final int LARGEST_ANSWER = 64 * 1024;
    private static final ExecutorService ONE = Executors.newSingleThreadExecutor();

    private Sender() {}

    /** Runs in the background, one delivery at a time. */
    static void sendSoon(Context context, Runnable after) {
        Context app = context.getApplicationContext();
        ONE.execute(
                () -> {
                    try {
                        send(app);
                    } finally {
                        if (after != null) after.run();
                    }
                });
    }

    static void send(Context context) {
        Pairing pairing = Pairing.load(context);
        Store store = Store.get(context);
        store.tidy(System.currentTimeMillis());
        if (pairing == null) return;
        List<Store.Saved> batch = store.next(AT_ONCE);
        // An empty delivery tells FORGE that the phone is still there.
        String problem = deliver(context, pairing, batch);
        while (problem == null && !batch.isEmpty()) {
            store.sent(batch, System.currentTimeMillis());
            batch = store.next(AT_ONCE);
            if (!batch.isEmpty()) problem = deliver(context, pairing, batch);
        }
        SharedPreferences.Editor edit = Pairing.settings(context).edit();
        if (problem == null) edit.remove("problem").apply();
        else edit.putString("problem", problem).apply();
    }

    /** Null when the PC has the messages, or else what to tell the user. */
    private static String deliver(Context context, Pairing pairing, List<Store.Saved> batch) {
        SharedPreferences settings = Pairing.settings(context);
        String problem = "Your PC can't be reached. Messages wait here until it can.";
        List<String> addresses = new ArrayList<>(pairing.addresses);
        String typed = settings.getString("address", null);
        if (typed != null) addresses.add(0, typed);
        String last = settings.getString("worked", null);
        if (last != null && addresses.remove(last)) addresses.add(0, last);
        for (String address : addresses) {
            for (int attempt = 0; attempt < 2; attempt++) {
                try {
                    long counter = Math.max(settings.getLong("counter", 0) + 1, System.currentTimeMillis());
                    settings.edit().putLong("counter", counter).commit();
                    byte[] body = pairing.envelope().seal(delivery(batch, counter));
                    byte[] answer = post("http://" + address + pairing.path(), body);
                    JSONObject read =
                            new JSONObject(
                                    new String(
                                            pairing.envelope().open(body, answer),
                                            StandardCharsets.UTF_8));
                    if (read.getBoolean("ok")) {
                        settings.edit()
                                .putString("worked", address)
                                .putLong("sent_at", System.currentTimeMillis())
                                .apply();
                        return null;
                    }
                    switch (read.optString("reason")) {
                        case "old" -> { // the phone's clock went back: go on from the PC's number
                            settings.edit().putLong("counter", read.getLong("counter")).commit();
                            continue;
                        }
                        case "disconnected" -> {
                            return "This phone was disconnected in FORGE. Scan a new code to connect it.";
                        }
                        default -> {
                            return "FORGE couldn't read what this phone sent. Update FORGE and this app.";
                        }
                    }
                } catch (GeneralSecurityException | JSONException e) {
                    problem = "Your FORGE did not answer at " + address + ". If this stays, scan a new code.";
                } catch (IOException e) {
                    // Not there: try the next address.
                }
                break;
            }
        }
        return problem;
    }

    static byte[] delivery(List<Store.Saved> batch, long counter) throws JSONException {
        JSONArray messages = new JSONArray();
        for (Store.Saved s : batch) {
            Message m = s.message();
            messages.put(
                    new JSONObject()
                            .put("chat", m.chat())
                            .put("group", m.group())
                            .put("author", m.author())
                            .put("text", m.text())
                            .put("at", m.at())
                            .put("nth", s.nth())
                            .put("old", s.old()));
        }
        return new JSONObject()
                .put("counter", counter)
                .put("zone", TimeZone.getDefault().getID())
                .put("messages", messages)
                .toString()
                .getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] post(String url, byte[] body) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        try {
            connection.setConnectTimeout(4_000);
            connection.setReadTimeout(30_000);
            connection.setInstanceFollowRedirects(false);
            connection.setRequestMethod("POST");
            connection.setRequestProperty("Content-Type", "application/octet-stream");
            connection.setDoOutput(true);
            connection.setFixedLengthStreamingMode(body.length);
            try (OutputStream out = connection.getOutputStream()) {
                out.write(body);
            }
            if (connection.getResponseCode() >= 500) throw new IOException("FORGE is starting");
            if (connection.getResponseCode() != 200) return new byte[0]; // opening it fails
            try (InputStream in = connection.getInputStream()) {
                ByteArrayOutputStream answer = new ByteArrayOutputStream();
                byte[] part = new byte[8192];
                for (int n; (n = in.read(part)) > 0 && answer.size() < LARGEST_ANSWER; )
                    answer.write(part, 0, n);
                return answer.toByteArray();
            }
        } finally {
            connection.disconnect();
        }
    }
}
