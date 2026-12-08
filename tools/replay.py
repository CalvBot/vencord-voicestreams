# Offline test of the player: feeds it a made-up ring with stalls in it and prints what it reports.
# Plays at volume 0 (digital silence), so nothing is heard. usage: replay.py <player.exe>
import ctypes, os, struct, subprocess, sys, threading, time, math
from ctypes import wintypes as w
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.CreateFileMappingW.restype = w.HANDLE; k.CreateFileMappingW.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, w.DWORD, w.DWORD, w.LPCWSTR]
k.MapViewOfFile.restype = ctypes.c_void_p; k.MapViewOfFile.argtypes = [w.HANDLE, w.DWORD, w.DWORD, w.DWORD, ctypes.c_size_t]
ctypes.WinDLL("winmm").timeBeginPeriod(1)
SIZE = 1 << 20; user = "999000000000000001"; pid = os.getpid()
h = k.CreateFileMappingW(w.HANDLE(-1), None, 4, 0, SIZE + 12, f"discord-clips-audio-{pid}-{user}:voice")
p = k.MapViewOfFile(h, 0xF001F, 0, 0, 0)
ctypes.memmove(p, struct.pack("<III", 0, 0, SIZE), 12)
wr = 0; ts = 1000
pcm = b"".join(struct.pack("<hh", v, v) for v in (int(8000 * math.sin(2 * math.pi * 440 * i / 48000)) for i in range(480)))
def frame():
    global wr, ts
    f = struct.pack("<IQIII", len(pcm) + 20, ts, 2, 48000, len(pcm)) + pcm; ts += 10
    for i, b in enumerate(f): pass
    first = min(len(f), SIZE - wr)
    ctypes.memmove(p + 12 + wr, f[:first], first)
    if first < len(f): ctypes.memmove(p + 12, f[first:], len(f) - first)
    wr = (wr + len(f)) % SIZE
    ctypes.memmove(p + 4, struct.pack("<I", wr), 4)
env = dict(os.environ, VOICESTREAMS_OWNER=str(pid), VOICESTREAMS_VOLUME="0", VOICESTREAMS_DEVICE="")
proc = subprocess.Popen([sys.argv[1], str(pid), user], stdout=subprocess.PIPE, env=env, text=True)
t0 = time.perf_counter()
def reader():
    for line in proc.stdout:
        line = line.strip()
        if line.startswith("U") or line.startswith("P"): print("%6.1f s  player: %s" % (time.perf_counter() - t0, line), flush=True)
threading.Thread(target=reader, daemon=True).start()
plan = [(6, 0), (5, 100), (5, 300), (5, 800), (5, 1500), (5, 2500), (6, 0)]  # seconds of steady audio, then a stall of N ms followed by a burst
sent = 0; start = time.perf_counter()
def steady(seconds):
    global sent
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        due = int((time.perf_counter() - start) * 100)
        while sent < due: frame(); sent += 1
        time.sleep(0.002)
for seconds, stall in plan:
    steady(seconds)
    if stall:
        print("%6.1f s  feed: stall of %d ms, then the late frames in one burst" % (time.perf_counter() - t0, stall), flush=True)
        time.sleep(stall / 1000)
time.sleep(1); proc.kill()
