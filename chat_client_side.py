"""
client.py  --  PHASE 2
TCP client with a login step, then a request/response command loop.

What's new compared to Phase 1:
  * After connecting, the client must LOGIN with a username.
    If the server rejects it (e.g. duplicate name), the user is asked again.
  * Commands are typed in protocol form, e.g.  USERS   or   LOGOUT
    ('quit' is still accepted as a shortcut for LOGOUT).
"""
import socket

import config
import protocol


def connect_to_server():
    """Ask for the server IP, then connect. Returns the socket, or None on failure."""
    ip = input(f"Server IP [{config.DEFAULT_SERVER_IP}]: ").strip()
    if not ip:
        ip = config.DEFAULT_SERVER_IP

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((ip, config.PORT))
    except (ConnectionRefusedError, socket.timeout, OSError) as e:
        print(f"Could not connect to {ip}:{config.PORT} -> {e}")
        sock.close()
        return None

    print(f"Connected to {ip}:{config.PORT}")
    return sock


def login(sock, reader):
    """
    Keep asking for a username until the server accepts it.
    Returns the username, or None if the connection was lost / user gave up.
    """
    while True:
        name = input("Username (or 'quit'): ").strip()
        if not name:
            continue
        if name.lower() == "quit":
            return None

        protocol.send_msg(sock, protocol.build_msg("LOGIN", name))
        reply = protocol.recv_msg(reader)

        if reply is None:
            print("Server closed the connection.")
            return None

        status, _args = protocol.parse_msg(reply)
        if status == "OK":
            print(f"Server: {reply}")
            return name

        # Rejected (duplicate / invalid name): show the reason and ask again
        print(f"Server: {reply}")


def command_loop(sock, reader):
    """Send commands and print the replies until the user logs out."""
    print("\nCommands: USERS, LOGOUT   (type 'quit' to exit)")
    while True:
        text = input("> ").strip()
        if not text:
            continue

        if text.lower() == "quit":
            text = "LOGOUT"

        protocol.send_msg(sock, text)
        reply = protocol.recv_msg(reader)

        if reply is None:
            print("Server closed the connection.")
            break
        print(f"Server: {reply}")

        if text.upper() == "LOGOUT":
            break


def main():
    sock = connect_to_server()
    if sock is None:
        return

    reader = protocol.make_reader(sock)
    try:
        if login(sock, reader) is not None:
            command_loop(sock, reader)
        else:
            # Never logged in: still tell the server we're leaving cleanly
            try:
                protocol.send_msg(sock, "LOGOUT")
            except OSError:
                pass
    except (ConnectionResetError, BrokenPipeError, OSError) as e:
        print(f"Connection lost: {e}")
    except KeyboardInterrupt:
        print("\nClient closed.")
    finally:
        reader.close()
        sock.close()


if __name__ == "__main__":
    main()