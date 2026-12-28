package app.forge.phone;

import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import java.io.IOException;
import java.io.InputStream;

/** WhatsApp's own folder on the phone, when the user allowed it. It can only be read. */
class WhatsAppFolder {
    private static final String FILES = "com.android.externalstorage.documents";

    record Found(String path, long size, long changedAt) {}

    private final Context context;
    private final Uri tree;

    protected WhatsAppFolder(Context context, Uri tree) {
        this.context = context;
        this.tree = tree;
    }

    /** Null until the user allowed the folder. */
    static WhatsAppFolder allowed(Context context) {
        for (var permission : context.getContentResolver().getPersistedUriPermissions()) {
            if (permission.isReadPermission() && isWhatsApp(permission.getUri()))
                return new WhatsAppFolder(context, permission.getUri());
        }
        return null;
    }

    static boolean isWhatsApp(Uri tree) {
        if (tree == null || !FILES.equals(tree.getAuthority())) return false;
        String id = DocumentsContract.getTreeDocumentId(tree);
        return id.endsWith("Android/media/com.whatsapp/WhatsApp")
                || id.endsWith("Android/media/com.whatsapp.w4b/WhatsApp Business");
    }

    /** Opens Android's own picker at the folder. */
    static Intent askFor() {
        Uri start =
                DocumentsContract.buildDocumentUri(
                        FILES, "primary:Android/media/com.whatsapp/WhatsApp");
        return new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
                .addFlags(
                        Intent.FLAG_GRANT_READ_URI_PERMISSION
                                | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)
                .putExtra(DocumentsContract.EXTRA_INITIAL_URI, start);
    }

    /** Null when there is no such file. */
    Found find(String path) {
        if (path.isEmpty() || path.startsWith("/") || ("/" + path + "/").contains("/../")) return null;
        String[] columns = {Document.COLUMN_SIZE, Document.COLUMN_LAST_MODIFIED};
        try (Cursor c = context.getContentResolver().query(uri(path), columns, null, null, null)) {
            if (c == null || !c.moveToNext()) return null;
            return new Found(path, c.getLong(0), c.getLong(1));
        } catch (RuntimeException e) {
            return null; // the provider's way to say that it isn't there
        }
    }

    InputStream open(Found file) throws IOException {
        try {
            InputStream in = context.getContentResolver().openInputStream(uri(file.path()));
            if (in == null) throw new IOException("not readable");
            return in;
        } catch (RuntimeException e) {
            throw new IOException("not readable", e);
        }
    }

    private Uri uri(String path) {
        String root = DocumentsContract.getTreeDocumentId(tree);
        return DocumentsContract.buildDocumentUriUsingTree(tree, root + "/" + path);
    }
}
