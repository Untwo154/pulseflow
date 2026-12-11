using System.Security.Principal;
using LibreHardwareMonitor.Hardware;

namespace PulseFlowSensors;

/// <summary>Reads CPU (and GPU) sensors through LibreHardwareMonitorLib. Only CPU and GPU groups are opened.</summary>
public sealed class SensorReader : IDisposable
{
    readonly Computer _computer;
    public bool Elevated { get; }
    public bool PawnIOInstalled { get; }

    public SensorReader()
    {
        using (var id = WindowsIdentity.GetCurrent())
            Elevated = new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator) || id.IsSystem;
        PawnIOInstalled = DetectPawnIO();
        _computer = new Computer { IsCpuEnabled = true, IsGpuEnabled = false };
        _computer.Open();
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
            hw.Update();
            foreach (var sub in hw.SubHardware) sub.Update();
            foreach (var s in hw.Sensors.Concat(hw.SubHardware.SelectMany(x => x.Sensors)))
            {
                if (s.Value is not float v || float.IsNaN(v)) continue;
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
                else if (hw.HardwareType is HardwareType.GpuNvidia or HardwareType.GpuAmd && s.Name.Contains("Hot Spot"))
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
        foreach (var hw in _computer.Hardware)
            yield return $"{hw.HardwareType}: {hw.Name} ({hw.Sensors.Length} sensors)";
    }

    public void Dispose() => _computer.Close();
}
