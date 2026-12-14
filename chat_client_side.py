"""
client.py  --  FINAL VERSION (phases 1-5)
Command-line client. Friendly commands are translated into protocol messages.

  help                 show the commands
  users                -> USERS
  files                -> LIST_FILES
  run <name>           -> RUN|NAME         (time, hostname, server_info, list_files)
  upload <path>        -> UPLOAD|name|size|sha256 + file bytes
  download <name>      -> DOWNLOAD|name   (saved into downloads/)
  quit                 -> LOGOUT
Anything else is sent to the server as-is (handy for testing error handling).
"""
import os
import socket
import uuid

import config
import protocol


# ---------------- Helpers ----------------
def human_size(n):
    """12345 -> '12.1 KB'."""
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def show_reply(reply):
    """Print a server reply in a readable way."""
    status, args = protocol.parse_msg(reply)
    payload = reply.split(config.DELIMITER, 1)[1] if config.DELIMITER in reply else ""
    if status == "ERROR":
        print(f"  [ERROR] {payload}")
    else:
        print(f"  {payload}" if payload else f"  {status}")


def request(sock, reader, *parts):
    """Send one request and wait for ONE reply. Returns the reply text (or None)."""
    protocol.send_msg(sock, protocol.build_msg(*parts))
    return protocol.recv_msg(reader)


# ---------------- Connection + login ----------------
def connect_to_server():
    ip = input(f"Server IP [{config.DEFAULT_SERVER_IP}]: ").strip() or config.DEFAULT_SERVER_IP
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((ip, config.PORT))
    except OSError as e:
        print(f"Could not connect to {ip}:{config.PORT} -> {e}")
        sock.close()
        return None
    print(f"Connected to {ip}:{config.PORT}")
    return sock


def login(sock, reader):
    """Ask for a username until the server accepts it."""
    while True:
        name = input("Username (or 'quit'): ").strip()
        if not name:
            continue
        if name.lower() == "quit":
            return None
        reply = request(sock, reader, "LOGIN", name)
        if reply is None:
            print("Server closed the connection.")
            return None
        show_reply(reply)
        if protocol.parse_msg(reply)[0] == "OK":
            return name


# ---------------- Commands ----------------
def do_files(sock, reader):
    reply = request(sock, reader, "LIST_FILES")
    if reply is None:
        return False
    status = protocol.parse_msg(reply)[0]
    if status != "OK":
        show_reply(reply)
        return True
    payload = reply.split(config.DELIMITER, 1)[1] if config.DELIMITER in reply else ""
    if not payload:
        print("  (no files on the server)")
    else:
        print("  Files on the server:")
        for item in payload.split(";"):
            name, _, size = item.rpartition(":")  # rpartition: filenames may contain ':'
            print(f"   - {name}  ({human_size(size)})")
    return True


def do_upload(sock, reader, path):
    """Upload: hash first, send bytes, then trust only the server's FILE_OK."""
    path = path.strip().strip('"').strip("'")
    if not os.path.isfile(path):
        print(f"  [ERROR] File not found on this device: {path}")
        return True

    name = os.path.basename(path)
    size = os.path.getsize(path)
    sha = protocol.sha256_file(path)  # calculated BEFORE sending
    print(f"  Uploading {name} ({human_size(size)})")
    print(f"  SHA-256 (sent):      {sha}")

    reply = request(sock, reader, "UPLOAD", name, size, sha)
    if reply is None:
        return False
    if protocol.parse_msg(reply) != ("OK", ["READY"]):
        show_reply(reply)  # server refused: don't send any bytes
        return True

    protocol.send_file_bytes(sock, path)

    result = protocol.recv_msg(reader)  # server's verdict after hashing what it received
    if result is None:
        return False
    status, args = protocol.parse_msg(result)
    if status == "FILE_OK":
        print(f"  SHA-256 (server):    {args[1]}")
        print(f"  [OK] Upload verified: hashes match.")
    elif status == "FILE_ERROR":
        print(f"  SHA-256 (server):    {args[2] if len(args) > 2 else '?'}")
        print("  [INTEGRITY ERROR] Hashes do NOT match - upload FAILED.")
    else:
        show_reply(result)
    return True


def do_download(sock, reader, name):
    """Download: receive exactly <size> bytes, hash them, compare, then report."""
    name = name.strip()
    if not name:
        print("  Usage: download <filename>")
        return True

    reply = request(sock, reader, "DOWNLOAD", name)
    if reply is None:
        return False
    status, args = protocol.parse_msg(reply)
    if status != "FILE" or len(args) != 3:
        show_reply(reply)  # e.g. ERROR|File not found
        return True

    server_name, size_text, expected = args
    size = int(size_text)
    filename = os.path.basename(server_name)  # never trust a path coming from the network

    os.makedirs(config.DOWNLOADS_DIR, exist_ok=True)
    final_path = os.path.join(config.DOWNLOADS_DIR, filename)
    temp_path = os.path.join(config.DOWNLOADS_DIR, f".{uuid.uuid4().hex}.part")

    print(f"  Downloading {filename} ({human_size(size)})")
    try:
        protocol.recv_file_bytes(reader, temp_path, size)
    except Exception:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise
    actual = protocol.sha256_file(temp_path)  # calculated AFTER receiving

    print(f"  SHA-256 (expected):   {expected}")
    print(f"  SHA-256 (calculated): {actual}")

    if actual == expected:
        os.replace(temp_path, final_path)  # keep the file only if it is intact
        verdict = ("FILE_OK", filename, actual)
        print(f"  [OK] Hashes match. Saved to {final_path}")
    else:
        os.remove(temp_path)  # corrupted file is deleted
        verdict = ("FILE_ERROR", filename, expected, actual)
        print("  [INTEGRITY ERROR] Hashes do NOT match - download FAILED, file discarded.")

    ack = request(sock, reader, *verdict)  # tell the server the result
    return ack is not None


HELP = """  Commands:
    users               list online users
    files               list files on the server
    run <command>       run an approved server command: time, hostname, server_info, list_files
    upload <path>       upload a file to the server
    download <name>     download a file from the server (saved in downloads/)
    help                show this help
    quit                disconnect"""


def command_loop(sock, reader):
    print(HELP)
    while True:
        text = input("> ").strip()
        if not text:
            continue
        cmd, _, rest = text.partition(" ")
        cmd = cmd.lower()

        if cmd == "help":
            print(HELP)
            continue

        if cmd in ("quit", "logout"):
            reply = request(sock, reader, "LOGOUT")
            if reply:
                show_reply(reply)
            return

        if cmd == "users":
            reply = request(sock, reader, "USERS")
            alive = reply is not None
            if alive:
                print("  Online users:", reply.split(config.DELIMITER, 1)[-1])
        elif cmd == "files":
            alive = do_files(sock, reader)
        elif cmd == "run":
            reply = request(sock, reader, "RUN", rest.strip())
            alive = reply is not None
            if alive:
                show_reply(reply)
        elif cmd == "upload":
            alive = do_upload(sock, reader, rest)
        elif cmd == "download":
            alive = do_download(sock, reader, rest)
        else:
            # Unknown input: send it raw so the server's error handling can answer
            protocol.send_msg(sock, text)
            reply = protocol.recv_msg(reader)
            alive = reply is not None
            if alive:
                show_reply(reply)

        if not alive:
            print("Server closed the connection.")
            return


def main():
    sock = connect_to_server()
    if sock is None:
        return
    reader = protocol.make_reader(sock)
    try:
        if login(sock, reader) is not None:
            command_loop(sock, reader)
        else:
            try:
                protocol.send_msg(sock, "LOGOUT")
            except OSError:
                pass
    except (ConnectionError, OSError) as e:
        print(f"Connection lost: {e}")
    except (KeyboardInterrupt, EOFError):
        print("\nClient closed.")
    finally:
        reader.close()
        sock.close()


if __name__ == "__main__":
    main()