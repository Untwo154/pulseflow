using System.Text;

namespace PulseFlowSensors;

/// <summary>
/// Журнал службы: %ProgramData%\PulseFlow\logs\sensors.log, ротация ~1 МБ, хранится 3 файла.
/// Служба работает от SYSTEM, поэтому её %LOCALAPPDATA% пользователю недоступен; ProgramData читается всеми.
/// </summary>
public sealed class RotatingFileLoggerProvider : ILoggerProvider
{
    readonly object _gate = new();
    readonly string _dir;
    const long MaxBytes = 1024 * 1024;
    public string Path { get; }

    public RotatingFileLoggerProvider()
    {
        _dir = System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "PulseFlow", "logs");
        Path = System.IO.Path.Combine(_dir, "sensors.log");
    }

    public ILogger CreateLogger(string categoryName) => new FileLogger(this, categoryName);

    internal void Write(string line)
    {
        lock (_gate)
        {
            try
            {
                Directory.CreateDirectory(_dir);
                var fi = new FileInfo(Path);
                if (fi.Exists && fi.Length > MaxBytes)
                {
                    var second = System.IO.Path.Combine(_dir, "sensors.log.2");
                    var first = System.IO.Path.Combine(_dir, "sensors.log.1");
                    if (File.Exists(second)) File.Delete(second);
                    if (File.Exists(first)) File.Move(first, second);
                    File.Move(Path, first);
                }
                File.AppendAllText(Path, line + Environment.NewLine, Encoding.UTF8);
            }
            catch { /* журнал не должен ронять службу */ }
        }
    }

    public void Dispose() { }

    sealed class FileLogger : ILogger
    {
        readonly RotatingFileLoggerProvider _p;
        readonly string _cat;
        public FileLogger(RotatingFileLoggerProvider p, string cat) { _p = p; _cat = cat; }
        public IDisposable? BeginScope<TState>(TState state) where TState : notnull => null;
        public bool IsEnabled(LogLevel level) => level >= LogLevel.Information;
        public void Log<TState>(LogLevel level, EventId id, TState state, Exception? ex, Func<TState, Exception?, string> fmt)
        {
            if (!IsEnabled(level)) return;
            var msg = fmt(state, ex);
            _p.Write($"{DateTime.Now:yyyy-MM-dd HH:mm:ss} {level,-11} [{_cat}] {msg}{(ex != null ? Environment.NewLine + ex : "")}");
        }
    }
}
