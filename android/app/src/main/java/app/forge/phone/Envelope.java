package app.forge.phone;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/**
 * Seals what goes to the PC and opens its answers, with AES-256-GCM. The same format as
 * {@code backend/src/forge_app/monitor/phone.py}: 12 bytes nonce, then the sealed text.
 */
final class Envelope {
    private static final int NONCE = 12;
    private static final int TAG_BITS = 128;

    private final byte[] key;
    private final String workspace;
    private final String phone;

    Envelope(byte[] key, String workspace, String phone) {
        this.key = key.clone();
        this.workspace = workspace;
        this.phone = phone;
    }

    byte[] seal(byte[] text) throws GeneralSecurityException {
        byte[] nonce = new byte[NONCE];
        new SecureRandom().nextBytes(nonce);
        Cipher cipher = cipher(Cipher.ENCRYPT_MODE, nonce);
        cipher.updateAAD(boundTo("in"));
        byte[] sealed = cipher.doFinal(text);
        byte[] body = Arrays.copyOf(nonce, NONCE + sealed.length);
        System.arraycopy(sealed, 0, body, NONCE, sealed.length);
        return body;
    }

    /** Fails unless the paired PC wrote this answer to exactly this delivery. */
    byte[] open(byte[] sent, byte[] answer) throws GeneralSecurityException {
        if (answer.length < NONCE) throw new GeneralSecurityException("too short");
        Cipher cipher = cipher(Cipher.DECRYPT_MODE, Arrays.copyOf(answer, NONCE));
        cipher.updateAAD(boundTo("out"));
        cipher.updateAAD(new byte[] {'|'});
        cipher.updateAAD(sent, 0, NONCE);
        return cipher.doFinal(answer, NONCE, answer.length - NONCE);
    }

    private Cipher cipher(int mode, byte[] nonce) throws GeneralSecurityException {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(mode, new SecretKeySpec(key, "AES"), new GCMParameterSpec(TAG_BITS, nonce));
        return cipher;
    }

    private byte[] boundTo(String direction) {
        return ("forge-phone-1|" + direction + "|" + workspace + "|" + phone)
                .getBytes(StandardCharsets.UTF_8);
    }
}
