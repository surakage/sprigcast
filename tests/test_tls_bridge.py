"""(Maple, build 22) rtmps on a Mac goes through Python's TLS: FFmpeg's SecureTransport layer stalled after a few
frames. The bridge carries every byte both ways and checks the certificate. YouTube goes through it on every computer."""
import shutil
import socket
import ssl
import subprocess
import threading

import pytest

from sprigcast.output import tls_bridge


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    from sprigcast.output import rtmp_pieces

    monkeypatch.delenv("SPRIGCAST_RTMP_SMALL_PIECES", raising=False)
    monkeypatch.setattr(rtmp_pieces, "_as_before", set())
    monkeypatch.setattr(tls_bridge, "_own_way", set())


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_youtube_goes_through_the_bridge_on_every_computer(monkeypatch, platform):
    """(SC-QEEB52: over half a core of a 4-thread PC went on YouTube's 128-byte pieces) Only YouTube: Kick and Twitch
    ask for bigger ones themselves."""
    from sprigcast.output import rtmp_pieces

    youtube, kick = "rtmps://a.rtmps.youtube.com:443/live2/key", "rtmps://fa7.global-contribute.live-video.net/app/key"
    assert tls_bridge.needed(youtube, platform)
    assert not tls_bridge.needed(kick, platform) and not tls_bridge.needed("rtmp://a.rtmp.youtube.com/live2/k", platform)
    assert not tls_bridge.needed("rtmps://notyoutube.com/live2/key", platform)
    rtmp_pieces._as_before.add("a.rtmps.youtube.com")  # it closed at once, or its words weren't understood
    assert not tls_bridge.needed(youtube, platform) and tls_bridge.needed(youtube, "darwin")
    rtmp_pieces._as_before.clear()
    tls_bridge._own_way.add("a.rtmps.youtube.com")
    assert not tls_bridge.needed(youtube, platform) and tls_bridge.needed(youtube, "darwin")
    tls_bridge._own_way.clear()
    monkeypatch.setenv("SPRIGCAST_RTMP_SMALL_PIECES", "1")
    assert tls_bridge.through(youtube, platform) == youtube and tls_bridge.needed(youtube, "darwin")


def test_only_rtmps_on_a_mac_goes_through_the_bridge():
    assert tls_bridge.through("rtmps://live.example.com:443/live2/key", "linux") == \
        "rtmps://live.example.com:443/live2/key"
    assert tls_bridge.through("rtmp://a.rtmp.youtube.com/live2/key", "darwin") == "rtmp://a.rtmp.youtube.com/live2/key"
    assert tls_bridge.needed("RTMPS://x/app/k", "darwin") and not tls_bridge.needed("srt://x:9000", "darwin")


@pytest.fixture
def tls_server(tmp_path):
    if not shutil.which("openssl"):
        pytest.skip("no openssl to make a test certificate")
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=DNS:localhost", "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True)
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(cert, key)
    listener = socket.create_server(("127.0.0.1", 0))
    got = bytearray()
    done = threading.Event()

    def serve():
        conn, _ = listener.accept()
        try:
            with server_ctx.wrap_socket(conn, server_side=True) as tls:
                tls.sendall(b"hello")  # the server speaks first now and then (RTMP acks), mid-stream
                while chunk := tls.recv(65536):
                    got.extend(chunk)
                    if len(got) >= 1_000_000 and not done.is_set():
                        tls.sendall(b"ack")
                        done.set()
        except ssl.SSLError:  # the bridge turned the certificate down
            pass
        finally:
            listener.close()

    served = threading.Thread(target=serve, daemon=True)
    served.start()
    client_ctx = ssl.create_default_context(cafile=str(cert))
    port = listener.getsockname()[1]
    yield port, client_ctx, got, served


def test_the_bridge_carries_every_byte_both_ways_over_tls(tls_server):
    port, ctx, got, served = tls_server
    bridge = tls_bridge.Bridge("localhost", port, ctx)
    sent = bytes(range(256)) * 12_000  # ~3 MB, more than the bridge holds at once
    heard = bytearray()
    with socket.create_connection(("127.0.0.1", bridge.port)) as plain:
        reader = threading.Thread(target=lambda: [heard.extend(c) for c in iter(lambda: plain.recv(4096), b"")],
                                  daemon=True)
        reader.start()
        plain.sendall(sent)
        plain.shutdown(socket.SHUT_WR)
        bridge.thread.join(10)
        reader.join(5)
    served.join(10)  # the server reads the last bytes after the bridge has handed them on and closed
    assert not bridge.thread.is_alive()
    assert bytes(got) == sent, (len(got), len(sent), bridge.ended)
    assert bytes(heard).startswith(b"hello") and b"ack" in bytes(heard)


def test_a_server_with_a_wrong_certificate_is_not_trusted(tls_server):
    port, _, got, _ = tls_server
    bridge = tls_bridge.Bridge("localhost", port)  # the system's trust: the test certificate isn't in it
    with socket.create_connection(("127.0.0.1", bridge.port)) as plain:
        plain.settimeout(5)
        assert plain.recv(10) == b""  # closed: nothing reaches the server
    bridge.thread.join(5)
    assert "couldn't reach the server" in bridge.ended and not got
    assert tls_bridge._own_way == {"localhost"}  # on a PC, the next try is FFmpeg's own


def test_a_bridge_nobody_takes_closes(monkeypatch):
    monkeypatch.setattr(tls_bridge, "ACCEPT_S", 0.2)
    bridge = tls_bridge.Bridge("localhost", 9)
    bridge.thread.join(3)
    assert bridge.ended == "nobody connected"
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", bridge.port), timeout=1)


@pytest.mark.parametrize("small", ["0", "1"])
def test_ffmpeg_streams_rtmp_through_the_bridge_to_a_tls_server(tmp_path, monkeypatch, small):
    """The whole way: FFmpeg's RTMP -> the bridge -> TLS -> an RTMP server, every frame arrives. Asked for bigger
    pieces (rtmp_pieces.py), FFmpeg tells the server so."""
    import time

    import av
    import numpy as np

    from sprigcast.output import stream as stream_mod
    from test_stream import free_port, needs_ffmpeg, rtmp_server

    if not shutil.which("ffmpeg") or not shutil.which("openssl"):
        pytest.skip("needs ffmpeg and openssl")
    del needs_ffmpeg
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=DNS:localhost", "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True)
    plain_port, out = free_port(), tmp_path / "got.flv"
    server = rtmp_server(plain_port, out)
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(cert, key)
    front = socket.create_server(("127.0.0.1", 0))
    said = bytearray()

    def terminate():  # TLS in, plain RTMP on to ffmpeg (what YouTube's ingest does on its side)
        conn, _ = front.accept()
        tls = server_ctx.wrap_socket(conn, server_side=True)
        back = socket.create_connection(("127.0.0.1", plain_port))

        def copy(a, b):
            try:
                while data := a.recv(65536):
                    if a is tls:
                        said.extend(data)
                    b.sendall(data)
            except OSError:
                pass
            finally:
                for s in (a, b):
                    try:
                        s.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

        threading.Thread(target=copy, args=(back, tls), daemon=True).start()
        copy(tls, back)

    threading.Thread(target=terminate, daemon=True).start()
    time.sleep(0.5)
    monkeypatch.setenv("SPRIGCAST_RTMP_SMALL_PIECES", small)
    monkeypatch.setattr(tls_bridge, "needed", lambda url, platform=None: url.startswith("rtmps://"))
    trusted = ssl.create_default_context(cafile=str(cert))
    monkeypatch.setattr(tls_bridge.ssl, "create_default_context", lambda: trusted)
    container = stream_mod.open_ingest(f"rtmps://localhost:{front.getsockname()[1]}/app/secretkey")
    video = container.add_stream("libx264", rate=30)
    video.width, video.height, video.pix_fmt = 160, 96, "yuv420p"
    video.codec_context.options = {"preset": "ultrafast", "tune": "zerolatency", "g": "30"}
    frames = 90
    for n in range(frames):
        frame = av.VideoFrame.from_ndarray(np.full((96, 160, 3), n % 255, np.uint8), format="rgb24")
        frame.pts = n
        for packet in video.encode(frame.reformat(format="yuv420p")):
            container.mux(packet)
    for packet in video.encode():
        container.mux(packet)
    container.close()
    server.wait(15)
    with av.open(str(out)) as got:
        assert sum(1 for _ in got.decode(video=0)) == frames
    from sprigcast.output import rtmp_pieces

    assert (rtmp_pieces.ask(rtmp_pieces.PIECE)[8:] in bytes(said)) is (small == "0")
