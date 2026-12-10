"""Decode out.ts with PyAV: report streams, sizes per second, keyframes and any decode errors."""
import os
import sys
import av

c = av.open(sys.argv[1], format="mpegts")
print("streams:", [(s.type, s.codec_context.name if s.codec_context else None) for s in c.streams])
notes = []  # SprigCast rotation track (PID 0x102, ROTATION=1)
sizes, audio, errors = [], 0, 0
pcm = []
for packet in c.demux():
    if packet.stream.type == "data":
        if packet.size:
            notes.append((float(packet.pts * packet.time_base) if packet.pts is not None else None, bytes(packet).hex()))
        continue
    try:
        for frame in packet.decode():
            if packet.stream.type == "video":
                if not sizes:
                    # what the stream says about its colours (BT.709 = 1; full range = 2 / JPEG)
                    print("colours:", {k: str(getattr(frame, k, "?")) for k in ("colorspace", "color_range", "color_primaries", "color_trc")})
                if os.environ.get("PAUSE") == "1" and abs(float(frame.pts * packet.stream.time_base) - 2.2) < 0.02:
                    frame.to_image().save("pause-frame.png")  # the cover at 1.2 s (stream starts at 1.0)
                sizes.append((round(float(frame.pts * packet.stream.time_base), 2), frame.width, frame.height, frame.key_frame))
            else:
                audio += frame.samples
                pcm.append(frame.to_ndarray()[0].astype("float64").ravel())
    except av.AVError as e:
        errors += 1
        print("decode error:", e)
print("video frames:", len(sizes), "first:", sizes[:2], "last:", sizes[-2:])
print("sizes seen:", sorted({(w, h) for _, w, h, _ in sizes}))
print("keyframes at:", [t for t, _, _, k in sizes if k])
print("audio samples:", audio, f"(~{audio / 48000:.2f} s)")
print("errors:", errors)
clean = False
try:
    import numpy as np
    x = np.concatenate(pcm)[48000:48000 * 3]  # skip the start
    spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    freqs = np.fft.rfftfreq(len(x), 1 / 48000)
    tone = spectrum[(freqs > 430) & (freqs < 450)].sum() ** 2
    total = (spectrum ** 2).sum()
    purity = tone / total
    print(f"sound: peak {20 * np.log10(np.abs(x).max() + 1e-12):.1f} dBFS (tone sent at -12.3), 440 Hz share of energy {purity:.3f}")
    clean = purity > 0.9
except Exception as e:
    print("sound check skipped:", e)
print("SOUND CLEAN" if clean else "SOUND DIRTY")
print("PASS" if sizes and not errors and len({(w, h) for _, w, h, _ in sizes}) == 2 and audio > 48000 else "FAIL")
if notes:
    print("rotation notes:", notes)
