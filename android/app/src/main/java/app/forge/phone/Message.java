package app.forge.phone;

/** One WhatsApp message as a notification showed it. {@code at} is in milliseconds since 1970. */
record Message(String chat, boolean group, String author, String text, long at) {}
