"""
protocol.py
Message + file helpers shared by server and client.

TEXT MESSAGES
TCP is a byte STREAM, not a sequence of messages. To know where one message
ends, every text message ends with '\\n' and the receiver reads until it
finds it ("framing"). Use send_msg() / recv_msg() only, never raw send/recv.

FILE BYTES
A file transfer is:  [text message with size + hash]  then  [exactly <size> raw bytes].
The receiver reads EXACTLY <size> bytes, so the next text message is never
mixed up with file data. Both sides must use the SAME buffered reader
(make_reader) for text and file bytes, so no byte is ever lost.
"""
import hashlib

import config


# ---------------- Text messages ----------------
def make_reader(sock):
    """
    Create a buffered binary reader for a socket.
    Call this ONCE per connection and reuse it for every read (text AND file bytes).
    """
    return sock.makefile("rb")


def send_msg(sock, text):
    """Send one text message, terminated by '\\n'."""
    # A newline inside the text would split it into two messages, so remove it
    text = text.replace("\r", " ").replace("\n", " ")
    sock.sendall((text + "\n").encode(config.ENCODING))  # sendall = ALL bytes sent


def recv_msg(reader):
    """
    Receive one text message (reads until '\\n').
    Returns the text without '\\n', or None if the other side closed the connection.
    """
    line = reader.readline(config.MAX_LINE)
    if not line:
        return None                       # connection closed
    if not line.endswith(b"\n"):
        if len(line) >= config.MAX_LINE:  # no newline within the limit -> abusive/broken peer
            raise ConnectionError("Message too long")
        return None                       # connection closed in the middle of a line
    return line.decode(config.ENCODING, errors="replace").rstrip("\r\n")


def build_msg(*parts):
    """Build 'A|B|C'. Example: build_msg('OK', 'Bye') -> 'OK|Bye'."""
    return config.DELIMITER.join(str(p) for p in parts)


def parse_msg(text):
    """
    Split 'COMMAND|ARG1|ARG2' into (COMMAND, [ARG1, ARG2]).
    The command is upper-cased; arguments keep their original case.
    """
    parts = text.split(config.DELIMITER)
    return parts[0].strip().upper(), parts[1:]


# ---------------- SHA-256 ----------------
def sha256_file(path):
    """Return the SHA-256 (hex) of a file. Reads in chunks so big files are fine."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(config.HASH_CHUNK_SIZE)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


# ---------------- File bytes ----------------
def send_file_bytes(sock, path):
    """Send the whole file in chunks (the size was already announced in a text message)."""
    first_chunk = True
    with open(path, "rb") as f:
        while True:
            chunk = f.read(config.CHUNK_SIZE)
            if not chunk:
                break
            if config.SIMULATE_CORRUPTION and first_chunk:
                # Testing only: flip the first byte so the receiver's hash won't match
                chunk = bytes([chunk[0] ^ 0xFF]) + chunk[1:]
            first_chunk = False
            sock.sendall(chunk)


def recv_file_bytes(reader, dest_path, size):
    """
    Receive EXACTLY `size` bytes from the reader and save them to dest_path.
    Raises ConnectionError if the connection closes before all bytes arrive.
    """
    remaining = size
    with open(dest_path, "wb") as f:
        while remaining > 0:
            chunk = reader.read(min(config.CHUNK_SIZE, remaining))
            if not chunk:
                raise ConnectionError("Connection closed during file transfer")
            f.write(chunk)
            remaining -= len(chunk)