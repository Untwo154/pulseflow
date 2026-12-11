using PulseFlowSensors;

// PulseFlowSensors: Windows service (LocalSystem) that publishes CPU/GPU sensors into Global\PulseFlowSensors.
//   PulseFlowSensors.exe            run as a service (installed by the PulseFlow setup)
//   PulseFlowSensors.exe --console  run in a console for debugging (as a user it falls back to Local\PulseFlowSensors)
//   PulseFlowSensors.exe --console --seconds 10   stop after N seconds
//   PulseFlowSensors.exe --probe    one-shot: init LHM, print hardware and one reading, exit
bool console = args.Contains("--console");
int seconds = 0;
int si = Array.IndexOf(args, "--seconds");
if (si >= 0 && si + 1 < args.Length) int.TryParse(args[si + 1], out seconds);

if (args.Contains("--probe"))
{
    try
    {
        using var r = new SensorReader();
        Console.WriteLine($"elevated={r.Elevated} pawnio={r.PawnIOInstalled}");
        foreach (var d in r.Describe()) Console.WriteLine(d);
        var s = r.Read();
        Console.WriteLine($"cpu_package={s.CpuPackage} cpu_core_max={s.CpuCoreMax} gpu_hotspot={s.GpuHotSpot} flags={s.Flags} entries={s.Entries.Count}");
        foreach (var e in s.Entries.Take(60)) Console.WriteLine($"  [{e.HardwareType}/{e.SensorType}] {e.Name} = {e.Value}");
        using var w = new SharedMemoryWriter(true);
        w.Write(s);
        Console.WriteLine($"mapping={w.Name}");
        return 0;
    }
    catch (Exception ex) { Console.WriteLine("probe failed: " + ex); return 2; }
}

AppDomain.CurrentDomain.UnhandledException += (_, e) =>
    Console.Error.WriteLine("необработанное исключение: " + e.ExceptionObject);
TaskScheduler.UnobservedTaskException += (_, e) => { e.SetObserved(); };

var builder = Host.CreateApplicationBuilder(args);
builder.Logging.AddProvider(new RotatingFileLoggerProvider());
builder.Services.AddWindowsService(o => o.ServiceName = "PulseFlowSensors");
builder.Services.AddSingleton(new Options(console, seconds));
builder.Services.AddHostedService<Worker>();
if (!console) builder.Logging.AddEventLog(s => s.SourceName = "PulseFlowSensors");
var host = builder.Build();
if (seconds > 0)
{
    var life = host.Services.GetRequiredService<IHostApplicationLifetime>();
    _ = Task.Delay(TimeSpan.FromSeconds(seconds)).ContinueWith(_ => life.StopApplication());
}
host.Run();
return 0;
