=====================================================================
 COMMUNICATION TECHNOLOGY - PYTHON SOCKET PROGRAMMING (FINAL PROJECT)
 TCP Client/Server Application
=====================================================================

WHAT IT DOES
  One Python TCP server + several clients (3 or more at the same time).
  Clients log in, list users and files, upload/download files verified with
  SHA-256, and run a few APPROVED commands on the server. The server logs
  everything to server.log.

REQUIREMENTS
  - Python 3.8 or newer (standard library only, nothing to install).
  - All devices on the same local network (Wi-Fi / LAN) for the multi-device demo.

PROJECT FILES
  config.py        Shared settings (HOST, PORT, chunk sizes, folders, log file)
  protocol.py      Message framing, message build/parse, SHA-256, file send/receive
  server.py        The server (one thread per client, commands, logging)
  client.py        The command-line client
  server_files/    Files the server shares (put files here to download them)
  downloads/       Where the client saves downloaded files
  server.log       Created automatically by the server
  README.txt       This file

---------------------------------------------------------------------
1) START THE SERVER  (on the server device)
---------------------------------------------------------------------
    python server.py

  It prints the server IP and port, for example:
    [STARTUP] Server listening on 192.168.1.20:1337
  Write that IP down: the clients need it.
  Stop the server with Ctrl+C.

  The port can be changed in config.py (PORT).

---------------------------------------------------------------------
2) START A CLIENT  (same device in another window, or another device)
---------------------------------------------------------------------
    python client.py

  - "Server IP": type the IP printed by the server.
        Same device test: just press Enter (uses 127.0.0.1).
  - "Username": choose a name (1-20 letters, digits or _).
        A name that is already online is rejected (not case-sensitive),
        and you are asked for another one.
  Open as many clients as you like (at least 3 for the demo).

  IMPORTANT for a second device:
    Copy the whole project folder to it (it needs config.py, protocol.py,
    client.py). Make sure the server device's firewall allows incoming TCP
    connections on port 1337, otherwise the client cannot connect.
      Windows: Windows Defender Firewall -> Advanced settings -> Inbound Rules
               -> New Rule -> Port -> TCP 1337 -> Allow.

---------------------------------------------------------------------
3) CLIENT COMMANDS
---------------------------------------------------------------------
  users               Show the online users                    (USERS)
  files               List the files on the server             (LIST_FILES)
  run time            Server date/time                         (RUN|TIME)
  run hostname        Server device name                       (RUN|HOSTNAME)
  run server_info     OS, Python version, host, IP, user count (RUN|SERVER_INFO)
  run list_files      File names on the server                 (RUN|LIST_FILES)
  upload <path>       Upload a file from this device           (UPLOAD)
                        example: upload C:\Users\me\report.pdf
                        example: upload photo.png
  download <name>     Download a file from the server          (DOWNLOAD)
                        example: download large_file.bin
                        saved into the downloads/ folder
  help                Show the command list
  quit                Log out and disconnect                   (LOGOUT)

  Anything else you type is sent to the server as-is, so you can show how
  invalid commands are handled (for example:  foo   or   run format ).

---------------------------------------------------------------------
4) FILE LOCATIONS
---------------------------------------------------------------------
  Files the server shares ........ server_files/
  Files uploaded by clients ...... server_files/   (same folder)
  Files downloaded by clients .... downloads/      (next to client.py)
  Server log ..................... server.log      (next to server.py)

  Sample files already included in server_files/:
    hello.txt (tiny text), sample_image.png (binary image),
    large_file.bin (2 MB, sent in hundreds of chunks).

---------------------------------------------------------------------
5) HOW SHA-256 VERIFICATION WORKS
---------------------------------------------------------------------
  Upload:   client calculates SHA-256 -> sends UPLOAD|name|size|sha256 ->
            server says OK|READY -> client sends the file in chunks ->
            server saves it to a temporary file and calculates SHA-256 again ->
            same hash : FILE_OK|name|hash       (file is stored)
            different : FILE_ERROR|name|expected|actual (file is deleted)
  Download: server calculates SHA-256 -> sends FILE|name|size|sha256 and the
            file in chunks -> client saves it to a temporary file, calculates
            SHA-256 again, shows both hashes ->
            same hash : file kept, client tells the server FILE_OK
            different : file deleted, client tells the server FILE_ERROR
  A transfer is reported as successful ONLY when both hashes match.

  Prove it works (integrity error test):
    Set the environment variable below BEFORE starting the sending side
    (server for a download test, client for an upload test). It flips one
    byte while sending, so the receiver must report an integrity error.
        Windows (cmd):    set SIMULATE_CORRUPTION=1
        Windows (PowerShell): $env:SIMULATE_CORRUPTION="1"
        Linux / macOS:    export SIMULATE_CORRUPTION=1
    Do NOT set it for the normal demo.

---------------------------------------------------------------------
6) PROTOCOL (text messages end with a newline, fields separated by '|')
---------------------------------------------------------------------
  Client -> Server                       Server -> Client
  LOGIN|username                         OK|Welcome username  / ERROR|reason
  USERS                                  OK|ali,bob,cat
  LIST_FILES                             OK|file1:size;file2:size
  RUN|TIME                               OK|2026-12-11 20:16:17
  RUN|HOSTNAME                           OK|my-pc
  RUN|SERVER_INFO                        OK|OS: ...; Python ...; Host: ...
  UPLOAD|name|size|sha256                OK|READY ... FILE_OK|name|hash
                                                  or FILE_ERROR|name|exp|act
  DOWNLOAD|name                          FILE|name|size|sha256 + bytes
                                                  or ERROR|File not found
  FILE_OK|name|hash / FILE_ERROR|...     OK|... (after a download)
  LOGOUT                                 OK|Bye

  Safety: RUN accepts ONLY the four names above. Each is a function written
  in server.py. Client text is never executed, so there is NO remote shell.
  Filenames are cleaned with os.path.basename (no ../ path tricks).

---------------------------------------------------------------------
7) DEMO CHECKLIST
---------------------------------------------------------------------
  [ ] Start server -> it shows IP and port
  [ ] Start 3 clients (ideally one from a different device) and log in
  [ ] Try a duplicate username -> rejected, asked again
  [ ] users                      (all online users)
  [ ] files                      (server file list)
  [ ] download large_file.bin    (expected hash = calculated hash)
  [ ] upload a file              (sent hash = server hash)
  [ ] run time  and  run hostname (output only to the client that asked)
  [ ] download nothere.txt  and  run format   (errors, server keeps running)
  [ ] Integrity failure test (SIMULATE_CORRUPTION=1) -> integrity error
  [ ] Close one client with Ctrl+C -> server keeps running, user disappears
  [ ] Open server.log and show the events

---------------------------------------------------------------------
8) LOG FILE (server.log)
---------------------------------------------------------------------
  Format:  date time | LEVEL | message
  Records: startup, connections, logins (accepted/rejected), uploads and
  downloads with their SHA-256 and result, RUN requests, unsupported
  commands, missing files, integrity errors, connection errors, logouts and
  disconnections.

---------------------------------------------------------------------
9) TROUBLESHOOTING
---------------------------------------------------------------------
  "Connection refused" / timeout
      -> Is the server running? Correct IP? Same network? Firewall on port 1337?
  "Address already in use"
      -> An old server is still running, or change PORT in config.py (server
         AND client must use the same PORT).
  Download says "File not found"
      -> The file must be inside server_files/ (check with the 'files' command).