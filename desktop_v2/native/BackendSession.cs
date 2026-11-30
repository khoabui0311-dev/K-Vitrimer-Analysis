using System.Diagnostics;
using System.Security.Cryptography;

namespace VitriFitDesktop;

// Own exactly one backend process. Readiness is an invocation-specific line
// on its own redirected stdout, never a generic HTTP health probe.
internal sealed class BackendSession : IDisposable
{
    private Process? process;
    private readonly TaskCompletionSource<bool> ready = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private readonly Queue<string> diagnostics = new();
    private const int MaxLines = 25;

    public Task Exited => process?.WaitForExitAsync() ?? Task.CompletedTask;

    public async Task StartAsync(string executable, string? dataDir, CancellationToken cancellation)
    {
        if (!File.Exists(executable)) throw new FileNotFoundException("Missing VitriFit backend. Reinstall the complete preview.", executable);
        string token = Convert.ToHexString(RandomNumberGenerator.GetBytes(16)).ToLowerInvariant();
        string marker = "VITRIFIT_DESKTOP_READY:" + token;
        var start = new ProcessStartInfo(executable)
        {
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            WorkingDirectory = Path.GetDirectoryName(executable)!
        };
        start.ArgumentList.Add("--no-browser");
        start.ArgumentList.Add("--desktop-host-token");
        start.ArgumentList.Add(token);
        if (dataDir is not null)
        {
            start.ArgumentList.Add("--data-dir");
            start.ArgumentList.Add(dataDir);
        }
        process = new Process { StartInfo = start, EnableRaisingEvents = true };
        process.OutputDataReceived += (_, e) =>
        {
            if (e.Data == marker) ready.TrySetResult(true);
            else Remember(e.Data);
        };
        process.ErrorDataReceived += (_, e) => Remember(e.Data);
        if (!process.Start()) throw new InvalidOperationException("Could not start the VitriFit backend.");
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
        var exit = process.WaitForExitAsync();
        var timeout = Task.Delay(TimeSpan.FromSeconds(100), cancellation);
        var done = await Task.WhenAny(ready.Task, exit, timeout);
        cancellation.ThrowIfCancellationRequested();
        if (done == exit || process.HasExited)
            throw new InvalidOperationException("VitriFit backend stopped during startup. " + LastDiagnostics());
        if (done != ready.Task)
            throw new TimeoutException("VitriFit backend did not become ready. " + LastDiagnostics());
    }

    private void Remember(string? line)
    {
        if (string.IsNullOrWhiteSpace(line)) return;
        lock (diagnostics)
        {
            diagnostics.Enqueue(line.Length > 300 ? line[..300] : line);
            if (diagnostics.Count > MaxLines) diagnostics.Dequeue();
        }
    }

    private string LastDiagnostics()
    {
        lock (diagnostics) return string.Join(Environment.NewLine, diagnostics.TakeLast(8));
    }

    public void Dispose()
    {
        if (process is null) return;
        try
        {
            // Closing the private pipe requests normal Uvicorn shutdown.
            if (!process.HasExited)
            {
                try { process.StandardInput.Close(); } catch (IOException) { }
                if (!process.WaitForExit(30_000))
                {
                    process.Kill(entireProcessTree: true);
                    process.WaitForExit(5_000);
                }
            }
        }
        catch (InvalidOperationException) { }
        finally { process.Dispose(); process = null; }
    }
}
