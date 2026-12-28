package app.forge.phone;

import android.content.ComponentName;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

/** Android passes every new notification here. Only WhatsApp's are looked at. */
public final class WhatsAppListener extends NotificationListenerService {
    // Several messages often come together, so wait a little and send them at once.
    private static final long GATHER_MS = 20_000;

    private static WhatsAppListener running;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable send = () -> Sender.sendSoon(this, null);

    /** After a chat was picked: take what its notification still shows. */
    static void lookAgain(Context context) {
        if (running != null) running.readAll();
        else requestRebind(new ComponentName(context, WhatsAppListener.class));
    }

    @Override
    public void onListenerConnected() {
        running = this;
        SendJob.schedule(this);
        readAll();
    }

    @Override
    public void onListenerDisconnected() {
        running = null;
    }

    @Override
    public void onNotificationPosted(StatusBarNotification posted) {
        if (!Reader.APPS.contains(posted.getPackageName())) return;
        if (Store.get(this).add(Reader.read(posted.getNotification())) == 0) return;
        handler.removeCallbacks(send);
        handler.postDelayed(send, GATHER_MS);
    }

    private void readAll() {
        StatusBarNotification[] shown = getActiveNotifications();
        if (shown == null) return;
        for (StatusBarNotification notification : shown) onNotificationPosted(notification);
    }
}
