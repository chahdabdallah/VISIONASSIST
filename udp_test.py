import socket

server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
server.bind(("0.0.0.0", 7882))
server.settimeout(30)

print("UDP test server listening on port 7882", flush=True)

try:
    while True:
        try:
            data, address = server.recvfrom(4096)
        except socket.timeout:
            continue

        print(f"RECEIVED {len(data)} bytes from {address}", flush=True)
        server.sendto(b"VISIONASSIST_UDP_OK", address)
        print(f"REPLIED to {address}", flush=True)
except KeyboardInterrupt:
    pass
finally:
    server.close()
