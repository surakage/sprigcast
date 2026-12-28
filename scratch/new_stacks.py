"""The stacks of blocks in b that aren't in a (by address), grouped, biggest first: innermost 14 non-allocator frames."""
import collections, re, subprocess, sys
a, b = sys.argv[1], sys.argv[2]
def blocks(g):
    out = {}
    for line in subprocess.run(["heap", "--addresses=all", g], capture_output=True, text=True, errors="replace").stdout.splitlines():
        m = re.match(r"(0x[0-9a-f]+): (.*?) \((\d+) bytes\)", line)
        if m: out[m[1]] = (m[2], int(m[3]))
    return out
A, B = blocks(a), blocks(b)
new = [k for k in B if k not in A]
print(len(A), len(B), "new", len(new), sum(B[k][1] for k in new))
stacks = {}
for i in range(0, len(new), 400):
    text = subprocess.run(["malloc_history", b, "-fullStacks", *new[i:i + 400]], capture_output=True, text=True, errors="replace").stdout
    if i == 0: print(text[:1500])
    at, frames = None, []
    for line in text.splitlines():
        m = re.search(r"\b(0x[0-9a-f]{6,})\b.*(?:size|bytes)", line) or re.match(r"ALLOC (0x[0-9a-f]+)-", line)
        if m and not re.match(r"\s*\d+\s", line):
            if at: stacks[at] = frames
            at, frames = m[1], []
        elif re.match(r"\s*\d+\s", line): frames.append(re.sub(r"\s*\[0x.*|\s*\+ \d+.*", "", line.strip())[:110])
    if at: stacks[at] = frames
n, size, kind = collections.Counter(), collections.Counter(), {}
for k in new:
    f = stacks.get(k) or stacks.get(k.lower()) or ["?"]
    key = tuple(f[-22:])
    n[key] += 1; size[key] += B[k][1]; kind[key] = B[k][0]
print("BY SIZE")
for key, s in size.most_common(14): print(f"--- {s} bytes in {n[key]}: {kind[key]}"); print("\n".join("   " + x for x in key))
print("BY COUNT")
for key, s in n.most_common(12): print(f"--- {s} blocks, {size[key]} bytes: {kind[key]}"); print("\n".join("   " + x for x in key))
