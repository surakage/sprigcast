package com.slothbloom.sprigcast_companion;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/**
 * Opens the PC's sealed alert note (src/sprigcast/control/anywhere.py seal_alert, ios/Alerts/AlertNote.swift):
 * base64url(12-byte nonce | ChaCha20-Poly1305 of {"k","d","at"}), key HKDF-SHA256(link secret, salt
 * "sprigcast-away-v1", info "alert"), "SCA2alert" bound to it.
 *
 * <p>Its own ChaCha20-Poly1305 (RFC 8439), because Android has one only from 9 on and the app runs from 7. Plain
 * Java with no Android classes, so tool/alert_seal_check.sh tries it against the PC's own seal.
 */
public final class AlertSeal {
    private AlertSeal() {}

    /** The alert key from the link's 32-byte secret; only this is kept on the phone, never the secret. */
    public static byte[] key(byte[] secret) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec("sprigcast-away-v1".getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
            byte[] prk = mac.doFinal(secret);
            mac.init(new SecretKeySpec(prk, "HmacSHA256"));
            mac.update("alert".getBytes(StandardCharsets.UTF_8));
            mac.update((byte) 1);
            return mac.doFinal(); // 32 bytes: one HKDF block
        } catch (Exception e) {
            return null;
        }
    }

    /** base64, either alphabet, padded or not; null when it isn't base64 (java.util.Base64 is Android 8+). */
    public static byte[] bytes(String text) {
        if (text == null) return null;
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
        int bits = 0, have = 0;
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            int v;
            if (c >= 'A' && c <= 'Z') v = c - 'A';
            else if (c >= 'a' && c <= 'z') v = c - 'a' + 26;
            else if (c >= '0' && c <= '9') v = c - '0' + 52;
            else if (c == '+' || c == '-') v = 62;
            else if (c == '/' || c == '_') v = 63;
            else if (c == '=') break;
            else return null;
            bits = bits << 6 | v;
            have += 6;
            if (have >= 8) {
                have -= 8;
                out.write(bits >>> have & 0xff);
            }
        }
        return out.toByteArray();
    }

    /** The note's JSON text, or null when the key isn't this link's or a byte was changed. */
    public static String open(String note, byte[] key) {
        byte[] raw = bytes(note);
        if (key == null || key.length != 32 || raw == null || raw.length <= 28) return null;
        byte[] nonce = java.util.Arrays.copyOfRange(raw, 0, 12);
        int n = raw.length - 28;
        byte[] sealed = java.util.Arrays.copyOfRange(raw, 12, 12 + n);
        byte[] tag = java.util.Arrays.copyOfRange(raw, 12 + n, raw.length);
        byte[] aad = "SCA2alert".getBytes(StandardCharsets.UTF_8);
        int[] state = setup(key, nonce);
        byte[] polyKey = java.util.Arrays.copyOf(block(state, 0), 32);
        if (!MessageDigest.isEqual(tag, poly1305(polyKey, macData(aad, sealed)))) return null;
        byte[] plain = new byte[n];
        for (int i = 0; i < n; i += 64) {
            byte[] stream = block(state, 1 + i / 64);
            for (int j = 0; j < 64 && i + j < n; j++) plain[i + j] = (byte) (sealed[i + j] ^ stream[j]);
        }
        return new String(plain, StandardCharsets.UTF_8);
    }

    // ChaCha20 -------------------------------------------------------------------------------------------------

    private static int[] setup(byte[] key, byte[] nonce) {
        int[] s = new int[16];
        s[0] = 0x61707865;
        s[1] = 0x3320646e;
        s[2] = 0x79622d32;
        s[3] = 0x6b206574;
        for (int i = 0; i < 8; i++) s[4 + i] = le32(key, i * 4);
        for (int i = 0; i < 3; i++) s[13 + i] = le32(nonce, i * 4);
        return s;
    }

    private static byte[] block(int[] start, int counter) {
        int[] s = start.clone();
        s[12] = counter;
        int[] x = s.clone();
        for (int i = 0; i < 10; i++) {
            quarter(x, 0, 4, 8, 12);
            quarter(x, 1, 5, 9, 13);
            quarter(x, 2, 6, 10, 14);
            quarter(x, 3, 7, 11, 15);
            quarter(x, 0, 5, 10, 15);
            quarter(x, 1, 6, 11, 12);
            quarter(x, 2, 7, 8, 13);
            quarter(x, 3, 4, 9, 14);
        }
        byte[] out = new byte[64];
        for (int i = 0; i < 16; i++) {
            int v = x[i] + s[i];
            out[i * 4] = (byte) v;
            out[i * 4 + 1] = (byte) (v >>> 8);
            out[i * 4 + 2] = (byte) (v >>> 16);
            out[i * 4 + 3] = (byte) (v >>> 24);
        }
        return out;
    }

    private static void quarter(int[] x, int a, int b, int c, int d) {
        x[a] += x[b]; x[d] = Integer.rotateLeft(x[d] ^ x[a], 16);
        x[c] += x[d]; x[b] = Integer.rotateLeft(x[b] ^ x[c], 12);
        x[a] += x[b]; x[d] = Integer.rotateLeft(x[d] ^ x[a], 8);
        x[c] += x[d]; x[b] = Integer.rotateLeft(x[b] ^ x[c], 7);
    }

    private static int le32(byte[] b, int i) {
        return (b[i] & 0xff) | (b[i + 1] & 0xff) << 8 | (b[i + 2] & 0xff) << 16 | (b[i + 3] & 0xff) << 24;
    }

    // Poly1305 -------------------------------------------------------------------------------------------------

    private static byte[] macData(byte[] aad, byte[] sealed) {
        int a = (aad.length + 15) / 16 * 16, c = (sealed.length + 15) / 16 * 16;
        byte[] m = new byte[a + c + 16];
        System.arraycopy(aad, 0, m, 0, aad.length);
        System.arraycopy(sealed, 0, m, a, sealed.length);
        long al = aad.length, cl = sealed.length;
        for (int i = 0; i < 8; i++) {
            m[a + c + i] = (byte) (al >>> (8 * i));
            m[a + c + 8 + i] = (byte) (cl >>> (8 * i));
        }
        return m;
    }

    private static byte[] poly1305(byte[] key, byte[] msg) {
        java.math.BigInteger p = java.math.BigInteger.ONE.shiftLeft(130).subtract(java.math.BigInteger.valueOf(5));
        byte[] rb = java.util.Arrays.copyOfRange(key, 0, 16);
        rb[3] &= 15; rb[7] &= 15; rb[11] &= 15; rb[15] &= 15;
        rb[4] &= (byte) 252; rb[8] &= (byte) 252; rb[12] &= (byte) 252;
        java.math.BigInteger r = leNum(rb, 0, 16), s = leNum(key, 16, 16), acc = java.math.BigInteger.ZERO;
        for (int i = 0; i < msg.length; i += 16) {
            int len = Math.min(16, msg.length - i);
            java.math.BigInteger n = leNum(msg, i, len).setBit(8 * len);
            acc = acc.add(n).multiply(r).mod(p);
        }
        acc = acc.add(s);
        byte[] out = new byte[16];
        byte[] big = acc.toByteArray(); // big-endian, maybe longer or shorter
        for (int i = 0; i < 16 && i < big.length; i++) out[i] = big[big.length - 1 - i];
        return out;
    }

    private static java.math.BigInteger leNum(byte[] b, int from, int len) {
        byte[] be = new byte[len + 1];
        for (int i = 0; i < len; i++) be[len - i] = b[from + i];
        return new java.math.BigInteger(be);
    }
}
