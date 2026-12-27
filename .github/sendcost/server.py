"""A little RTMP(S) server: says yes to connect/createStream/publish, asks for `chunk` (0: nothing), drains the rest."""
import os, socket, ssl, struct, sys
cert, key, chunk, tls = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4] == "1"
L = socket.create_server(("127.0.0.1", 0)); print(L.getsockname()[1], flush=True)
c, _ = L.accept(); c.setsockopt(6, 1, 1)
if tls:
    sc = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); sc.load_cert_chain(cert, key); c = sc.wrap_socket(c, server_side=True)
def take(n):
    b = b""
    while len(b) < n:
        d = c.recv(n - len(b))
        if not d: raise EOFError
        b += d
    return b
def msg(kind, body, cs=3, sid=0):
    h = bytes([cs]) + bytes(3) + len(body).to_bytes(3, "big") + bytes([kind]) + sid.to_bytes(4, "little")
    size = chunk or 128
    c.sendall(h + b"".join((bytes([0xC0 | cs]) if i else b"") + body[i:i + size] for i in range(0, len(body), size)))
s = lambda t: b"\x02" + struct.pack(">H", len(t)) + t.encode()
num = lambda v: b"\x00" + struct.pack(">d", v)
k = lambda t: struct.pack(">H", len(t)) + t.encode()
c1 = take(1537); r = os.urandom(1528); c.sendall(b"\x03" + bytes(8) + r + c1[1:]); take(1536)
if chunk: c.sendall(b"\x02" + bytes(3) + (4).to_bytes(3, "big") + b"\x01" + bytes(4) + chunk.to_bytes(4, "big"))
rd, last, total = 128, {}, 0
try:
    while True:
        b0 = take(1)[0]; f, cs = b0 >> 6, b0 & 63
        h = take([11, 7, 3, 0][f]); size, kind, sid, got, late = last.get(cs, (0, 0, 0, b"", 0))
        if f < 3: late = h[:3] == b"\xff\xff\xff"
        if f < 2: size, kind = int.from_bytes(h[3:6], "big"), h[6]
        if late: take(4)
        got += take(min(rd, size - len(got)))
        if len(got) < size: last[cs] = (size, kind, sid, got, late); continue
        last[cs] = (size, kind, sid, b"", late)
        if kind == 1: rd = int.from_bytes(got, "big"); print("sender uses", rd, flush=True)
        if kind == 20:
            n = struct.unpack(">H", got[1:3])[0]; name = got[3:3 + n].decode(); tx = struct.unpack(">d", got[4 + n:12 + n])[0]
            if name == "connect":
                msg(20, s("_result") + num(tx) + b"\x05\x03" + k("level") + s("status") + k("code") + s("NetConnection.Connect.Success") + b"\0\0\x09")
            elif name == "createStream": msg(20, s("_result") + num(tx) + b"\x05" + num(1))
            elif name == "publish":
                msg(20, s("onStatus") + num(0) + b"\x05\x03" + k("level") + s("status") + k("code") + s("NetStream.Publish.Start") + b"\0\0\x09", 5, 1)
                break
    while (d := c.recv(1 << 20)): total += len(d)
except (EOFError, OSError) as e: print("server:", type(e).__name__, flush=True)
print("took", total, flush=True)
