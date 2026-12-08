# Offline test of the volume pipe: feeds the player a 5 Hz tone (too low to hear), records its output, prints the level each second.
import ctypes, os, struct, subprocess, sys, threading, time, math, wave
from ctypes import wintypes as w
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.CreateFileMappingW.restype = w.HANDLE; k.CreateFileMappingW.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, w.DWORD, w.DWORD, w.LPCWSTR]
k.MapViewOfFile.restype = ctypes.c_void_p; k.MapViewOfFile.argtypes = [w.HANDLE, w.DWORD, w.DWORD, w.DWORD, ctypes.c_size_t]
ctypes.WinDLL("winmm").timeBeginPeriod(1)
SIZE = 1 << 20; user = "999000000000000002"; pid = os.getpid()
h = k.CreateFileMappingW(w.HANDLE(-1), None, 4, 0, SIZE + 12, f"discord-clips-audio-{pid}-{user}:voice")
p = k.MapViewOfFile(h, 0xF001F, 0, 0, 0); ctypes.memmove(p, struct.pack("<III", 0, 0, SIZE), 12)
wr = 0; n = 0
def frame():
    global wr, n
    pcm = b"".join(struct.pack("<hh", v, v) for v in (int(8000 * math.sin(2 * math.pi * 5 * (n * 480 + i) / 48000)) for i in range(480))); n += 1
    f = struct.pack("<IQIII", len(pcm) + 20, n * 10, 2, 48000, len(pcm)) + pcm
    global_first = min(len(f), SIZE - wr); ctypes.memmove(p + 12 + wr, f[:global_first], global_first)
    if global_first < len(f): ctypes.memmove(p + 12, f[global_first:], len(f) - global_first)
    wr = (wr + len(f)) % SIZE; ctypes.memmove(p + 4, struct.pack("<I", wr), 4)
env = dict(os.environ, VOICESTREAMS_OWNER=str(pid), VOICESTREAMS_VOLUME="0", VOICESTREAMS_DEVICE="", VOICESTREAMS_VOLUME_PIPE=sys.argv[2])
proc = subprocess.Popen([sys.argv[1], str(pid), user], stdout=subprocess.PIPE, env=env, text=True)
ppid = int(proc.stdout.readline().split()[1])
cap = subprocess.Popen(["./loopcap.exe", str(ppid), "13", "pipetest.wav"], stdout=subprocess.DEVNULL)
start = time.perf_counter(); sent = 0
while time.perf_counter() - start < 14:
    due = int((time.perf_counter() - start) * 100)
    while sent < due: frame(); sent += 1
    time.sleep(0.002)
cap.wait(); proc.kill()
import numpy as np
f = wave.open("pipetest.wav", "rb"); a = np.abs(np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.int32))
print("output peak each second:", [int(a[i:i + 96000].max()) for i in range(0, len(a) - 95999, 96000)])
