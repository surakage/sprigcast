import os, subprocess, sys, time, fractions, threading
import av
from sprigcast.output import tls_bridge, rtmp_pieces
D, FPS, KBPS = 20, 30, 6000
cert, key = sys.argv[1], sys.argv[2]
here = os.path.dirname(os.path.abspath(__file__))
def tag(t, body, ms):
    h = bytes([t]) + len(body).to_bytes(3, "big") + (ms & 0xFFFFFF).to_bytes(3, "big") + bytes([ms >> 24]) + bytes(3)
    return h + body + (11 + len(body)).to_bytes(4, "big")
def run(name, chunk, tls, bridge):
    p = subprocess.Popen([sys.executable, os.path.join(here, "server.py"), cert, key, str(chunk), str(int(tls))], stdout=subprocess.PIPE, text=True)
    port = int(p.stdout.readline())
    url = f"{'rtmps' if tls else 'rtmp'}://localhost:{port}/live2/key"
    if bridge:
        import ssl
        b = tls_bridge.Bridge("localhost", port, ssl.create_default_context(cafile=cert))
        url = f"rtmp://127.0.0.1:{b.port}/live2/key"
    out = av.open(url, "w", format="data", options={"tls_verify": "0", "flush_packets": "1", "tcp_nodelay": os.environ.get("ND", "0")})
    st = out.add_data_stream(None) if hasattr(out, "add_data_stream") else out.add_stream("bin_data")
    def put(b):
        q = av.Packet(b); q.stream = st; q.pts = q.dts = put.n; put.n += 1; q.time_base = fractions.Fraction(1, 1000); out.mux(q)
    put.n = 0
    put(b"FLV\x01\x05\0\0\0\x09\0\0\0\0")
    size = KBPS * 125 // FPS
    c0, m0, t0 = time.process_time(), time.thread_time(), time.perf_counter(); inside = 0
    for i in range(D * FPS):
        a = time.perf_counter()
        put(tag(9, b"\x27\x01\0\0\0" + os.urandom(size), i * 1000 // FPS))
        inside += time.perf_counter() - a
        time.sleep(max(0, t0 + (i + 1) / FPS - time.perf_counter()))
    w = time.perf_counter() - t0
    r = f"{name}: process {100*(time.process_time()-c0)/w:.2f}% of a core, sending thread {100*(time.thread_time()-m0)/w:.2f}%, inside send {100*inside/w:.1f}%"
    try: out.close()
    except Exception as e: r += f" close: {e}"
    p.wait(10); print(r, "|", p.stdout.read().split("\n"), flush=True)
print(sys.platform, av.library_versions["libavformat"])
for a in (("rtmp 128", 0, False, False), ("rtmp 4096", 4096, False, False), ("rtmps 128 (YouTube now)", 0, True, False),
          ("rtmps 4096 (asked by server)", 4096, True, False), ("rtmps bridge", 0, True, True)):
    try: run(*a)
    except Exception as e: print(a[0], "FAILED", type(e).__name__, e, flush=True)
