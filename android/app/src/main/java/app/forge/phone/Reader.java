package app.forge.phone;

import android.app.Notification;
import android.os.Bundle;
import android.os.Parcelable;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;

/** Takes the messages out of a WhatsApp notification. */
final class Reader {
    static final Set<String> APPS = Set.of("com.whatsapp", "com.whatsapp.w4b");

    // WhatsApp adds how many are unread to a chat's name: "QA Group (3 messages)".
    private static final Pattern COUNT =
            Pattern.compile("\\s*\\(\\d+ (new )?(messages?|संदेश)\\)$", Pattern.CASE_INSENSITIVE);

    private Reader() {}

    static List<Message> read(Notification notification) {
        List<Message> found = new ArrayList<>();
        Bundle extras = notification.extras;
        Parcelable[] bundles = extras.getParcelableArray(Notification.EXTRA_MESSAGES);
        if (bundles == null) return found; // calls, "checking for new messages", summaries
        CharSequence group = extras.getCharSequence(Notification.EXTRA_CONVERSATION_TITLE);
        CharSequence title = extras.getCharSequence(Notification.EXTRA_TITLE);
        boolean isGroup = extras.getBoolean(Notification.EXTRA_IS_GROUP_CONVERSATION, group != null);
        String chat = chatName(isGroup && group != null ? group : title);
        if (chat.isEmpty()) return found;
        for (Notification.MessagingStyle.Message m :
                Notification.MessagingStyle.Message.getMessagesFromBundleArray(bundles)) {
            CharSequence text = m.getText();
            if (text == null || text.toString().isBlank() || m.getTimestamp() <= 0) continue;
            // Without a sender it is the user's own reply.
            CharSequence sender = m.getSenderPerson() == null ? null : m.getSenderPerson().getName();
            String author = sender == null ? "You" : sender.toString().strip();
            if (author.isEmpty()) author = chat;
            found.add(new Message(chat, isGroup, cut(author), text.toString(), m.getTimestamp()));
        }
        return found;
    }

    static String chatName(CharSequence title) {
        if (title == null) return "";
        String name = title.toString().replaceAll("[\\u200e\\u200f\\u202a-\\u202e\\u2066-\\u2069]", "");
        return cut(COUNT.matcher(name).replaceAll("").strip().replaceAll("\\s+", " "));
    }

    private static String cut(String name) {
        return name.length() <= 200 ? name : name.substring(0, 200);
    }
}
