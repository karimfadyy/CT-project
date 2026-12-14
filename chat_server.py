"""
server.py  --  FINAL VERSION (phases 1-6)
Multi-client TCP server with:
  Phase 3: command parser, LIST_FILES, RUN (allow-list of safe commands)
  Phase 4: chunked file UPLOAD / DOWNLOAD
  Phase 5: SHA-256 integrity verification (a transfer succeeds ONLY if hashes match)
  Phase 6: logging to server.log + console

Protocol summary (every text message ends with '\\n'):
  LOGIN|name                       -> OK|Welcome name   /  ERROR|reason
  USERS                            -> OK|a,b,c
  LIST_FILES                       -> OK|file1:size;file2:size
  RUN|TIME / HOSTNAME / SERVER_INFO / LIST_FILES -> OK|output  /  ERROR|reason
  UPLOAD|name|size|sha256          -> OK|READY, then client sends <size> bytes,
                                      then server replies FILE_OK|name|hash  or  FILE_ERROR|name|expected|actual
  DOWNLOAD|name                    -> FILE|name|size|sha256, then <size> bytes,
                                      then client replies FILE_OK|.. or FILE_ERROR|.., server answers OK|..
  LOGOUT                           -> OK|Bye
"""
import logging
import os
import platform
import re
import socket
import threading
import traceback
import uuid
from datetime import datetime

import config
import protocol

# ---------------- Shared state ----------------
# username (lower-case key) -> (display_name, connection). Every access needs users_lock.
online_users = {}
users_lock = threading.Lock()

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,20}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


logger = logging.getLogger("server")


def setup_logging():
    """
    Send log records to BOTH the console and server.log.
    Format:  2026-12-11 20:16:30 | INFO    | message
    logging is thread-safe, so all client threads can write to the same file.
    """
    formatter = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s",
                                  datefmt="%Y-%m-%d %H:%M:%S")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()  # avoid duplicate lines if called twice

    file_handler = logging.FileHandler(config.LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)


def get_local_ip():
    """Find this device's real LAN IP (a UDP 'connect' sends no packets)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class Session:
    """Everything one client thread needs: its socket, reader, address and username."""

    def __init__(self, conn, addr):
        self.conn = conn
        self.reader = protocol.make_reader(conn)
        self.tag = f"{addr[0]}:{addr[1]}"
        self.username = None  # None = not logged in yet

    @property
    def who(self):
        return self.username or self.tag

    def send(self, *parts):
        """Send one protocol message built from parts."""
        protocol.send_msg(self.conn, protocol.build_msg(*parts))


# ---------------- User management ----------------
def register_user(username, conn):
    """Add username; False if taken. Check + insert are in ONE lock (no race condition)."""
    key = username.lower()
    with users_lock:
        if key in online_users:
            return False
        online_users[key] = (username, conn)
        return True


def unregister_user(username, conn):
    """Remove the user, only if the entry still belongs to THIS connection."""
    if username is None:
        return
    with users_lock:
        entry = online_users.get(username.lower())
        if entry and entry[1] is conn:
            del online_users[username.lower()]


def get_user_list():
    with users_lock:
        return sorted(name for name, _c in online_users.values())


# ---------------- File helpers ----------------
def safe_filename(name):
    """
    Return a safe plain filename, or None if the name is not acceptable.
    os.path.basename removes any folder part, so '../../secret.txt' becomes 'secret.txt'
    (this blocks "path traversal" attacks).
    """
    if name is None:
        return None
    name = os.path.basename(name.replace("\\", "/")).strip()
    if name in ("", ".", ".."):
        return None
    if config.DELIMITER in name or ";" in name or any(ord(c) < 32 for c in name):
        return None  # would break our text protocol
    if name.startswith(".") or name.endswith(".part"):
        return None  # hidden/temporary files are reserved for the server
    return name


def list_server_files():
    """Return [(filename, size_in_bytes)] for the files inside server_files/."""
    result = []
    for name in sorted(os.listdir(config.SERVER_FILES_DIR)):
        path = os.path.join(config.SERVER_FILES_DIR, name)
        if os.path.isfile(path) and safe_filename(name) == name:
            result.append((name, os.path.getsize(path)))
    return result


def remove_quietly(path):
    """Delete a file if it exists; never raise."""
    try:
        os.remove(path)
    except OSError:
        pass


# ---------------- RUN allow-list (Phase 3) ----------------
# SAFETY: the client can only pick a NAME from this dictionary. Each entry is a
# Python function written by us. Client text is NEVER passed to os.system()
# or subprocess, so this is NOT a remote shell.
def run_time():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def run_hostname():
    return socket.gethostname()


def run_server_info():
    return (f"OS: {platform.system()} {platform.release()}; "
            f"Python {platform.python_version()}; "
            f"Host: {socket.gethostname()}; IP: {get_local_ip()}; "
            f"Online users: {len(get_user_list())}")


def run_list_files():
    files = [name for name, _size in list_server_files()]
    return ", ".join(files) if files else "(no files)"


RUN_COMMANDS = {
    "TIME": run_time,
    "HOSTNAME": run_hostname,
    "SERVER_INFO": run_server_info,
    "LIST_FILES": run_list_files,
}


# ---------------- Command handlers ----------------
# Every handler has the signature  handler(session, args)

def cmd_users(session, args):
    session.send("OK", ",".join(get_user_list()))


def cmd_list_files(session, args):
    files = list_server_files()
    session.send("OK", ";".join(f"{name}:{size}" for name, size in files))


def cmd_run(session, args):
    if len(args) != 1 or not args[0].strip():
        session.send("ERROR", "Usage: RUN|command  (allowed: " + ", ".join(sorted(RUN_COMMANDS)) + ")")
        return
    name = args[0].strip().upper()
    func = RUN_COMMANDS.get(name)
    if func is None:
        logger.warning(f"[RUN] {session.who} requested unsupported command: {args[0]!r}")
        session.send("ERROR", f"Unsupported command: {args[0]}  (allowed: "
                     + ", ".join(sorted(RUN_COMMANDS)) + ")")
        return
    output = func()
    logger.info(f"[RUN] {session.who} ran {name}")
    session.send("OK", output)  # goes only to THIS client


def cmd_upload(session, args):
    """UPLOAD|filename|size|sha256 -- the client sends a file to the server."""
    # ----- 1. validate the request BEFORE accepting any bytes -----
    if len(args) != 3:
        session.send("ERROR", "Usage: UPLOAD|filename|size|sha256")
        return
    name = safe_filename(args[0])
    if name is None:
        session.send("ERROR", "Invalid filename")
        return
    try:
        size = int(args[1])
    except ValueError:
        session.send("ERROR", "Size must be a number")
        return
    if size < 0 or size > config.MAX_FILE_SIZE:
        session.send("ERROR", f"Size must be between 0 and {config.MAX_FILE_SIZE} bytes")
        return
    expected_hash = args[2].strip().lower()
    if not SHA256_PATTERN.match(expected_hash):
        session.send("ERROR", "Invalid SHA-256 (must be 64 hex characters)")
        return

    # ----- 2. tell the client to start sending the bytes -----
    session.send("OK", "READY")
    logger.info(f"[UPLOAD] {session.who} -> {name} ({size} bytes) started")

    # ----- 3. receive into a TEMP file; the real file is only touched on success -----
    final_path = os.path.join(config.SERVER_FILES_DIR, name)
    temp_path = os.path.join(config.SERVER_FILES_DIR, f".{uuid.uuid4().hex}.part")
    try:
        protocol.recv_file_bytes(session.reader, temp_path, size)
        actual_hash = protocol.sha256_file(temp_path)  # hash of what we really received
    except Exception:
        remove_quietly(temp_path)
        raise  # connection problem: the outer handler closes this client

    # ----- 4. compare hashes -----
    if actual_hash == expected_hash:
        os.replace(temp_path, final_path)  # now (and only now) the file becomes visible
        logger.info(f"[UPLOAD] {name} OK  sha256={actual_hash}")
        session.send("FILE_OK", name, actual_hash)
    else:
        remove_quietly(temp_path)  # corrupted data is never kept
        logger.error(f"[UPLOAD] {name} INTEGRITY ERROR expected={expected_hash} actual={actual_hash}")
        session.send("FILE_ERROR", name, expected_hash, actual_hash)


def cmd_download(session, args):
    """DOWNLOAD|filename -- the server sends a file to the client."""
    if len(args) != 1:
        session.send("ERROR", "Usage: DOWNLOAD|filename")
        return
    name = safe_filename(args[0])
    path = os.path.join(config.SERVER_FILES_DIR, name) if name else None
    if path is None or not os.path.isfile(path):
        logger.warning(f"[DOWNLOAD] {session.who} requested missing file: {args[0]!r}")
        session.send("ERROR", f"File not found: {args[0]}")
        return

    # Calculate the hash BEFORE sending and send it as metadata
    size = os.path.getsize(path)
    file_hash = protocol.sha256_file(path)
    session.send("FILE", name, size, file_hash)
    logger.info(f"[DOWNLOAD] {session.who} <- {name} ({size} bytes) started")
    protocol.send_file_bytes(session.conn, path)

    # The client verifies the hash and reports the result
    reply = protocol.recv_msg(session.reader)
    if reply is None:
        raise ConnectionError("Client disconnected before confirming the download")
    status, rest = protocol.parse_msg(reply)
    if status == "FILE_OK":
        logger.info(f"[DOWNLOAD] {name} verified OK by {session.who} sha256={file_hash}")
        session.send("OK", "Download confirmed")
    elif status == "FILE_ERROR":
        logger.error(f"[DOWNLOAD] {name} INTEGRITY ERROR reported by {session.who}")
        session.send("OK", "Integrity error recorded")
    else:
        session.send("ERROR", "Expected FILE_OK or FILE_ERROR")


def cmd_login(session, args):
    """LOGIN|username"""
    if session.username is not None:
        session.send("ERROR", f"Already logged in as {session.username}")
        return
    if len(args) != 1:
        session.send("ERROR", "Usage: LOGIN|username")
        return
    username = args[0].strip()
    if not USERNAME_PATTERN.match(username):
        session.send("ERROR", "Invalid username (use 1-20 letters, digits or _)")
        return
    if not register_user(username, session.conn):
        logger.warning(f"[LOGIN] {session.tag} rejected: '{username}' already taken")
        session.send("ERROR", f"Username '{username}' is already taken")
        return
    session.username = username
    logger.info(f"[LOGIN] {session.tag} logged in as '{username}'")
    session.send("OK", f"Welcome {username}")


# Commands that need a logged-in user (command name -> handler)
COMMANDS = {
    "USERS": cmd_users,
    "LIST_FILES": cmd_list_files,
    "RUN": cmd_run,
    "UPLOAD": cmd_upload,
    "DOWNLOAD": cmd_download,
}


# ---------------- One thread per client ----------------
def handle_client(conn, addr):
    """Runs in its own thread: serves ONE client until it leaves."""
    session = Session(conn, addr)
    logger.info(f"[CONNECT] client connected: {session.tag}")
    try:
        while True:
            msg = protocol.recv_msg(session.reader)
            if msg is None:  # client closed the connection or crashed
                logger.info(f"[DISCONNECT] {session.who} disconnected")
                break

            command, args = protocol.parse_msg(msg)

            if command == "LOGOUT":  # allowed at any time
                session.send("OK", "Bye")
                logger.info(f"[LOGOUT] {session.who} logged out")
                break

            if command == "LOGIN":
                cmd_login(session, args)
                continue

            if session.username is None:  # everything else needs a login
                session.send("ERROR", "Please login first: LOGIN|username")
                continue

            handler = COMMANDS.get(command)
            if handler is None:
                logger.warning(f"[PROTOCOL] {session.who} sent unknown command: {msg!r}")
                session.send("ERROR", f"Unknown command: {command or '(empty)'}")
                continue

            handler(session, args)

    except OSError as e:  # includes ConnectionResetError / BrokenPipeError / ConnectionError
        logger.warning(f"[CONNECTION] error with {session.who}: {e}")
    except Exception:
        # A bug must never kill the whole server: log it and drop only this client
        logger.error(f"Unexpected error with {session.who}:\n{traceback.format_exc()}")
    finally:
        unregister_user(session.username, conn)
        session.reader.close()
        conn.close()


# ---------------- Server main loop ----------------
def start_server():
    """Create the listening socket and start a thread for every new client."""
    setup_logging()
    os.makedirs(config.SERVER_FILES_DIR, exist_ok=True)  # make sure the folder exists

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_socket.bind((config.HOST, config.PORT))
    server_socket.listen()

    logger.info(f"[STARTUP] Server listening on {get_local_ip()}:{config.PORT}")
    logger.info(f"Sharing files from: {config.SERVER_FILES_DIR}")
    if config.SIMULATE_CORRUPTION:
        logger.warning("SIMULATE_CORRUPTION is ON (testing mode)")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            conn, addr = server_socket.accept()
            threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()
    except KeyboardInterrupt:
        logger.info("[SHUTDOWN] Server stopped by user.")
    finally:
        server_socket.close()


if __name__ == "__main__":
    start_server()