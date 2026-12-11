using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;

namespace PulseFlowSensors;

/// <summary>Creates the named file mapping with a DACL: SYSTEM and Administrators full, Authenticated Users read only.</summary>
public sealed unsafe class SharedMemoryWriter : IDisposable
{
    const uint PAGE_READWRITE = 0x04;
    const uint FILE_MAP_WRITE = 0x02;
    const string Sddl = "D:(A;;GA;;;SY)(A;;GA;;;BA)(A;;GR;;;AU)";

    [StructLayout(LayoutKind.Sequential)]
    struct SECURITY_ATTRIBUTES { public int nLength; public IntPtr lpSecurityDescriptor; public int bInheritHandle; }

    [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool ConvertStringSecurityDescriptorToSecurityDescriptorW(string s, uint rev, out IntPtr sd, IntPtr size);
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern IntPtr CreateFileMappingW(IntPtr hFile, ref SECURITY_ATTRIBUTES sa, uint protect, uint hi, uint lo, string name);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern IntPtr MapViewOfFile(IntPtr h, uint access, uint hi, uint lo, UIntPtr size);
    [DllImport("kernel32.dll")] static extern bool UnmapViewOfFile(IntPtr p);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll")] static extern IntPtr LocalFree(IntPtr p);

    readonly IntPtr _handle;
    readonly byte* _view;
    ulong _seq;
    public string Name { get; }

    public SharedMemoryWriter(bool preferGlobal = true)
    {
        if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(Sddl, 1, out var sd, IntPtr.Zero))
            throw new Win32Exception(Marshal.GetLastWin32Error());
        try
        {
            var sa = new SECURITY_ATTRIBUTES { nLength = Marshal.SizeOf<SECURITY_ATTRIBUTES>(), lpSecurityDescriptor = sd };
            IntPtr h = IntPtr.Zero;
            string name = SharedLayout.GlobalName;
            if (preferGlobal)
                h = CreateFileMappingW(new IntPtr(-1), ref sa, PAGE_READWRITE, 0, SharedLayout.TotalSize, name);
            if (h == IntPtr.Zero)
            {
                // Global\ needs SeCreateGlobalPrivilege (services have it); console runs as a user fall back to Local\.
                name = SharedLayout.LocalName;
                h = CreateFileMappingW(new IntPtr(-1), ref sa, PAGE_READWRITE, 0, SharedLayout.TotalSize, name);
            }
            if (h == IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error());
            _handle = h;
            Name = name;
            _view = (byte*)MapViewOfFile(h, FILE_MAP_WRITE, 0, 0, (UIntPtr)SharedLayout.TotalSize);
            if (_view == null) throw new Win32Exception(Marshal.GetLastWin32Error());
            new Span<byte>(_view, SharedLayout.TotalSize).Clear();
            *(uint*)(_view + 0) = SharedLayout.Magic;
            *(uint*)(_view + 4) = SharedLayout.Version;
            *(uint*)(_view + 44) = (uint)Environment.ProcessId;
        }
        finally { LocalFree(sd); }
    }

    public void Write(SensorSnapshot s)
    {
        Write(_view, ref _seq, s, DateTime.UtcNow.ToFileTimeUtc());
    }

    /// <summary>Serializes a snapshot into a buffer (also used by --dump-layout tests).</summary>
    public static void Write(byte* p, ref ulong seq, SensorSnapshot s, long fileTime)
    {
        seq++; // odd: writing
        System.Threading.Volatile.Write(ref *(ulong*)(p + 8), seq);
        System.Threading.Thread.MemoryBarrier();
        *(long*)(p + 16) = fileTime;
        int n = Math.Min(s.Entries.Count, SharedLayout.MaxEntries);
        *(uint*)(p + 24) = (uint)n;
        *(uint*)(p + 28) = s.Flags;
        *(float*)(p + 32) = s.CpuPackage;
        *(float*)(p + 36) = s.CpuCoreMax;
        *(float*)(p + 40) = s.GpuHotSpot;
        for (int i = 0; i < n; i++)
        {
            byte* e = p + SharedLayout.HeaderSize + i * SharedLayout.EntrySize;
            var en = s.Entries[i];
            e[0] = en.HardwareType; e[1] = en.SensorType; e[2] = 0; e[3] = 0;
            *(float*)(e + 4) = en.Value;
            var span = new Span<byte>(e + 8, 56);
            span.Clear();
            var bytes = Encoding.UTF8.GetBytes(en.Name);
            bytes.AsSpan(0, Math.Min(bytes.Length, 55)).CopyTo(span);
        }
        System.Threading.Thread.MemoryBarrier();
        seq++; // even: done
        System.Threading.Volatile.Write(ref *(ulong*)(p + 8), seq);
    }

    public void Dispose()
    {
        if (_view != null) UnmapViewOfFile((IntPtr)_view);
        if (_handle != IntPtr.Zero) CloseHandle(_handle);
    }
}
