# Lines up a person's source WAV (ring) and output WAV (what their app sent to the sound card) and lists
# where the output is missing audio the source has.  usage: analyse.py <dir> <userId>
import sys, wave, numpy as np
d, u = sys.argv[1], sys.argv[2]
def load(p):
    with wave.open(p, "rb") as f: a = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").reshape(-1, 2).astype(np.float32).mean(axis=1)
    return a
def start(p):
    for l in open(p):
        if l.startswith("start"): return float(l.split()[1])
src, out = load(f"{d}/{u}-source.wav"), load(f"{d}/{u}-output.wav")
HOP = 48  # 1 ms
def env(a): n = len(a) // HOP; return np.sqrt((a[:n * HOP].reshape(n, HOP) ** 2).mean(axis=1))
es, eo = env(src), env(out)
wall = start(f"{d}/{u}-output.wav.txt") - start(f"{d}/{u}-source.txt")  # output file starts this many ms after source file
# delay of the output behind the source, per 10 s block, searched from -100 to +700 ms
def delay(a, b):  # b = a delayed by ? ms
    best, bl = -1, 0
    a0 = a - a.mean()
    for lag in range(-100, 700, 2):
        lo, hi = max(0, -lag), min(len(a), len(b) - lag)
        if hi - lo < 2000: continue
        x, y = a0[lo:hi], b[lo + lag:hi + lag]; y = y - y.mean()
        c = float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-9))
        if c > best: best, bl = c, lag
    return bl, best
# put both on the source's time line
shift = int(round(wall))
if shift >= 0: eo = np.concatenate([np.zeros(shift, np.float32), eo])
else: eo = eo[-shift:]
n = min(len(es), len(eo)); es, eo = es[:n], eo[:n]
print("person", u[-4:], "seconds", n / 1000, "source loud ms (rms>300):", int((es > 300).sum()))
delays = []
for b in range(0, n - 10000, 10000):
    if (es[b:b + 10000] > 300).sum() < 300: delays.append(None); continue
    lag, c = delay(es[b:b + 10000], eo[b:b + 10800] if b + 10800 <= n else eo[b:n])
    delays.append((lag, round(c, 2)))
print("delay of output behind source per 10 s (ms, match 0-1):", delays)
good = [x[0] for x in delays if x and x[1] > 0.6]
if not good: print("could not line up (too quiet)"); sys.exit()
# gain and gaps, block by block with that block's delay
gaps = []; ratios = []
for i, b in enumerate(range(0, n - 10000, 10000)):
    lag = delays[i][0] if delays[i] and delays[i][1] > 0.6 else int(np.median(good))
    s = es[b:b + 10000]; o = eo[b + lag:b + lag + 10000]
    m = min(len(s), len(o)); s, o = s[:m], o[:m]
    loud = s > 300
    if loud.sum() > 100: ratios.append(float(np.median(o[loud] / s[loud])))
    g = float(np.median(ratios)) if ratios else 1.0
    # smooth 10 ms so zero crossings don't count
    k = np.ones(10) / 10; ss, oo = np.convolve(s, k, "same"), np.convolve(o, k, "same")
    miss = (ss > 400) & (oo < ss * g * 0.15)
    run = 0
    for j in range(m + 1):
        if j < m and miss[j]: run += 1
        else:
            if run >= 8: gaps.append((round((b + j - run) / 1000, 2), run))
            run = 0
print("output level / source level (median): %.2f" % (float(np.median(ratios)) if ratios else 0))
print("gaps (output silent while source has audio), >= 8 ms:", len(gaps), "= %.1f per minute" % (len(gaps) / (n / 60000)))
print("  at s, ms long:", gaps[:60])
print("  total missing ms:", sum(x[1] for x in gaps))
