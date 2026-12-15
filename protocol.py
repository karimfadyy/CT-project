
    
  

import hashlib

import config


# ---------------- Text messages ----------------
def make_reader(sock):

    return sock.makefile("rb")


def send_msg(sock, text):

    text = text.replace("\r", " ").replace("\n", " ")
    sock.sendall((text + "\n").encode(config.ENCODING))  # sendall = ALL bytes sent


def recv_msg(reader):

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
def send_file_bytes(sock, path, progress_cb=None):
    """Send the whole file in chunks and optionally report sent bytes."""
    first_chunk = True
    sent = 0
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
            sent += len(chunk)
            if progress_cb:
                progress_cb(sent)


def recv_file_bytes(reader, dest_path, size, progress_cb=None):
    """Receive exactly size bytes and optionally report received bytes."""
    remaining = size
    received = 0
    with open(dest_path, "wb") as f:
        while remaining > 0:
            chunk = reader.read(min(config.CHUNK_SIZE, remaining))
            if not chunk:
                raise ConnectionError("Connection closed during file transfer")
            f.write(chunk)
            received += len(chunk)
            remaining -= len(chunk)
            if progress_cb:
                progress_cb(received)