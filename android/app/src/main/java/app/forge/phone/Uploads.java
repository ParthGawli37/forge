package app.forge.phone;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.TimeZone;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Sends WhatsApp's nightly backup, which only the PC can open, and documents the PC asks for. A
 * file goes in parts, and goes on where it stopped.
 */
final class Uploads {
    static final int PART = 1024 * 1024;
    private static final long LARGEST_FILE = 200L * 1024 * 1024;
    // WhatsApp may still be writing a backup that changed just now.
    private static final long SETTLED = TimeUnit.MINUTES.toMillis(3);
    private static final String BACKUP = "Databases/msgstore.db.crypt15";
    private static final String CONTACTS = "Backups/wa.db.crypt15";

    private final Link link;
    private final WhatsAppFolder folder;
    private final SharedPreferences settings;

    Uploads(Context context, Link link, WhatsAppFolder folder) {
        this.link = link;
        this.folder = folder;
        this.settings = Pairing.settings(context);
    }

    static boolean onWifi(Context context) {
        ConnectivityManager network = context.getSystemService(ConnectivityManager.class);
        return network.getActiveNetwork() != null && !network.isActiveNetworkMetered();
    }

    /** Send a backup that the PC doesn't have yet. */
    void backup(List<String> chats) throws Link.Problem {
        WhatsAppFolder.Found backup = folder.find(BACKUP);
        if (backup == null) {
            note("There is no encrypted backup in WhatsApp's folder. Turn it on in WhatsApp.");
            return;
        }
        String stamp = stamp(backup);
        if (chats.isEmpty() || stamp.equals(settings.getString("backup_stamp", null))) return;
        if (System.currentTimeMillis() - backup.changedAt() < SETTLED) return;
        try {
            WhatsAppFolder.Found contacts = folder.find(CONTACTS);
            String problem = null;
            if (contacts != null) problem = send("contacts", stamp(contacts), contacts, chats);
            if (problem == null) problem = send("backup", stamp, backup, chats);
            if (problem == null) {
                settings.edit()
                        .putString("backup_stamp", stamp)
                        .putLong("backup_sent_at", System.currentTimeMillis())
                        .remove("backup_note")
                        .apply();
            } else {
                note(
                        problem.equals("no_key")
                                ? "FORGE on your PC doesn't have the 64-digit key yet."
                                : "FORGE did not take the backup.");
            }
        } catch (IOException e) {
            note("The backup could not be read. It will be tried again.");
        }
    }

    /** A document or picture the PC asks for, because a message that needs the user came with it. */
    void wanted(JSONObject file) throws Link.Problem, JSONException {
        String key = file.getString("key");
        WhatsAppFolder.Found found = null;
        if (!file.isNull("path")) found = folder.find(file.getString("path"));
        String name = file.getString("name");
        for (String place : new String[] {"WhatsApp Documents", "WhatsApp Business Documents"}) {
            if (found == null && !name.contains("/")) found = folder.find("Media/" + place + "/" + name);
        }
        try {
            if (found != null && found.size() > 0 && found.size() <= LARGEST_FILE) {
                send("file", key, found, List.of());
                return;
            }
        } catch (IOException e) {
            // Say that it isn't there.
        }
        part("file", key, 0, 0, new byte[0], List.of());
    }

    private static String stamp(WhatsAppFolder.Found file) {
        return file.changedAt() + "-" + file.size();
    }

    private void note(String words) {
        settings.edit().putString("backup_note", words).apply();
    }

    /** Null when all of it arrived, or else the PC's reason. */
    private String send(String kind, String stamp, WhatsAppFolder.Found file, List<String> chats)
            throws IOException, Link.Problem {
        JSONObject answer = part(kind, stamp, file.size(), 0, new byte[0], chats);
        if (!answer.optBoolean("ok")) return answer.optString("reason");
        long at = answer.optLong("have");
        try (InputStream in = folder.open(file)) {
            for (long left = at; left > 0; ) {
                long skipped = in.skip(left);
                if (skipped <= 0) throw new IOException("the file got shorter");
                left -= skipped;
            }
            while (at < file.size()) {
                byte[] data = new byte[(int) Math.min(PART, file.size() - at)];
                new DataInputStream(in).readFully(data);
                answer = part(kind, stamp, file.size(), at, data, chats);
                if (!answer.optBoolean("ok")) return answer.optString("reason");
                at += data.length;
                if (answer.optLong("have") != at) throw new IOException("the PC lost its place");
            }
        }
        return null;
    }

    private JSONObject part(
            String kind, String stamp, long size, long offset, byte[] data, List<String> chats)
            throws Link.Problem {
        return link.ask(
                "/part",
                counter -> {
                    JSONObject head =
                            new JSONObject()
                                    .put("counter", counter)
                                    .put("kind", kind)
                                    .put("stamp", stamp)
                                    .put("size", size)
                                    .put("offset", offset)
                                    .put("zone", TimeZone.getDefault().getID())
                                    .put("chats", new JSONArray(chats));
                    byte[] line = (head + "\n").getBytes(StandardCharsets.UTF_8);
                    byte[] all = Arrays.copyOf(line, line.length + data.length);
                    System.arraycopy(data, 0, all, line.length, data.length);
                    return all;
                });
    }
}
