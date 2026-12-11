"""
server.py  --  PHASE 2
Multi-client TCP server with LOGIN / LOGOUT / USERS.

What's new compared to Phase 1:
  * A new Thread is started for every client, so one client never blocks the others.
  * A shared dictionary of online users, protected by a Lock.
  * Commands are refused until the client has logged in.
  * Duplicate usernames are rejected.
"""
import re
import socket
import threading

import config
import protocol

# ---------------- Shared state ----------------
# username (lower-case key) -> (display_name, connection)
# Many threads read/write this dictionary, so EVERY access must hold users_lock.
online_users = {}
users_lock = threading.Lock()

# Allowed usernames: letters, digits, underscore, 1-20 characters
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,20}$")


def get_local_ip():
    """
    Find this device's real LAN IP (the one other devices must type in the client).
    A UDP 'connect' sends no packets; it only makes the OS pick the network interface.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# ---------------- User management ----------------
def register_user(username, conn):
    """
    Add username to the online list.
    Returns True on success, False if the name is already taken.
    The check and the insert happen inside ONE lock, so two clients
    can't grab the same name at the same moment (no race condition).
    """
    key = username.lower()  # 'Ali' and 'ali' count as the same name
    with users_lock:
        if key in online_users:
            return False
        online_users[key] = (username, conn)
        return True


def unregister_user(username, conn):
    """Remove the user, but only if the entry still belongs to THIS connection."""
    if username is None:
        return
    key = username.lower()
    with users_lock:
        entry = online_users.get(key)
        if entry and entry[1] is conn:
            del online_users[key]


def get_user_list():
    """Return a sorted list of online usernames (copied while holding the lock)."""
    with users_lock:
        return sorted(name for name, _conn in online_users.values())


# ---------------- Command handlers ----------------
def handle_login(conn, args):
    """
    LOGIN|username
    Returns the username on success, or None if login failed.
    """
    if len(args) != 1:
        protocol.send_msg(conn, protocol.build_msg("ERROR", "Usage: LOGIN|username"))
        return None

    username = args[0].strip()
    if not USERNAME_PATTERN.match(username):
        protocol.send_msg(conn, protocol.build_msg(
            "ERROR", "Invalid username (use 1-20 letters, digits or _)"))
        return None

    if not register_user(username, conn):
        protocol.send_msg(conn, protocol.build_msg(
            "ERROR", f"Username '{username}' is already taken"))
        return None

    protocol.send_msg(conn, protocol.build_msg("OK", f"Welcome {username}"))
    return username


def handle_users(conn):
    """USERS -> OK|user1,user2,user3"""
    users = get_user_list()
    protocol.send_msg(conn, protocol.build_msg("OK", ",".join(users)))


# ---------------- One thread per client ----------------
def handle_client(conn, addr):
    """Runs in its own thread: serves ONE client until it leaves."""
    tag = f"{addr[0]}:{addr[1]}"
    print(f"[+] Client connected: {tag}")
    reader = protocol.make_reader(conn)
    username = None  # None means "not logged in yet"

    try:
        while True:
            msg = protocol.recv_msg(reader)

            if msg is None:  # client closed the connection or crashed
                print(f"[-] {username or tag} disconnected")
                break

            command, args = protocol.parse_msg(msg)

            # --- LOGOUT works at any time ---
            if command == "LOGOUT":
                protocol.send_msg(conn, protocol.build_msg("OK", "Bye"))
                print(f"[-] {username or tag} logged out")
                break

            # --- LOGIN ---
            if command == "LOGIN":
                if username is not None:
                    protocol.send_msg(conn, protocol.build_msg(
                        "ERROR", f"Already logged in as {username}"))
                else:
                    username = handle_login(conn, args)
                    if username:
                        print(f"[*] {tag} logged in as '{username}'")
                continue

            # --- Everything else needs a login first ---
            if username is None:
                protocol.send_msg(conn, protocol.build_msg(
                    "ERROR", "Please login first: LOGIN|username"))
                continue

            # --- Logged-in commands ---
            if command == "USERS":
                handle_users(conn)
            else:
                # Phase 3 will replace this with the full command parser
                protocol.send_msg(conn, protocol.build_msg(
                    "ERROR", f"Unknown command: {command}"))

    except (ConnectionResetError, BrokenPipeError, OSError) as e:
        # Client died suddenly: report it, but keep the SERVER alive
        print(f"[!] Connection error with {username or tag}: {e}")
    finally:
        # Always clean up, whatever happened
        unregister_user(username, conn)
        reader.close()
        conn.close()


# ---------------- Server main loop ----------------
def start_server():
    """Create the listening socket and start a thread for every new client."""
    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_socket.bind((config.HOST, config.PORT))
    server_socket.listen()

    print(f"Server listening on {get_local_ip()}:{config.PORT}")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            conn, addr = server_socket.accept()
            # daemon=True: these threads won't keep the program alive after Ctrl+C
            t = threading.Thread(target=handle_client, args=(conn, addr), daemon=True)
            t.start()
            # accept() runs again immediately -> the next client is NOT blocked
    except KeyboardInterrupt:
        print("\nServer stopped by user.")
    finally:
        server_socket.close()

def karim():
    pass

if __name__ == "__main__":
    start_server()