package app.forge.phone;

import android.content.Context;
import android.content.SharedPreferences;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** What the phone learned from the code on the PC's screen. */
final class Pairing {
    private static final String FORMAT = "forge-phone:1:";
    private static final Pattern ID = Pattern.compile("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}");
    private static final Pattern ADDRESS =
            Pattern.compile("[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?:\\d{1,5}");

    final String workspace;
    final String phone;
    final byte[] key;
    final List<String> addresses;

    private Pairing(String workspace, String phone, byte[] key, List<String> addresses) {
        this.workspace = workspace;
        this.phone = phone;
        this.key = key;
        this.addresses = addresses;
    }

    Envelope envelope() {
        return new Envelope(key, workspace, phone);
    }

    String path() {
        return "/api/v1/phone/" + workspace + "/" + phone;
    }

    static boolean isAddress(String value) {
        return ADDRESS.matcher(value).matches();
    }

    /** Null when this isn't a code from the Today page. */
    static Pairing read(String code) {
        if (code == null || !code.trim().startsWith(FORMAT)) return null;
        try {
            byte[] details = Base64.getUrlDecoder().decode(code.trim().substring(FORMAT.length()));
            JSONObject found = new JSONObject(new String(details, StandardCharsets.UTF_8));
            byte[] key = Base64.getUrlDecoder().decode(found.getString("k"));
            String workspace = found.getString("w");
            String phone = found.getString("p");
            JSONArray given = found.getJSONArray("a");
            List<String> addresses = new ArrayList<>();
            for (int i = 0; i < given.length(); i++) {
                if (isAddress(given.getString(i))) addresses.add(given.getString(i));
            }
            boolean good =
                    key.length == 32
                            && ID.matcher(workspace).matches()
                            && ID.matcher(phone).matches()
                            && !addresses.isEmpty();
            return good ? new Pairing(workspace, phone, key, addresses) : null;
        } catch (JSONException | IllegalArgumentException e) {
            return null;
        }
    }

    static void save(Context context, String code) throws GeneralSecurityException {
        settings(context).edit().putString("code", Vault.lock(code.trim())).remove("problem").apply();
    }

    static Pairing load(Context context) {
        String locked = settings(context).getString("code", null);
        if (locked == null) return null;
        try {
            return read(Vault.unlock(locked));
        } catch (GeneralSecurityException e) {
            return null; // the phone's key store was reset, so the code must be scanned again
        }
    }

    static void forget(Context context) {
        settings(context).edit().clear().apply();
    }

    static SharedPreferences settings(Context context) {
        return context.getSharedPreferences("forge", Context.MODE_PRIVATE);
    }
}
