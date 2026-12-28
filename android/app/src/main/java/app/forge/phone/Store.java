package app.forge.phone;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.concurrent.TimeUnit;

/**
 * Chats seen in notifications, and the messages of the picked ones until the PC has them. Of other
 * chats only the name is kept, so the user can pick them.
 */
final class Store extends SQLiteOpenHelper {
    /** How long a delivered message is kept to show the PC what came before a new one. */
    static final long CONTEXT = TimeUnit.MINUTES.toMillis(45);

    private static final long REMEMBER = TimeUnit.DAYS.toMillis(31);
    private static final int CONTEXT_PER_CHAT = 20;

    record Chat(String name, boolean group, boolean picked) {}

    record Saved(long id, Message message, int nth, boolean old) {}

    private static Store instance;

    static synchronized Store get(Context context) {
        if (instance == null) instance = new Store(context.getApplicationContext(), "forge.db");
        return instance;
    }

    Store(Context context, String name) {
        super(context, name, null, 1);
    }

    @Override
    public void onCreate(SQLiteDatabase db) {
        db.execSQL(
                "CREATE TABLE chats (name TEXT PRIMARY KEY, grp INTEGER NOT NULL,"
                        + " picked INTEGER NOT NULL DEFAULT 0, last INTEGER NOT NULL)");
        // print: this message. same: every message with these words in this chat and minute.
        db.execSQL(
                "CREATE TABLE messages (id INTEGER PRIMARY KEY, print TEXT NOT NULL UNIQUE,"
                        + " same TEXT NOT NULL, nth INTEGER NOT NULL, chat TEXT NOT NULL,"
                        + " grp INTEGER NOT NULL, author TEXT, text TEXT, at INTEGER NOT NULL,"
                        + " sent INTEGER NOT NULL DEFAULT 0)");
        db.execSQL("CREATE INDEX messages_same ON messages (same)");
    }

    @Override
    public void onUpgrade(SQLiteDatabase db, int from, int to) {}

    /** Returns how many are new and wait for the PC. */
    synchronized int add(List<Message> messages) {
        SQLiteDatabase db = getWritableDatabase();
        int added = 0;
        db.beginTransaction();
        try {
            for (Message m : messages) {
                ContentValues chat = new ContentValues();
                chat.put("name", m.chat());
                chat.put("grp", m.group());
                chat.put("last", m.at());
                if (db.insertWithOnConflict("chats", null, chat, SQLiteDatabase.CONFLICT_IGNORE) < 0)
                    db.update("chats", chat, "name = ?", new String[] {m.chat()});
                if (!isPicked(db, m.chat())) continue;
                String same = print(m.chat(), Long.toString(m.at() / 60_000), m.text());
                ContentValues row = new ContentValues();
                row.put("print", print(m.chat(), Long.toString(m.at()), m.text()));
                row.put("same", same);
                row.put("nth", 1 + count(db, "same = ?", same));
                row.put("chat", m.chat());
                row.put("grp", m.group());
                row.put("author", m.author());
                row.put("text", m.text());
                row.put("at", m.at());
                if (db.insertWithOnConflict("messages", null, row, SQLiteDatabase.CONFLICT_IGNORE) >= 0)
                    added++;
            }
            db.setTransactionSuccessful();
        } finally {
            db.endTransaction();
        }
        return added;
    }

    synchronized List<Chat> chats() {
        List<Chat> found = new ArrayList<>();
        String sql = "SELECT name, grp, picked FROM chats ORDER BY picked DESC, last DESC LIMIT 100";
        try (Cursor c = getReadableDatabase().rawQuery(sql, null)) {
            while (c.moveToNext())
                found.add(new Chat(c.getString(0), c.getInt(1) != 0, c.getInt(2) != 0));
        }
        return found;
    }

    /** Messages of a chat that is no longer picked are deleted, sent or not. */
    synchronized void pick(String chat, boolean picked) {
        SQLiteDatabase db = getWritableDatabase();
        ContentValues value = new ContentValues();
        value.put("picked", picked);
        db.update("chats", value, "name = ?", new String[] {chat});
        if (!picked) db.delete("messages", "chat = ? AND sent = 0", new String[] {chat});
        if (!picked) forgetWords(db, "chat = ?", chat);
    }

    synchronized List<String> picked() {
        List<String> found = new ArrayList<>();
        for (Chat chat : chats()) if (chat.picked()) found.add(chat.name());
        return found;
    }

    /** A chat that shows no notifications, such as a muted one. Its messages come with the backup. */
    synchronized void addByName(String name) {
        ContentValues chat = new ContentValues();
        chat.put("name", name);
        chat.put("grp", true);
        chat.put("last", 0);
        getWritableDatabase()
                .insertWithOnConflict("chats", null, chat, SQLiteDatabase.CONFLICT_IGNORE);
        pick(name, true);
    }

    synchronized int waiting() {
        return count(getReadableDatabase(), "sent = 0");
    }

    /** The oldest waiting messages, with those the PC already has from shortly before them. */
    synchronized List<Saved> next(int limit) {
        List<Saved> found = select("sent = 0 ORDER BY at, id LIMIT " + limit);
        List<Saved> all = new ArrayList<>();
        List<String> chats = new ArrayList<>();
        for (Saved s : found) {
            String chat = s.message().chat();
            if (chats.contains(chat)) continue;
            chats.add(chat);
            all.addAll(
                    select(
                            "sent > 0 AND text IS NOT NULL AND chat = ? AND at BETWEEN ? AND ?"
                                    + " ORDER BY at DESC, id DESC LIMIT "
                                    + Math.min(CONTEXT_PER_CHAT, limit / 4),
                            chat,
                            Long.toString(s.message().at() - CONTEXT),
                            Long.toString(s.message().at())));
            if (all.size() >= limit) break;
        }
        all = new ArrayList<>(all.subList(0, Math.min(all.size(), limit)));
        all.addAll(found);
        return all;
    }

    synchronized void sent(List<Saved> messages, long now) {
        SQLiteDatabase db = getWritableDatabase();
        db.beginTransaction();
        try {
            for (Saved s : messages) {
                if (s.old()) continue;
                ContentValues value = new ContentValues();
                value.put("sent", now);
                db.update("messages", value, "id = ?", new String[] {Long.toString(s.id())});
            }
            db.setTransactionSuccessful();
        } finally {
            db.endTransaction();
        }
    }

    /** The words of delivered messages go after a while; their fingerprints stay a month. */
    synchronized void tidy(long now) {
        SQLiteDatabase db = getWritableDatabase();
        forgetWords(db, "sent BETWEEN 1 AND ?", Long.toString(now - CONTEXT));
        db.delete("messages", "at < ?", new String[] {Long.toString(now - REMEMBER)});
    }

    synchronized void clear() {
        getWritableDatabase().delete("messages", null, null);
        getWritableDatabase().delete("chats", null, null);
    }

    private static void forgetWords(SQLiteDatabase db, String where, String value) {
        ContentValues nothing = new ContentValues();
        nothing.putNull("text");
        nothing.putNull("author");
        db.update("messages", nothing, where, new String[] {value});
    }

    private List<Saved> select(String where, String... values) {
        List<Saved> found = new ArrayList<>();
        String sql = "SELECT id, chat, grp, author, text, at, nth, sent FROM messages WHERE " + where;
        try (Cursor c = getReadableDatabase().rawQuery(sql, values)) {
            while (c.moveToNext()) {
                Message m =
                        new Message(
                                c.getString(1),
                                c.getInt(2) != 0,
                                c.getString(3),
                                c.getString(4),
                                c.getLong(5));
                found.add(new Saved(c.getLong(0), m, c.getInt(6), c.getLong(7) > 0));
            }
        }
        return found;
    }

    private static boolean isPicked(SQLiteDatabase db, String chat) {
        String sql = "SELECT 1 FROM chats WHERE picked = 1 AND name = ?";
        try (Cursor c = db.rawQuery(sql, new String[] {chat})) {
            return c.moveToNext();
        }
    }

    private static int count(SQLiteDatabase db, String where, String... values) {
        try (Cursor c = db.rawQuery("SELECT count(*) FROM messages WHERE " + where, values)) {
            c.moveToNext();
            return c.getInt(0);
        }
    }

    private static String print(String... parts) {
        try {
            byte[] all = String.join("\u001f", parts).getBytes(StandardCharsets.UTF_8);
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(all);
            return Base64.getEncoder().encodeToString(digest);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e); // every Android has SHA-256
        }
    }
}
