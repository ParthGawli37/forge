package app.forge.phone;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.app.Notification;
import android.app.Person;
import android.content.Context;
import android.net.Uri;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import okhttp3.mockwebserver.Dispatcher;
import okhttp3.mockwebserver.MockResponse;
import okhttp3.mockwebserver.MockWebServer;
import okhttp3.mockwebserver.RecordedRequest;
import okio.Buffer;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

/** The whole way from a notification to the PC, with a pretend PC and made-up chats. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35)
public class PhoneTest {
    private static final String WORKSPACE = "11111111-1111-1111-1111-111111111111";
    private static final String PHONE = "22222222-2222-2222-2222-222222222222";
    private static final byte[] KEY = new byte[32];

    private final Context context = RuntimeEnvironment.getApplication();
    private final long now = System.currentTimeMillis() / 60_000 * 60_000;
    private final List<JSONObject> received = new ArrayList<>();
    private final List<String> answers = new ArrayList<>();
    private final Map<String, ByteArrayOutputStream> uploads = new HashMap<>();
    private volatile String chosen;
    private volatile String refuse = "";
    private MockWebServer pc;
    private Store store;

    @Before
    public void setUp() throws Exception {
        Arrays.fill(KEY, (byte) 7);
        Vault.testKey = new SecretKeySpec(new byte[32], "AES");
        store = Store.get(context);
        store.clear();
        pc = new MockWebServer();
        pc.setDispatcher(
                new Dispatcher() {
                    @Override
                    public MockResponse dispatch(RecordedRequest request) {
                        String path = "/api/v1/phone/" + WORKSPACE + "/" + PHONE;
                        boolean part = (path + "/part").equals(request.getPath());
                        if (!part && !path.equals(request.getPath()))
                            return new MockResponse().setResponseCode(404);
                        try {
                            byte[] body = request.getBody().readByteArray();
                            byte[] text = crypt(Cipher.DECRYPT_MODE, body, bound("in"));
                            if (part) return new MockResponse().setBody(new Buffer().write(answerTo(body, take(text))));
                            received.add(new JSONObject(new String(text, StandardCharsets.UTF_8)));
                            String said = answers.isEmpty() ? "{\"ok\":true}" : answers.remove(0);
                            return new MockResponse().setBody(new Buffer().write(answerTo(body, said)));
                        } catch (Exception e) {
                            return new MockResponse().setResponseCode(500);
                        }
                    }
                });
        pc.start();
    }

    /** What the pretend PC does with a part. */
    private String take(byte[] text) throws Exception {
        int line = 0;
        while (text[line] != '\n') line++;
        JSONObject head = new JSONObject(new String(text, 0, line, StandardCharsets.UTF_8));
        if (!refuse.isEmpty()) return "{\"ok\":false,\"reason\":\"" + refuse + "\"}";
        String id = head.getString("kind") + " " + head.getString("stamp");
        if (head.getLong("size") == 0) {
            uploads.put(id, null);
            return "{\"ok\":false,\"reason\":\"not_wanted\"}";
        }
        chosen = head.getJSONArray("chats").toString();
        ByteArrayOutputStream file = uploads.computeIfAbsent(id, k -> new ByteArrayOutputStream());
        if (head.getLong("offset") == file.size()) file.write(text, line + 1, text.length - line - 1);
        return "{\"ok\":true,\"have\":" + file.size() + "}";
    }

    /** WhatsApp's folder with made-up files. */
    private final class Folder extends WhatsAppFolder {
        final Map<String, byte[]> files = new HashMap<>();
        long changedAt = System.currentTimeMillis() - 3_600_000;

        Folder() {
            super(null, null);
        }

        @Override
        Found find(String path) {
            byte[] file = files.get(path);
            return file == null ? null : new Found(path, file.length, changedAt);
        }

        @Override
        InputStream open(Found file) {
            return new ByteArrayInputStream(files.get(file.path()));
        }
    }

    @Test
    public void sendsTheBackupOnceAndGoesOnWhereItStopped() throws Exception {
        pair();
        pick("QA Group");
        store.addByName("Muted Group");
        Folder folder = new Folder();
        byte[] backup = new byte[Uploads.PART * 2 + 5];
        new java.util.Random(1).nextBytes(backup);
        folder.files.put("Databases/msgstore.db.crypt15", backup);
        folder.files.put("Backups/wa.db.crypt15", new byte[] {1, 2});
        String id = "backup " + folder.changedAt + "-" + backup.length;
        ByteArrayOutputStream begun = new ByteArrayOutputStream();
        begun.write(backup, 0, 1000);
        uploads.put(id, begun);

        Sender.send(context, folder, false); // not on Wi-Fi
        assertEquals(1, uploads.size());
        refuse = "no_key";
        Sender.send(context, folder, true);
        assertTrue(Pairing.settings(context).getString("backup_note", "").contains("64-digit key"));
        refuse = "";
        Sender.send(context, folder, true);
        assertArrayEquals(backup, uploads.get(id).toByteArray());
        assertEquals("[\"QA Group\",\"Muted Group\"]", chosen);
        assertNull(Pairing.settings(context).getString("backup_note", null));
        assertEquals(2, uploads.size());

        uploads.clear();
        Sender.send(context, folder, true);
        assertTrue(uploads.isEmpty());
        folder.changedAt = System.currentTimeMillis(); // WhatsApp is still writing the next one
        Sender.send(context, folder, true);
        assertTrue(uploads.isEmpty());
    }

    @Test
    public void sendsTheDocumentsThePcAsksFor() throws Exception {
        pair();
        Folder folder = new Folder();
        folder.files.put("Media/WhatsApp Documents/plan.pdf", new byte[] {1, 2, 3});
        answers.add(
                "{\"ok\":true,\"files\":[{\"key\":\"a\",\"name\":\"plan.pdf\",\"path\":null},"
                        + "{\"key\":\"b\",\"name\":\"gone.pdf\",\"path\":\"Media/gone.pdf\"}]}");
        Sender.send(context, folder, true);
        assertArrayEquals(new byte[] {1, 2, 3}, uploads.get("file a").toByteArray());
        assertTrue(uploads.containsKey("file b"));
        assertNull(uploads.get("file b"));
        assertNull(Pairing.settings(context).getString("problem", null));
    }

    @Test
    public void acceptsOnlyWhatsAppsFolder() {
        String tree = "content://com.android.externalstorage.documents/tree/primary%3A";
        assertTrue(
                WhatsAppFolder.isWhatsApp(
                        Uri.parse(tree + "Android%2Fmedia%2Fcom.whatsapp%2FWhatsApp")));
        assertFalse(WhatsAppFolder.isWhatsApp(Uri.parse(tree + "Documents")));
        assertNull(new WhatsAppFolder(context, Uri.parse(tree)).find("Media/../../secret"));
    }

    @After
    public void tearDown() throws Exception {
        pc.shutdown();
        Pairing.forget(context);
    }

    private static byte[] bound(String direction) {
        return ("forge-phone-1|" + direction + "|" + WORKSPACE + "|" + PHONE)
                .getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] crypt(int mode, byte[] body, byte[]... bound) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        SecretKeySpec key = new SecretKeySpec(KEY, "AES");
        cipher.init(mode, key, new GCMParameterSpec(128, body, 0, 12));
        for (byte[] part : bound) cipher.updateAAD(part);
        return cipher.doFinal(body, 12, body.length - 12);
    }

    private static byte[] answerTo(byte[] request, String said) throws Exception {
        byte[] plain = ("nonce-nonce-" + said).getBytes(StandardCharsets.UTF_8);
        byte[] ask = Arrays.copyOf(request, 12);
        byte[] bar = {'|'};
        byte[] sealed = crypt(Cipher.ENCRYPT_MODE, plain, bound("out"), bar, ask);
        byte[] all = Arrays.copyOf(plain, 12 + sealed.length);
        System.arraycopy(sealed, 0, all, 12, sealed.length);
        return all;
    }

    private String code(String... addresses) throws Exception {
        JSONObject details =
                new JSONObject()
                        .put("w", WORKSPACE)
                        .put("p", PHONE)
                        .put("k", Base64.getUrlEncoder().encodeToString(KEY))
                        .put("a", new JSONArray(Arrays.asList(addresses)));
        byte[] bytes = details.toString().getBytes(StandardCharsets.UTF_8);
        return "forge-phone:1:" + Base64.getUrlEncoder().encodeToString(bytes);
    }

    private void pair() throws Exception {
        // The first address is not there, like the PC's name on some networks.
        Pairing.save(context, code("127.0.0.1:1", "127.0.0.1:" + pc.getPort()));
    }

    private Message message(String chat, String text, long minutes) {
        return new Message(chat, true, "Asha", text, now + minutes * 60_000);
    }

    private void pick(String chat) {
        store.add(List.of(message(chat, "first seen", -600)));
        store.pick(chat, true);
    }

    private JSONArray messages(int delivery) throws Exception {
        return received.get(delivery).getJSONArray("messages");
    }

    private Notification group(String title, Object... senderTextTime) {
        Person me = new Person.Builder().setName("You").build();
        Notification.MessagingStyle style = new Notification.MessagingStyle(me);
        if (title != null) style.setConversationTitle(title).setGroupConversation(true);
        for (int i = 0; i < senderTextTime.length; i += 3) {
            String name = (String) senderTextTime[i];
            Person sender = name == null ? null : new Person.Builder().setName(name).build();
            style.addMessage((String) senderTextTime[i + 1], (Long) senderTextTime[i + 2], sender);
        }
        return new Notification.Builder(context, "x")
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle("Asha")
                .setStyle(style)
                .build();
    }

    @Test
    public void readsAGroupsMessages() {
        List<Message> read =
                Reader.read(group("QA Group (2 messages)", "Asha", "Hi", now, null, "Ok", now + 5));
        assertEquals(new Message("QA Group", true, "Asha", "Hi", now), read.get(0));
        assertEquals("You", read.get(1).author());
        assertEquals(2, read.size());
    }

    @Test
    public void readsAPersonalChatAndIgnoresOtherNotifications() {
        Message read = Reader.read(group(null, "Asha", "Hi", now)).get(0);
        assertEquals(new Message("Asha", false, "Asha", "Hi", now), read);
        Notification summary =
                new Notification.Builder(context, "x")
                        .setContentTitle("WhatsApp")
                        .setContentText("5 messages from 2 chats")
                        .build();
        assertTrue(Reader.read(summary).isEmpty());
        assertEquals("Release (v2)", Reader.chatName("Release (v2)"));
    }

    @Test
    public void keepsOnlyTheNameOfAChatThatIsNotPicked() {
        assertEquals(0, store.add(List.of(message("Family", "private", 0))));
        assertEquals(List.of(new Store.Chat("Family", true, false)), store.chats());
        store.pick("Family", true);
        assertEquals(0, store.waiting());
    }

    @Test
    public void unpickingDeletesWhatWaits() {
        pick("QA Group");
        assertEquals(1, store.add(List.of(message("QA Group", "one", 0))));
        store.pick("QA Group", false);
        assertEquals(0, store.waiting());
    }

    @Test
    public void sendsEachMessageOnceWithWhatCameBefore() throws Exception {
        pair();
        pick("QA Group");
        Message one = message("QA Group", "Total is wrong", -2);
        assertEquals(1, store.add(List.of(one)));
        Sender.send(context);
        Message two = message("QA Group", "@Parth check this", -1);
        assertEquals(1, store.add(List.of(one, two))); // the notification repeats older ones
        Sender.send(context);
        assertEquals(1, messages(0).length());
        assertEquals("Total is wrong", messages(1).getJSONObject(0).getString("text"));
        assertTrue(messages(1).getJSONObject(0).getBoolean("old"));
        assertFalse(messages(1).getJSONObject(1).getBoolean("old"));
        assertEquals(0, store.waiting());
        assertTrue(received.get(1).getLong("counter") > received.get(0).getLong("counter"));
        Sender.send(context); // only says that the phone is there
        assertEquals(0, messages(2).length());
    }

    @Test
    public void countsEqualMessagesInOneMinute() throws Exception {
        pair();
        pick("QA Group");
        Message ok = message("QA Group", "ok", -1);
        Message again = new Message("QA Group", true, "Ravi", "ok", ok.at() + 9_000);
        store.add(List.of(ok, again));
        Sender.send(context);
        assertEquals(1, messages(0).getJSONObject(0).getInt("nth"));
        assertEquals(2, messages(0).getJSONObject(1).getInt("nth"));
    }

    @Test
    public void sendsManyInParts() throws Exception {
        pair();
        pick("QA Group");
        List<Message> many = new ArrayList<>();
        for (int i = 0; i < 230; i++) many.add(message("QA Group", "message " + i, -230 + i));
        assertEquals(230, store.add(many));
        Sender.send(context);
        assertEquals(3, received.size());
        assertEquals(0, store.waiting());
        for (JSONObject d : received) assertTrue(d.getJSONArray("messages").length() <= 200);
    }

    @Test
    public void keepsMessagesUntilThePcHasThem() throws Exception {
        Pairing.save(context, code("127.0.0.1:1"));
        pick("QA Group");
        store.add(List.of(message("QA Group", "one", 0)));
        Sender.send(context);
        assertEquals(1, store.waiting());
        assertNotNull(Pairing.settings(context).getString("problem", null));
        pair();
        answers.add("{\"ok\":false,\"reason\":\"disconnected\"}");
        Sender.send(context);
        assertEquals(1, store.waiting());
        Sender.send(context);
        assertEquals(0, store.waiting());
        assertNull(Pairing.settings(context).getString("problem", null));
    }

    @Test
    public void goesOnFromThePcsNumberWhenTheClockWentBack() throws Exception {
        pair();
        long ahead = System.currentTimeMillis() + 86_400_000;
        answers.add("{\"ok\":false,\"reason\":\"old\",\"counter\":" + ahead + "}");
        Sender.send(context);
        assertEquals(ahead + 1, received.get(1).getLong("counter"));
    }

    @Test
    public void doesNotBelieveAnAnswerToAnotherDelivery() throws Exception {
        Envelope envelope = new Envelope(KEY, WORKSPACE, PHONE);
        byte[] first = envelope.seal(new byte[] {1});
        byte[] second = envelope.seal(new byte[] {1});
        byte[] answer = answerTo(first, "{}");
        assertEquals("{}", new String(envelope.open(first, answer), StandardCharsets.UTF_8));
        org.junit.Assert.assertThrows(
                java.security.GeneralSecurityException.class, () -> envelope.open(second, answer));
    }

    @Test
    public void keepsTheCodeLockedAndRefusesOtherCodes() throws Exception {
        pair();
        String saved = Pairing.settings(context).getString("code", "");
        assertFalse(saved.contains("forge-phone"));
        assertEquals(PHONE, Pairing.load(context).phone);
        assertNull(Pairing.read("https://example.com"));
        assertNull(Pairing.read("forge-phone:1:%%%"));
        assertNull(Pairing.read(code("evil/path:80")));
    }

    @Test
    public void oldWordsAreForgotten() throws Exception {
        pair();
        pick("QA Group");
        Message one = message("QA Group", "one", -1);
        store.add(List.of(one));
        Sender.send(context);
        store.tidy(System.currentTimeMillis() + Store.CONTEXT + 1_000);
        assertEquals(0, store.add(List.of(one))); // still known
        store.add(List.of(message("QA Group", "two", 0)));
        assertEquals(1, store.next(100).size());
    }

    @Test
    public void theScreenOpens() throws Exception {
        pick("QA Group");
        try (var screen = org.robolectric.Robolectric.buildActivity(MainActivity.class)) {
            screen.setup();
        }
        pair();
        try (var screen = org.robolectric.Robolectric.buildActivity(MainActivity.class)) {
            screen.setup();
        }
    }
}
