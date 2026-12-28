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
import org.json.JSONException;
import org.json.JSONObject;

/** The sealed way to the PC, at whichever of its addresses answers. */
final class Link {
    private static final int LARGEST_ANSWER = 256 * 1024;

    /** The message is for the user. */
    static final class Problem extends Exception {
        Problem(String message) {
            super(message);
        }
    }

    /** Makes the text to send. Each try needs a higher number. */
    interface Request {
        byte[] with(long counter) throws JSONException;
    }

    private final Pairing pairing;
    private final SharedPreferences settings;

    Link(Context context, Pairing pairing) {
        this.pairing = pairing;
        this.settings = Pairing.settings(context);
    }

    /** What the PC said, when it is the paired one. {@code ok} can still be false. */
    JSONObject ask(String path, Request request) throws Problem {
        String problem = "Your PC can't be reached. Messages wait here until it can.";
        for (String address : addresses()) {
            try {
                JSONObject answer = once(address, path, request);
                if (answer.optString("reason").equals("old")) {
                    // The phone's clock went back: go on from the PC's number.
                    settings.edit().putLong("counter", answer.getLong("counter")).commit();
                    answer = once(address, path, request);
                }
                settings.edit().putString("worked", address).apply();
                return answer;
            } catch (GeneralSecurityException | JSONException e) {
                problem = "Your FORGE did not answer at " + address + ". If this stays, scan a new code.";
            } catch (IOException e) {
                // Not there: try the next address.
            }
        }
        throw new Problem(problem);
    }

    private List<String> addresses() {
        List<String> all = new ArrayList<>(pairing.addresses);
        String typed = settings.getString("address", null);
        if (typed != null) all.add(0, typed);
        String last = settings.getString("worked", null);
        if (last != null && all.remove(last)) all.add(0, last);
        return all;
    }

    private JSONObject once(String address, String path, Request request)
            throws GeneralSecurityException, JSONException, IOException {
        long counter = Math.max(settings.getLong("counter", 0) + 1, System.currentTimeMillis());
        settings.edit().putLong("counter", counter).commit();
        byte[] body = pairing.envelope().seal(request.with(counter));
        byte[] answer = post("http://" + address + pairing.path() + path, body);
        return new JSONObject(
                new String(pairing.envelope().open(body, answer), StandardCharsets.UTF_8));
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
