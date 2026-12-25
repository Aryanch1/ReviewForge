"""A small clean module that passes every ReviewForge rule."""
import hashlib
import hmac


def find_user(conn, name):
    cursor = conn.cursor()
    cursor.execute("SELECT id, name FROM users WHERE name = ?", (name,))
    return cursor.fetchone()


def token_matches(expected, given):
    return hmac.compare_digest(
        hashlib.sha256(expected.encode()).hexdigest(),
        hashlib.sha256(given.encode()).hexdigest(),
    )
