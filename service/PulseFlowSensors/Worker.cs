namespace PulseFlowSensors;

public sealed class Worker : BackgroundService
{
    readonly ILogger<Worker> _log;
    readonly bool _console;
    public Worker(ILogger<Worker> log, Options opt) { _log = log; _console = opt.Console; }

    protected override async Task ExecuteAsync(CancellationToken stop)
    {
        using var shm = new SharedMemoryWriter(preferGlobal: true);
        SensorReader? reader = null;
        try { reader = new SensorReader(); }
        catch (Exception ex) { _log.LogError(ex, "LibreHardwareMonitor init failed"); }
        _log.LogInformation("PulseFlowSensors {Ver}: mapping {Name}, elevated={E}, PawnIO={P}", typeof(Worker).Assembly.GetName().Version,
            shm.Name, reader?.Elevated, reader?.PawnIOInstalled);
        if (reader != null) foreach (var d in reader.Describe()) _log.LogInformation("  {D}", d);
        var timer = new PeriodicTimer(TimeSpan.FromSeconds(1));
        int n = 0;
        do
        {
            SensorSnapshot snap;
            try { snap = reader?.Read() ?? new SensorSnapshot(float.NaN, float.NaN, float.NaN, 0, Array.Empty<SensorEntry>()); }
            catch (Exception ex) { _log.LogWarning(ex, "read failed"); snap = new SensorSnapshot(float.NaN, float.NaN, float.NaN, 0, Array.Empty<SensorEntry>()); }
            shm.Write(snap);
            if (_console && (n++ % 5 == 0))
                _log.LogInformation("CPU package {P:F1} °C, core max {C:F1} °C, GPU hot spot {G:F1} °C, sensors {N}, flags {F}",
                    snap.CpuPackage, snap.CpuCoreMax, snap.GpuHotSpot, snap.Entries.Count, snap.Flags);
        } while (await timer.WaitForNextTickAsync(stop).ConfigureAwait(false));
        reader?.Dispose();
        _log.LogInformation("PulseFlowSensors остановлена");
    }
}

public sealed record Options(bool Console, int Seconds);
