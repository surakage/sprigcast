"""Decode out.ts with PyAV: report streams, sizes per second, keyframes and any decode errors."""
import sys
import av

c = av.open(sys.argv[1], format="mpegts")
print("streams:", [(s.type, s.codec_context.name) for s in c.streams])
sizes, audio, errors = [], 0, 0
for packet in c.demux():
    try:
        for frame in packet.decode():
            if packet.stream.type == "video":
                sizes.append((round(float(frame.pts * packet.stream.time_base), 2), frame.width, frame.height, frame.key_frame))
            else:
                audio += frame.samples
    except av.AVError as e:
        errors += 1
        print("decode error:", e)
print("video frames:", len(sizes), "first:", sizes[:2], "last:", sizes[-2:])
print("sizes seen:", sorted({(w, h) for _, w, h, _ in sizes}))
print("keyframes at:", [t for t, _, _, k in sizes if k])
print("audio samples:", audio, f"(~{audio / 48000:.2f} s)")
print("errors:", errors)
print("PASS" if sizes and not errors and len({(w, h) for _, w, h, _ in sizes}) == 2 and audio > 48000 else "FAIL")
