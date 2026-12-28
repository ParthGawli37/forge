package app.forge.phone;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.NotificationManager;
import android.content.ComponentName;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.text.format.DateUtils;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import com.google.zxing.integration.android.IntentIntegrator;
import com.google.zxing.integration.android.IntentResult;
import java.security.GeneralSecurityException;
import java.util.List;

/** The only screen: what is still to set up, which chats go to the PC, and if that works. */
public final class MainActivity extends Activity {
    private LinearLayout page;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        int gap = dp(20);
        page.setPadding(gap, gap, gap, gap);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(page);
        scroll.setOnApplyWindowInsetsListener(
                (view, insets) -> {
                    android.graphics.Insets bars =
                            insets.getInsets(
                                    WindowInsets.Type.systemBars()
                                            | WindowInsets.Type.displayCutout()
                                            | WindowInsets.Type.ime());
                    view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                    return insets;
                });
        setContentView(scroll);
    }

    @Override
    protected void onResume() {
        super.onResume();
        show();
    }

    private void show() {
        page.removeAllViews();
        boolean allowed = canReadNotifications();
        Pairing pairing = Pairing.load(this);
        Store store = Store.get(this);

        heading("FORGE Phone");
        text("Sends new WhatsApp messages from the chats you pick to FORGE on your PC, and nowhere else.");

        heading("1. Let it read notifications");
        if (allowed) {
            text("Done. It looks only at WhatsApp's notifications.");
        } else {
            text("Android asks for this once. This app looks only at WhatsApp's notifications.");
            text(
                    "If the switch is greyed out: open this app's page in Android's settings, tap the"
                            + " three dots, choose Allow restricted settings, and come back.");
            button("Open the setting", v -> openNotificationSetting());
            button("Open this app's page", v -> openAppPage());
        }

        heading("2. Connect it to your PC");
        if (pairing == null) {
            text("On your PC, open FORGE's Today page and choose Connect a phone.");
            button("Scan code", v -> scan());
        } else {
            status(store);
            button("Send now", v -> sendAndShow());
            button("Change PC address", v -> askAddress());
            button("Disconnect", v -> confirmDisconnect());
        }

        heading("3. Pick the chats");
        List<Store.Chat> chats = store.chats();
        if (chats.isEmpty())
            text("Chats appear here when their next message arrives. Muted chats may not show up.");
        else text("Only new messages of ticked chats are sent. Of other chats this app keeps only the name.");
        for (Store.Chat chat : chats) {
            CheckBox box = new CheckBox(this);
            box.setText(chat.group() ? chat.name() : chat.name() + " (personal chat)");
            box.setChecked(chat.picked());
            box.setMinHeight(dp(48));
            box.setOnCheckedChangeListener(
                    (view, picked) -> {
                        store.pick(chat.name(), picked);
                        if (picked) WhatsAppListener.lookAgain(this);
                    });
            page.addView(box);
        }

        heading("If messages stop arriving");
        text(
                "Set this app's battery use to Unrestricted, so Android doesn't stop it. Messages you"
                        + " read at once, or that WhatsApp shows no notification for, can't be seen here.");
        button("Open this app's page", v -> openAppPage());
    }

    private void status(Store store) {
        SharedPreferences settings = Pairing.settings(this);
        String problem = settings.getString("problem", null);
        long sentAt = settings.getLong("sent_at", 0);
        int waiting = store.waiting();
        if (problem != null) text(problem);
        if (sentAt > 0) text("Last reached your PC " + DateUtils.getRelativeTimeSpanString(sentAt) + ".");
        else if (problem == null) text("Connecting…");
        if (waiting > 0) text(waiting == 1 ? "1 message is waiting." : waiting + " messages are waiting.");
    }

    private void sendAndShow() {
        Runnable refresh = () -> { if (!isDestroyed()) show(); };
        Sender.sendSoon(this, () -> runOnUiThread(refresh));
    }

    private void scan() {
        new IntentIntegrator(this)
                .setDesiredBarcodeFormats(IntentIntegrator.QR_CODE)
                .setPrompt("Point the camera at the code on your PC")
                .setBeepEnabled(false)
                .setOrientationLocked(false)
                .initiateScan();
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        IntentResult scanned = IntentIntegrator.parseActivityResult(request, result, data);
        if (scanned == null || scanned.getContents() == null) return;
        if (Pairing.read(scanned.getContents()) == null) {
            tell("That isn't a code from FORGE's Today page.");
            return;
        }
        try {
            Pairing.save(this, scanned.getContents());
        } catch (GeneralSecurityException e) {
            tell("This phone couldn't store the code safely, so it is not connected.");
            return;
        }
        SendJob.schedule(this);
        sendAndShow();
    }

    private void askAddress() {
        EditText field = new EditText(this);
        field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        field.setHint("192.168.1.5:8090");
        field.setText(Pairing.settings(this).getString("address", ""));
        new AlertDialog.Builder(this)
                .setTitle("Your PC's address in the Wi-Fi")
                .setView(field)
                .setPositiveButton(
                        "Save",
                        (d, w) -> {
                            String address = field.getText().toString().strip();
                            if (address.isEmpty())
                                Pairing.settings(this).edit().remove("address").apply();
                            else if (Pairing.isAddress(address))
                                Pairing.settings(this).edit().putString("address", address).apply();
                            else tell("Write it like 192.168.1.5:8090.");
                        })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private void confirmDisconnect() {
        new AlertDialog.Builder(this)
                .setTitle("Disconnect from your PC?")
                .setMessage("Waiting messages and your chat choices on this phone are deleted.")
                .setPositiveButton(
                        "Disconnect",
                        (d, w) -> {
                            Pairing.forget(this);
                            Store.get(this).clear();
                            show();
                        })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private boolean canReadNotifications() {
        return getSystemService(NotificationManager.class)
                .isNotificationListenerAccessGranted(new ComponentName(this, WhatsAppListener.class));
    }

    private void openNotificationSetting() {
        startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS));
    }

    private void openAppPage() {
        startActivity(
                new Intent(
                        Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.fromParts("package", getPackageName(), null)));
    }

    private void tell(String message) {
        new AlertDialog.Builder(this).setMessage(message).setPositiveButton("OK", null).show();
    }

    private void heading(String words) {
        TextView view = new TextView(this, null, 0, android.R.style.TextAppearance_DeviceDefault_Large);
        view.setText(words);
        view.setAccessibilityHeading(true);
        view.setPadding(0, dp(16), 0, dp(4));
        page.addView(view);
    }

    private void text(String words) {
        TextView view = new TextView(this, null, 0, android.R.style.TextAppearance_DeviceDefault_Medium);
        view.setText(words);
        view.setPadding(0, dp(4), 0, dp(4));
        page.addView(view);
    }

    private void button(String words, android.view.View.OnClickListener action) {
        Button view = new Button(this);
        view.setText(words);
        view.setAllCaps(false);
        view.setOnClickListener(action);
        page.addView(view);
    }

    private int dp(int size) {
        return Math.round(size * getResources().getDisplayMetrics().density);
    }
}
