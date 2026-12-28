package app.forge.phone;

import android.content.Context;
import android.content.SharedPreferences;
import java.nio.charset.StandardCharsets;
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
    private static final int FILE_ROUNDS = 40;
    private static final String UNREADABLE =
            "FORGE couldn't read what this phone sent. Update FORGE and this app.";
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
        send(context, WhatsAppFolder.allowed(context), Uploads.onWifi(context));
    }

    static void send(Context context, WhatsAppFolder folder, boolean wifi) {
        Pairing pairing = Pairing.load(context);
        Store store = Store.get(context);
        store.tidy(System.currentTimeMillis());
        if (pairing == null) return;
        Link link = new Link(context, pairing);
        String problem = null;
        try {
            List<Store.Saved> batch = store.next(AT_ONCE);
            // An empty delivery tells FORGE that the phone is still there.
            JSONArray files = deliver(context, link, batch);
            while (!batch.isEmpty()) {
                store.sent(batch, System.currentTimeMillis());
                batch = store.next(AT_ONCE);
                if (!batch.isEmpty()) files = deliver(context, link, batch);
            }
            if (folder != null && wifi) {
                Uploads uploads = new Uploads(context, link, folder);
                for (int round = 0; files.length() > 0 && round < FILE_ROUNDS; round++) {
                    for (int i = 0; i < files.length(); i++) uploads.wanted(files.getJSONObject(i));
                    files = deliver(context, link, List.of());
                }
                uploads.backup(store.picked());
            }
        } catch (Link.Problem e) {
            problem = e.getMessage();
        } catch (JSONException e) {
            problem = UNREADABLE;
        }
        SharedPreferences.Editor edit = Pairing.settings(context).edit();
        if (problem == null) edit.remove("problem").apply();
        else edit.putString("problem", problem).apply();
    }

    /** Returns the files that the PC would like to have. */
    private static JSONArray deliver(Context context, Link link, List<Store.Saved> batch)
            throws Link.Problem {
        JSONObject answer = link.ask("", counter -> delivery(batch, counter));
        if (!answer.optBoolean("ok")) {
            throw new Link.Problem(
                    answer.optString("reason").equals("disconnected")
                            ? "This phone was disconnected in FORGE. Scan a new code to connect it."
                            : UNREADABLE);
        }
        Pairing.settings(context).edit().putLong("sent_at", System.currentTimeMillis()).apply();
        JSONArray files = answer.optJSONArray("files");
        return files == null ? new JSONArray() : files;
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
}
