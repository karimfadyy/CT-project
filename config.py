"""
config.py
Shared settings used by BOTH server.py and client.py.
Never hard-code these values anywhere else.
"""
import os

# ---------------- Network settings ----------------
# Server binds to 0.0.0.0 so it accepts connections on ALL network cards
# (needed so clients on other devices can reach it).
HOST = "0.0.0.0"

# Default server address the client suggests (127.0.0.1 = same device, for local tests).
# For a real test, the client types the server's real LAN IP instead.
DEFAULT_SERVER_IP = "127.0.0.1"

PORT = 1337

# ---------------- Protocol settings ----------------
ENCODING = "utf-8"       # used to encode/decode text messages
DELIMITER = "|"          # separates command and arguments: COMMAND|ARG1|ARG2
MAX_LINE = 4096          # max length of one text message (protects against huge lines)

# ---------------- File transfer settings ----------------
CHUNK_SIZE = 4096        # bytes sent/received per chunk
HASH_CHUNK_SIZE = 65536  # bytes read per step when computing SHA-256
MAX_FILE_SIZE = 500 * 1024 * 1024  # largest upload the server accepts (500 MB)

# DEMO / TESTING ONLY: when True, the SENDING side flips one byte of the file
# while sending (after the SHA-256 was already calculated), so the receiver
# MUST report an integrity error. Use it to prove that hash checking works.
# Turn it on with:  Windows: set SIMULATE_CORRUPTION=1   Linux/Mac: export SIMULATE_CORRUPTION=1
SIMULATE_CORRUPTION = os.environ.get("SIMULATE_CORRUPTION") == "1"

# ---------------- Folders / files ----------------
# Paths are built relative to this file so the project works on any machine.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_FILES_DIR = os.path.join(BASE_DIR, "server_files")
DOWNLOADS_DIR = os.path.join(BASE_DIR, "downloads")
LOG_FILE = os.path.join(BASE_DIR, "server.log")