"""
protocol.py
Message helpers shared by server and client.

Why this file exists:
TCP is a byte STREAM, not a sequence of messages. Two messages can arrive
glued together, or one message can arrive split in two. To solve this
(called "framing") every text message ends with a newline '\\n', and the
receiver reads until it finds that newline.

Rule: server.py and client.py must NEVER call sock.send()/sock.recv()
directly for text messages. They use send_msg() and recv_msg() only.
"""
import config


def make_reader(sock):
    """
    Create a buffered binary reader for a socket.
    Call this ONCE per connection and reuse it for every recv_msg() call.
    The reader keeps any extra bytes it already read, so nothing is lost
    (important later in Phase 4 when file bytes follow a text message).
    """
    return sock.makefile("rb")


def send_msg(sock, text):
    """Send one text message, terminated by '\\n'."""
    data = (text + "\n").encode(config.ENCODING)
    sock.sendall(data)  # sendall() guarantees ALL bytes are sent (send() may not)


def recv_msg(reader):
    """
    Receive one text message (reads until '\\n').
    Returns:
        the message text without the '\\n', or
        None if the other side closed the connection.
    """
    line = reader.readline(config.MAX_LINE)
    if not line:  # empty bytes -> connection closed by the other side
        return None
    return line.decode(config.ENCODING).rstrip("\r\n")


def build_msg(*parts):
    """Build 'A|B|C' from parts. Example: build_msg('OK', 'Bye') -> 'OK|Bye'."""
    return config.DELIMITER.join(str(p) for p in parts)


def parse_msg(text):
    """
    Split 'COMMAND|ARG1|ARG2' into (COMMAND, [ARG1, ARG2]).
    The command is upper-cased so 'login' and 'LOGIN' are the same.
    """
    parts = text.split(config.DELIMITER)
    return parts[0].strip().upper(), parts[1:]