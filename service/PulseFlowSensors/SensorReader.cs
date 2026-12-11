using System.Security.Principal;
using LibreHardwareMonitor.Hardware;

namespace PulseFlowSensors;

/// <summary>Reads CPU sensors and temperatures of AMD/Intel GPUs through LibreHardwareMonitorLib. NVIDIA is never polled here:
/// the widget reads it through NVML, and polling NVIDIA via LHM costs about 2.5 % of a core.</summary>
public sealed class SensorReader : IDisposable
{
    readonly Computer _computer;
    public bool Elevated { get; }
    public bool PawnIOInstalled { get; }
    public bool GpuSensors { get; }

    public SensorReader()
    {
        using (var id = WindowsIdentity.GetCurrent())
            Elevated = new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator) || id.IsSystem;
        PawnIOInstalled = DetectPawnIO();
        GpuSensors = NeedGpuSensors();
        _computer = new Computer { IsCpuEnabled = true, IsGpuEnabled = GpuSensors };
        _computer.Open();
    }

    /// <summary>GPU sensors are opened only when they can give a temperature the widget cannot get itself:
    /// an AMD adapter or an Intel adapter with dedicated memory (Arc). NVIDIA is read by the widget through NVML, and
    /// integrated Intel graphics have no temperature sensor, so on such PCs LHM GPU support stays off (saves CPU and memory).</summary>
    static bool NeedGpuSensors()
    {
        try
        {
            using var root = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\DirectX");
            if (root == null) return false;
            foreach (var name in root.GetSubKeyNames())
            {
                using var k = root.OpenSubKey(name);
                if (k?.GetValue("VendorId") is not int and not long and not uint) continue;
                long vendor = Convert.ToInt64(k.GetValue("VendorId"));
                long vram = k.GetValue("DedicatedVideoMemory") is null ? 0 : Convert.ToInt64(k.GetValue("DedicatedVideoMemory"));
                if (vendor is 0x1002 or 0x1022) return true;
                if (vendor == 0x8086 && vram >= 512L * 1024 * 1024) return true;
            }
        }
        catch { }
        return false;
    }

    static bool DetectPawnIO()
    {
        try
        {
            using var k = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PawnIO");
            if (k != null) return true;
            using var s = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\PawnIO");
            return s != null;
        }
        catch { return false; }
    }

    public SensorSnapshot Read()
    {
        float pkg = float.NaN, coreMax = float.NaN, gpuHot = float.NaN;
        var list = new List<SensorEntry>();
        foreach (var hw in _computer.Hardware)
        {
            if (hw.HardwareType == HardwareType.GpuNvidia) continue;
            bool gpu = hw.HardwareType is HardwareType.GpuAmd or HardwareType.GpuIntel;
            hw.Update();
            foreach (var sub in hw.SubHardware) sub.Update();
            foreach (var s in hw.Sensors.Concat(hw.SubHardware.SelectMany(x => x.Sensors)))
            {
                if (s.Value is not float v || float.IsNaN(v)) continue;
                if (gpu && s.SensorType != SensorType.Temperature) continue;   // for GPUs only temperatures go to shared memory
                if (s.SensorType != SensorType.Temperature && s.SensorType != SensorType.Fan &&
                    s.SensorType != SensorType.Load && s.SensorType != SensorType.Power) continue;
                list.Add(new SensorEntry((byte)hw.HardwareType, (byte)s.SensorType, v, $"{hw.Name}/{s.Name}"));
                if (s.SensorType != SensorType.Temperature || v <= 0 || v > 150) continue;
                if (hw.HardwareType == HardwareType.Cpu)
                {
                    var n = s.Name;
                    if (n.Contains("Package") || n.StartsWith("Core (Tctl/Tdie)") || n == "Core (Tctl)" || n == "CPU Package")
                        pkg = float.IsNaN(pkg) ? v : Math.Max(pkg, v);
                    else if (n.StartsWith("CPU Core") || n.StartsWith("Core #") || n.StartsWith("CCD"))
                        coreMax = float.IsNaN(coreMax) ? v : Math.Max(coreMax, v);
                }
                else if (hw.HardwareType is HardwareType.GpuAmd && s.Name.Contains("Hot Spot"))
                    gpuHot = v;
            }
        }
        if (float.IsNaN(pkg)) pkg = coreMax;
        uint flags = (Elevated ? SharedLayout.FlagElevated : 0) | (PawnIOInstalled ? SharedLayout.FlagPawnIO : 0) |
                     (float.IsNaN(pkg) ? 0 : SharedLayout.FlagCpuTemp);
        return new SensorSnapshot(pkg, coreMax, gpuHot, flags, list);
    }

    public IEnumerable<string> Describe()
    {
        yield return $"GPU sensors (AMD / Intel Arc): {(GpuSensors ? "on" : "off")}";
        foreach (var hw in _computer.Hardware)
            yield return $"{hw.HardwareType}: {hw.Name} ({hw.Sensors.Length} sensors)";
    }

    public void Dispose() => _computer.Close();
}
