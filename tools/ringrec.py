# Read-only: records people's clips rings (the audio Discord decoded) to WAV files, and samples PC load.
# usage: ringrec.py <seconds> <outdir> <discord pids, comma> <userId> [<userId> ...]
# Per person: <outdir>/<userId>-source.wav (48 kHz 16-bit stereo, placed by the frames' own timestamps, so a
# frame that never came is zeros) and <userId>-source.txt (wall clock of the first sample, arrival gaps).
# Also <outdir>/load.csv: once a second, total CPU % and GPU % (nvidia-smi).
import ctypes, sys, time, struct, wave, subprocess, threading
from ctypes import wintypes as w

secs, out, pids, users = float(sys.argv[1]), sys.argv[2], sys.argv[3].split(","), sys.argv[4:]
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.OpenFileMappingW.restype = w.HANDLE; k.OpenFileMappingW.argtypes = [w.DWORD, w.BOOL, w.LPCWSTR]
k.MapViewOfFile.restype = ctypes.c_void_p; k.MapViewOfFile.argtypes = [w.HANDLE, w.DWORD, w.DWORD, w.DWORD, ctypes.c_size_t]
ctypes.WinDLL("winmm").timeBeginPeriod(1)
k.GetCurrentProcess.restype = w.HANDLE; k.SetPriorityClass.argtypes = [w.HANDLE, w.DWORD]; k.SetPriorityClass(k.GetCurrentProcess(), 0x80)  # High: a busy PC should stall the thing measured, not the measuring

class FT(ctypes.Structure): _fields_ = [("lo", w.DWORD), ("hi", w.DWORD)]
def cpu_times():
    i, kk, u = FT(), FT(), FT(); k.GetSystemTimes(ctypes.byref(i), ctypes.byref(kk), ctypes.byref(u))
    v = lambda f: (f.hi << 32) | f.lo
    return v(i), v(kk) + v(u)

stop = False
def load():
    with open(out + "/load.csv", "w") as f:
        f.write("unix_ms,cpu_pct,gpu_pct\n"); idle0, tot0 = cpu_times()
        while not stop:
            time.sleep(1)
            idle1, tot1 = cpu_times(); cpu = 100 * (1 - (idle1 - idle0) / max(1, tot1 - tot0)); idle0, tot0 = idle1, tot1
            try: gpu = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3, creationflags=0x08000000).stdout.strip().split("\n")[0]
            except Exception: gpu = ""
            f.write("%d,%.0f,%s\n" % (time.time() * 1000, cpu, gpu)); f.flush()
threading.Thread(target=load, daemon=True).start()

rings = {}
for u in users:
    for pid in pids:
        h = k.OpenFileMappingW(4, False, f"discord-clips-audio-{pid}-{u}:voice")
        if h:
            p = k.MapViewOfFile(h, 4, 0, 0, 0)
            _, wr, size = struct.unpack("<III", ctypes.string_at(p, 12))
            wav = wave.open(f"{out}/{u}-source.wav", "wb"); wav.setnchannels(2); wav.setsampwidth(2); wav.setframerate(48000)
            rings[u] = dict(p=p, size=size, cur=wr, wav=wav, ts0=None, written=0, start=None, gaps=[], last=None, lost=[], frames=0)
            break
    else: print("no ring for", u[-4:])

def read(r, off, n):
    off %= r["size"]; first = min(n, r["size"] - off)
    return ctypes.string_at(r["p"] + 12 + off, first) + (ctypes.string_at(r["p"] + 12, n - first) if first < n else b"")

t0 = time.perf_counter()
while time.perf_counter() - t0 < secs:
    now = time.perf_counter()
    for u, r in rings.items():
        _, wr, size = struct.unpack("<III", ctypes.string_at(r["p"], 12)); got = 0
        while r["cur"] != wr and got < 500:
            ln, ts, ch, rate, sz = struct.unpack("<IQIII", read(r, r["cur"], 24))
            if ln != sz + 20 or sz > 8192 or ch not in (1, 2): r["cur"] = wr; break
            pcm = read(r, r["cur"] + 24, sz)
            if ch == 1: pcm = b"".join(pcm[i:i + 2] * 2 for i in range(0, sz, 2))
            if r["ts0"] is None: r["ts0"] = ts; r["start"] = time.time() * 1000
            at = (ts - r["ts0"]) * 48  # frames on the source's own time line
            if at > r["written"] + 240:  # over 5 ms missing
                r["lost"].append((r["written"] / 48, (at - r["written"]) / 48)); r["wav"].writeframesraw(b"\0" * (4 * (at - r["written"]))); r["written"] = at
            r["wav"].writeframesraw(pcm); r["written"] += len(pcm) // 4; r["frames"] += 1
            r["cur"] = (r["cur"] + 4 + ln) % size; got += 1
        if got:
            if r["last"] is not None: r["gaps"].append(((now - t0) * 1000, (now - r["last"]) * 1000))
            r["last"] = now
    time.sleep(0.001)
stop = True
for u, r in rings.items():
    r["wav"].close(); g = sorted(x[1] for x in r["gaps"]) or [0]
    with open(f"{out}/{u}-source.txt", "w") as f:
        f.write("start %.1f\n" % (r["start"] or 0))
        f.write("frames %d seconds %.1f\n" % (r["frames"], r["written"] / 48000))
        f.write("arrival gap ms: median %.0f p99 %.0f max %.0f\n" % (g[len(g) // 2], g[int(len(g) * .99)], g[-1]))
        for at, gap in r["gaps"]:
            if gap > 60: f.write("late %d %d\n" % (at, gap))
        for at, ms in r["lost"]: f.write("lost %d %d\n" % (at, ms))
    print(u[-4:], "frames", r["frames"], "seconds %.1f" % (r["written"] / 48000), "arrival gap max %.0f" % g[-1], "late>60ms", sum(1 for x in r["gaps"] if x[1] > 60), "lost", len(r["lost"]))
time.sleep(1.2)
