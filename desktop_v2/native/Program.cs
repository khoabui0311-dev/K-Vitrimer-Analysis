using System.Drawing;
using System.Text.Json;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace VitriFitDesktop;

internal static class Program
{
    [STAThread]
    static int Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        try
        {
            string? dataDir = null, smokeReport = null;
            for (int i = 0; i < args.Length; i++)
            {
                if (args[i] == "--data-dir" && i + 1 < args.Length && dataDir is null)
                    dataDir = Path.GetFullPath(args[++i]);
                else if (args[i] == "--desktop-smoke-report" && i + 1 < args.Length && smokeReport is null)
                    smokeReport = Path.GetFullPath(args[++i]);
                else throw new ArgumentException("Usage: VitriFit2Desktop.exe [--data-dir PATH]");
            }
            if (smokeReport is not null &&
                (dataDir is null || Directory.Exists(dataDir) && Directory.EnumerateFileSystemEntries(dataDir).Any()))
                throw new ArgumentException("Desktop smoke requires an explicit new/empty disposable data directory.");
            using var form = new DesktopForm(dataDir, smokeReport);
            Application.Run(form);
            return form.ExitCode;
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "VitriFit 2 — startup failed", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}

internal sealed class DesktopForm : Form
{
    private const string LocalUrl = "http://127.0.0.1:8000/";
    private readonly string? dataDir, smokeReport;
    private readonly BackendSession backend = new();
    private readonly CancellationTokenSource lifetime = new();
    private readonly WebView2 web = new() { Dock = DockStyle.Fill };
    private readonly Label status = new()
    {
        Text = "Starting VitriFit 2.0…", Dock = DockStyle.Fill,
        TextAlign = ContentAlignment.MiddleCenter, Font = new Font("Segoe UI", 13)
    };
    private bool resourcesDisposed;
    public int ExitCode { get; private set; }

    internal DesktopForm(string? dataDir, string? smokeReport)
    {
        this.dataDir = dataDir;
        this.smokeReport = smokeReport;
        Text = "VitriFit 2.0 Preview";
        try { Icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
        StartPosition = FormStartPosition.CenterScreen;
        var area = Screen.PrimaryScreen?.WorkingArea ?? new Rectangle(0, 0, 1440, 960);
        Size = new Size(Math.Min(1440, area.Width - 32), Math.Min(960, area.Height - 32));
        MinimumSize = new Size(750, 520);
        AutoScaleMode = AutoScaleMode.Dpi;
        Controls.Add(web);
        Controls.Add(status);
        status.BringToFront();
        Shown += async (_, _) => await StartAsync();
        FormClosing += (_, _) => lifetime.Cancel();
    }

    private static bool IsLocal(string uri) =>
        Uri.TryCreate(uri, UriKind.Absolute, out var u) &&
        u.Scheme == "http" && u.Host == "127.0.0.1" && u.Port == 8000 &&
        string.IsNullOrEmpty(u.UserInfo);

    private static bool IsAllowedResource(string uri) =>
        IsLocal(uri) || uri.StartsWith("data:", StringComparison.OrdinalIgnoreCase) ||
        uri.StartsWith("blob:" + LocalUrl, StringComparison.OrdinalIgnoreCase);

    private async Task StartAsync()
    {
        try
        {
            // No downloads, installers, admin prompts or silent browser fallback.
            var runtime = CoreWebView2Environment.GetAvailableBrowserVersionString();
            if (string.IsNullOrWhiteSpace(runtime))
                throw new InvalidOperationException("Microsoft WebView2 Runtime is unavailable.");
            string profile = smokeReport is null
                ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "VitriFit2-Preview", "webview")
                : Path.Combine(Path.GetDirectoryName(smokeReport)!, "webview-test-profile");
            var env = await CoreWebView2Environment.CreateAsync(userDataFolder: profile);
            lifetime.Token.ThrowIfCancellationRequested();
            await web.EnsureCoreWebView2Async(env);
            lifetime.Token.ThrowIfCancellationRequested();
            var core = web.CoreWebView2;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.AreBrowserAcceleratorKeysEnabled = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.AreHostObjectsAllowed = false;
            core.NavigationStarting += (_, e) => e.Cancel = !IsLocal(e.Uri);
            core.FrameNavigationStarting += (_, e) => e.Cancel = !IsLocal(e.Uri);
            core.NewWindowRequested += (_, e) => e.Handled = true;
            core.PermissionRequested += (_, e) => e.State = CoreWebView2PermissionState.Deny;
            if (smokeReport is null) core.DownloadStarting += OnUserDownload;
            core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All,
                CoreWebView2WebResourceRequestSourceKinds.All);
            core.WebResourceRequested += (_, e) =>
            {
                if (!IsAllowedResource(e.Request.Uri))
                    e.Response = env.CreateWebResourceResponse(null, 403, "Blocked by VitriFit desktop", "");
            };

            string exe = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "VitriFit2.exe"));
            await backend.StartAsync(exe, dataDir, lifetime.Token);
            lifetime.Token.ThrowIfCancellationRequested();
            var nav = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
            core.NavigationCompleted += (_, e) => nav.TrySetResult(e.IsSuccess);
            core.Navigate(LocalUrl);
            if (!await nav.Task.WaitAsync(TimeSpan.FromSeconds(45), lifetime.Token))
                throw new InvalidOperationException("Could not load the VitriFit interface.");
            status.Visible = false;
            web.BringToFront();
            if (smokeReport is not null)
            {
                await RunSmokeAsync(core, runtime);
                Close();
            }
            else
            {
                await backend.Exited;
                if (!lifetime.IsCancellationRequested)
                    throw new InvalidOperationException("The VitriFit local service stopped unexpectedly.");
            }
        }
        catch (OperationCanceledException) when (lifetime.IsCancellationRequested) { }
        catch (Exception ex)
        {
            ExitCode = 1;
            if (smokeReport is not null)
                File.WriteAllText(smokeReport, JsonSerializer.Serialize(new { ok = false, error = ex.Message }));
            else if (!lifetime.IsCancellationRequested)
                MessageBox.Show(this, ex.Message + "\n\nIf WebView2 is unavailable or restricted, use VitriFit 2 Preview (browser compatibility mode) from Start Menu. Your existing library is unchanged.",
                    "VitriFit 2 — cannot start", MessageBoxButtons.OK, MessageBoxIcon.Error);
            if (!IsDisposed) Close();
        }
    }

    private void OnUserDownload(object? sender, CoreWebView2DownloadStartingEventArgs e)
    {
        // Modal native dialogs must run outside the WebView2 callback.
        var deferral = e.GetDeferral();
        e.Handled = true;
        BeginInvoke((Action)(() =>
        {
            try
            {
                if (lifetime.IsCancellationRequested) { e.Cancel = true; return; }
                using var dialog = new SaveFileDialog
                {
                    Title = "Save VitriFit export",
                    FileName = Path.GetFileName(e.ResultFilePath),
                    Filter = "All files (*.*)|*.*",
                    AddExtension = false, OverwritePrompt = true
                };
                if (dialog.ShowDialog(this) == DialogResult.OK)
                    e.ResultFilePath = dialog.FileName;
                else e.Cancel = true;
            }
            catch { e.Cancel = true; }
            finally { deferral.Complete(); }
        }));
    }

    private async Task RunSmokeAsync(CoreWebView2 core, string runtime)
    {
        // Explicit CI-only mode, disposable library only, no production JS bridge.
        bool mounted = false;
        for (int i = 0; i < 80; i++)
        {
            string ok = await core.ExecuteScriptAsync("Boolean(document.querySelector('button') && document.body.innerText.includes('Library'))");
            if (ok == "true") { mounted = true; break; }
            await Task.Delay(250, lifetime.Token);
        }
        if (!mounted) throw new InvalidOperationException("React UI did not mount in WebView2.");
        string create = await core.ExecuteScriptAsync("""
            (async () => {
                const r = await fetch('/api/projects', {method:'POST', headers:{'Content-Type':'application/json'},
                    body:JSON.stringify({name:'Synthetic desktop smoke'})});
                return r.status === 201 || r.ok;
            })()
            """);
        // ExecuteScriptAsync does not await JS promises. Poll through the DOM via
        // a separate async state flag, then exercise the real backup download.
        _ = create;
        await core.ExecuteScriptAsync("""
            window.__desktopSmokeProject = false;
            fetch('/api/projects').then(r=>r.json()).then(rows=>{
                window.__desktopSmokeProject = rows.some(x=>x.name==='Synthetic desktop smoke');
            });
            """);
        bool found = false;
        for (int i = 0; i < 60; i++)
        {
            if (await core.ExecuteScriptAsync("window.__desktopSmokeProject === true") == "true") { found = true; break; }
            await core.ExecuteScriptAsync("fetch('/api/projects').then(r=>r.json()).then(rows=>{window.__desktopSmokeProject=rows.some(x=>x.name==='Synthetic desktop smoke')});");
            await Task.Delay(250, lifetime.Token);
        }
        if (!found) throw new InvalidOperationException("Local project creation failed inside the desktop window.");
        var backup = Path.Combine(Path.GetDirectoryName(smokeReport!)!, "desktop-backup.zip");
        await TestDownloadAsync(core, backup, """
            (()=>{const a=document.querySelector('a[href="/api/backup"]'); if(!a)return false; a.click(); return true})()
            """);
        // FTIR/TGA and publication exports also use browser-created blobs.
        var blob = Path.Combine(Path.GetDirectoryName(smokeReport!)!, "desktop-probe.json");
        await TestDownloadAsync(core, blob, """
            (()=>{const u=URL.createObjectURL(new Blob(['{"synthetic":true}'],{type:'application/json'}));
              const a=document.createElement('a');a.href=u;a.download='desktop-probe.json';a.click();
              setTimeout(()=>URL.revokeObjectURL(u),3000);return true})()
            """);
        // Block even a different loopback hostname. No external site is contacted.
        var refused = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        EventHandler<CoreWebView2NavigationStartingEventArgs> probe = (_, e) =>
        {
            if (e.Uri == "http://localhost:8000/") refused.TrySetResult(e.Cancel);
        };
        core.NavigationStarting += probe;
        try
        {
            core.Navigate("http://localhost:8000/");
            if (!await refused.Task.WaitAsync(TimeSpan.FromSeconds(10), lifetime.Token))
                throw new InvalidOperationException("Non-approved origin was not refused.");
        }
        finally { core.NavigationStarting -= probe; }
        File.WriteAllText(smokeReport!, JsonSerializer.Serialize(new { ok = true, runtime, backup, blob, mounted, project = found, navigationRefused = true }));
    }

    private async Task TestDownloadAsync(CoreWebView2 core, string path, string script)
    {
        var downloaded = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        EventHandler<CoreWebView2DownloadStartingEventArgs> accept = (_, e) =>
        {
            e.ResultFilePath = path;
            e.Handled = true; // CI only: no user dialog.
            var op = e.DownloadOperation;
            void Check()
            {
                if (op.State == CoreWebView2DownloadState.Completed) downloaded.TrySetResult(true);
                if (op.State == CoreWebView2DownloadState.Interrupted) downloaded.TrySetResult(false);
            }
            op.StateChanged += (_, _) => Check();
            Check();
        };
        core.DownloadStarting += accept;
        try
        {
            string clicked = await core.ExecuteScriptAsync(script);
            if (clicked != "true" || !await downloaded.Task.WaitAsync(TimeSpan.FromSeconds(45), lifetime.Token))
                throw new InvalidOperationException("WebView2 download failed: " + Path.GetFileName(path));
        }
        finally { core.DownloadStarting -= accept; }
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing && !resourcesDisposed)
        {
            resourcesDisposed = true;
            lifetime.Cancel();
            // Dispose the web control before shutting down its local backend.
            web.Dispose();
            backend.Dispose();
            lifetime.Dispose();
        }
        base.Dispose(disposing);
    }
}
