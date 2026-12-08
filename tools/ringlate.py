# Read-only check: do frames reach the rings late, or was the earlier recorder held up by its own disk writes?
# The ring reader here keeps everything in memory. A second thread times a small disk write every 100 ms.
# usage: ringlate.py <seconds> <probe file> <discord pids> <userId>...
import ctypes, sys, time, struct, threading, os
from ctypes import wintypes as w
secs, probe, pids, users = float(sys.argv[1]), sys.argv[2], sys.argv[3].split(","), sys.argv[4:]
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.OpenFileMappingW.restype = w.HANDLE; k.OpenFileMappingW.argtypes = [w.DWORD, w.BOOL, w.LPCWSTR]
k.MapViewOfFile.restype = ctypes.c_void_p; k.MapViewOfFile.argtypes = [w.HANDLE, w.DWORD, w.DWORD, w.DWORD, ctypes.c_size_t]
k.GetCurrentProcess.restype = w.HANDLE; k.SetPriorityClass.argtypes = [w.HANDLE, w.DWORD]; k.SetPriorityClass(k.GetCurrentProcess(), 0x80)
ctypes.WinDLL("winmm").timeBeginPeriod(1)
t0 = time.perf_counter(); disk = []; stop = False
def prober():
    while not stop:
        a = time.perf_counter()
        with open(probe, "ab") as f: f.write(b"x" * 4096); f.flush(); os.fsync(f.fileno())
        disk.append((a - t0, (time.perf_counter() - a) * 1000)); time.sleep(0.1)
threading.Thread(target=prober, daemon=True).start()
rings = []
for u in users:
    for pid in pids:
        h = k.OpenFileMappingW(4, False, f"discord-clips-audio-{pid}-{u}:voice")
        if h:
            p = k.MapViewOfFile(h, 4, 0, 0, 0); rings.append(dict(u=u, p=p, last_wr=struct.unpack("<I", ctypes.string_at(p + 4, 4))[0], last=None, late=[], moves=0)); break
loop_late = []; prev = time.perf_counter()
while time.perf_counter() - t0 < secs:
    now = time.perf_counter()
    if now - prev > 0.05: loop_late.append((now - t0, (now - prev) * 1000))  # this loop itself was held up
    prev = now
    for r in rings:
        wr = struct.unpack("<I", ctypes.string_at(r["p"] + 4, 4))[0]
        if wr != r["last_wr"]:
            if r["last"] is not None and now - r["last"] > 0.06: r["late"].append((round(now - t0, 2), round((now - r["last"]) * 1000)))
            r["last"] = now; r["last_wr"] = wr; r["moves"] += 1
    time.sleep(0.001)
stop = True
d = sorted(x[1] for x in disk)
print("disk write+flush ms: n %d median %.1f p99 %.1f max %.0f; over 100 ms: %s" % (len(d), d[len(d)//2], d[int(len(d)*.99)], d[-1], [(round(a), round(b)) for a, b in disk if b > 100][:30]))
print("reader loop held up over 50 ms:", [(round(a, 1), round(b)) for a, b in loop_late][:30])
for r in rings: print(r["u"][-4:], "ring moved", r["moves"], "times; late over 60 ms:", r["late"][:30])
