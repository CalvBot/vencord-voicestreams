// Records what one process sends to the sound card (WASAPI process loopback), read-only.
// usage: loopcap <pid> <seconds> <out.wav>
// The WAV is 48 kHz 16-bit stereo on a real-time line: where the process sent nothing, the file
// has zeros. Next to it, <out.wav>.txt gets the wall-clock time (Unix ms) of the first sample and
// one line per hole: "<ms into the file> <ms long>".
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;

[ComImport, Guid("41D949AB-9862-444A-80F6-C261334DA5EB"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IActivateAudioInterfaceCompletionHandler { void ActivateCompleted(IActivateAudioInterfaceAsyncOperation op); }

[ComImport, Guid("72A22D78-CDE4-431D-B8CC-843A71199B6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IActivateAudioInterfaceAsyncOperation { void GetActivateResult(out int hr, [MarshalAs(UnmanagedType.IUnknown)] out object iface); }

[ComImport, Guid("94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAgileObject { }

[ComImport, Guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioClient {
    void Initialize(int shareMode, uint flags, long bufferDuration, long periodicity, IntPtr format, IntPtr sessionGuid);
    void GetBufferSize(out uint frames);
    void GetStreamLatency(out long latency);
    void GetCurrentPadding(out uint frames);
    void IsFormatSupported(int shareMode, IntPtr format, out IntPtr closest);
    void GetMixFormat(out IntPtr format);
    void GetDevicePeriod(out long def, out long min);
    void Start();
    void Stop();
    void Reset();
    void SetEventHandle(IntPtr handle);
    void GetService(ref Guid riid, [MarshalAs(UnmanagedType.IUnknown)] out object service);
}

[ComImport, Guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioCaptureClient {
    [PreserveSig] int GetBuffer(out IntPtr data, out uint frames, out uint flags, out ulong devicePosition, out ulong qpcPosition);
    void ReleaseBuffer(uint frames);
    [PreserveSig] int GetNextPacketSize(out uint frames);
}

[StructLayout(LayoutKind.Sequential)]
struct ActivationParams { public int ActivationType; public uint TargetProcessId; public int ProcessLoopbackMode; }

[StructLayout(LayoutKind.Sequential)]
struct PropVariant { public ushort vt, r1, r2, r3; public uint cbSize; public IntPtr pBlobData; }

[StructLayout(LayoutKind.Sequential, Pack = 1)]
struct WaveFormat { public ushort tag, channels; public uint rate, bytesPerSec; public ushort blockAlign, bits, cbSize; }

class Handler : IActivateAudioInterfaceCompletionHandler, IAgileObject {
    public readonly ManualResetEvent Done = new ManualResetEvent(false);
    public void ActivateCompleted(IActivateAudioInterfaceAsyncOperation op) { Done.Set(); }
}

static class LoopCap {
    [DllImport("Mmdevapi.dll", ExactSpelling = true, PreserveSig = false)]
    static extern void ActivateAudioInterfaceAsync([MarshalAs(UnmanagedType.LPWStr)] string path, ref Guid riid, IntPtr activationParams,
        IActivateAudioInterfaceCompletionHandler handler, out IActivateAudioInterfaceAsyncOperation op);

    const int RATE = 48000, BLOCK = 4;

    [MTAThread]
    static int Main(string[] a) {
        Process.GetCurrentProcess().PriorityClass = ProcessPriorityClass.High; // so a busy PC stalls the thing measured, not the measuring
        uint pid = uint.Parse(a[0]);
        double seconds = double.Parse(a[1], System.Globalization.CultureInfo.InvariantCulture);
        string path = a[2];

        ActivationParams ap = new ActivationParams { ActivationType = 1, TargetProcessId = pid, ProcessLoopbackMode = 0 };
        IntPtr apPtr = Marshal.AllocHGlobal(Marshal.SizeOf(ap));
        Marshal.StructureToPtr(ap, apPtr, false);
        PropVariant pv = new PropVariant { vt = 65, cbSize = (uint)Marshal.SizeOf(ap), pBlobData = apPtr };
        IntPtr pvPtr = Marshal.AllocHGlobal(Marshal.SizeOf(pv));
        Marshal.StructureToPtr(pv, pvPtr, false);

        Handler handler = new Handler();
        Guid iidClient = typeof(IAudioClient).GUID;
        IActivateAudioInterfaceAsyncOperation op;
        ActivateAudioInterfaceAsync("VAD" + (char)92 + "Process_Loopback", ref iidClient, pvPtr, handler, out op);
        if (!handler.Done.WaitOne(5000)) { Console.Error.WriteLine("activation timed out"); return 2; }
        int hr; object unk;
        op.GetActivateResult(out hr, out unk);
        if (hr != 0) { Console.Error.WriteLine("activation failed 0x" + hr.ToString("X8")); return 2; }
        IAudioClient client = (IAudioClient)unk;

        WaveFormat wf = new WaveFormat { tag = 1, channels = 2, rate = RATE, bytesPerSec = RATE * BLOCK, blockAlign = BLOCK, bits = 16, cbSize = 0 };
        IntPtr wfPtr = Marshal.AllocHGlobal(Marshal.SizeOf(wf));
        Marshal.StructureToPtr(wf, wfPtr, false);
        // loopback | event callback | convert to our format
        client.Initialize(0, 0x00020000 | 0x00040000 | 0x80000000, 20000000, 0, wfPtr, IntPtr.Zero);
        AutoResetEvent ready = new AutoResetEvent(false);
        client.SetEventHandle(ready.SafeWaitHandle.DangerousGetHandle());
        Guid iidCapture = typeof(IAudioCaptureClient).GUID;
        object capObj;
        client.GetService(ref iidCapture, out capObj);
        IAudioCaptureClient capture = (IAudioCaptureClient)capObj;

        using (FileStream f = new FileStream(path, FileMode.Create))
        using (StreamWriter notes = new StreamWriter(path + ".txt")) {
            f.Write(new byte[44], 0, 44);
            client.Start();
            long written = 0;       // frames in the file
            long firstQpc = -1;     // 100 ns units, time of the file's first frame
            int holes = 0;
            byte[] buf = new byte[65536];
            byte[] zeros = new byte[65536];
            Stopwatch run = Stopwatch.StartNew();
            while (run.Elapsed.TotalSeconds < seconds) {
                ready.WaitOne(100);
                uint next;
                while (capture.GetNextPacketSize(out next) == 0 && next > 0) {
                    IntPtr data; uint frames, flags; ulong devPos, qpc;
                    if (capture.GetBuffer(out data, out frames, out flags, out devPos, out qpc) != 0) break;
                    if (firstQpc < 0) {
                        firstQpc = (long)qpc;
                        // wall clock of that moment: now, minus how long ago the packet's time was
                        double agoMs = (Stopwatch.GetTimestamp() * 10000000.0 / Stopwatch.Frequency - qpc) / 10000.0;
                        double unixMs = (DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalMilliseconds - agoMs;
                        notes.WriteLine("start " + unixMs.ToString("F1", System.Globalization.CultureInfo.InvariantCulture));
                    }
                    // Where this packet belongs on the real-time line. If that is ahead of the file,
                    // the process sent nothing in between: fill with zeros and note the hole.
                    long at = (long)(((long)qpc - firstQpc) * (RATE / 10000000.0));
                    long missing = at - written;
                    if (missing > RATE / 200) { // more than 5 ms
                        notes.WriteLine("hole " + (written * 1000 / RATE) + " " + (missing * 1000 / RATE));
                        holes++;
                        while (missing > 0) { int n = (int)Math.Min(missing * BLOCK, zeros.Length); f.Write(zeros, 0, n); missing -= n / BLOCK; written += n / BLOCK; }
                    }
                    int bytes = (int)frames * BLOCK;
                    if (bytes > buf.Length) buf = new byte[bytes];
                    if ((flags & 2) != 0) Array.Clear(buf, 0, bytes); // marked silent
                    else Marshal.Copy(data, buf, 0, bytes);
                    f.Write(buf, 0, bytes);
                    written += frames;
                    capture.ReleaseBuffer(frames);
                }
            }
            client.Stop();
            notes.WriteLine("frames " + written + " holes " + holes);
            long dataBytes = written * BLOCK;
            f.Seek(0, SeekOrigin.Begin);
            BinaryWriter w = new BinaryWriter(f);
            w.Write(new char[] { 'R', 'I', 'F', 'F' }); w.Write((uint)(36 + dataBytes)); w.Write(new char[] { 'W', 'A', 'V', 'E', 'f', 'm', 't', ' ' });
            w.Write(16u); w.Write((ushort)1); w.Write((ushort)2); w.Write((uint)RATE); w.Write((uint)(RATE * BLOCK)); w.Write((ushort)BLOCK); w.Write((ushort)16);
            w.Write(new char[] { 'd', 'a', 't', 'a' }); w.Write((uint)dataBytes);
            w.Flush();
            Console.WriteLine("pid " + pid + " frames " + written + " seconds " + (written / (double)RATE).ToString("F1") + " holes " + holes);
        }
        return 0;
    }
}
