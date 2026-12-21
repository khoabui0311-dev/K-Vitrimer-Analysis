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
    private bool resourcesDisposed, webInitialized;
    private CoreWebView2Environment? smokeEnvironment;
    private readonly TaskCompletionSource<string> browserExited = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private string smokeStage = "startup";
    private readonly List<string> smokeEvents = new();

    // Diagnostic files are CI-only and contain synthetic test events, not user data.
    private void Stage(string name)
    {
        if (smokeReport is null) return;
        smokeStage = name;
        Note("stage: " + name);
    }

    private void Note(string message)
    {
        if (smokeReport is null) return;
        smokeEvents.Add(message);
        if (smokeEvents.Count > 64) smokeEvents.RemoveAt(0);
        // Keep a checkpoint even if WebView2 hangs before it can emit a final report.
        string checkpoint = smokeReport + ".progress.json";
        File.WriteAllText(checkpoint + ".tmp",
            JsonSerializer.Serialize(new { stage = smokeStage, events = smokeEvents }));
        File.Move(checkpoint + ".tmp", checkpoint, overwrite: true);
    }

    private async Task ReleaseSmokeProfileAsync()
    {
        // The smoke environment owns a unique temporary profile. Keep pumping the
        // UI message loop until WebView2 releases its files. Never wait for a
        // shared production profile, which might be used by another process.
        if (!webInitialized || web.IsDisposed) return;
        web.Dispose();
        string exitKind = await browserExited.Task.WaitAsync(TimeSpan.FromSeconds(20));
        GC.KeepAlive(smokeEnvironment);
        Note("browser process exited: " + exitKind);
        if (exitKind != "Normal")
            throw new InvalidOperationException("WebView2 browser process exit: " + exitKind);
    }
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
            Stage("runtime");
            var runtime = CoreWebView2Environment.GetAvailableBrowserVersionString();
            if (string.IsNullOrWhiteSpace(runtime))
                throw new InvalidOperationException("Microsoft WebView2 Runtime is unavailable.");
            string profile = smokeReport is null
                ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "VitriFit2-Preview", "webview")
                : Path.Combine(Path.GetDirectoryName(smokeReport)!, "webview-test-profile");
            Stage("create-environment");
            var env = await CoreWebView2Environment.CreateAsync(userDataFolder: profile)
                .WaitAsync(TimeSpan.FromSeconds(60), lifetime.Token);
            if (smokeReport is not null)
            {
                smokeEnvironment = env;
                env.BrowserProcessExited += (_, e) => browserExited.TrySetResult(e.BrowserProcessExitKind.ToString());
            }
            lifetime.Token.ThrowIfCancellationRequested();
            Stage("initialize-webview");
            await web.EnsureCoreWebView2Async(env).WaitAsync(TimeSpan.FromSeconds(60), lifetime.Token);
            webInitialized = true;
            lifetime.Token.ThrowIfCancellationRequested();
            var core = web.CoreWebView2;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.AreBrowserAcceleratorKeysEnabled = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.AreHostObjectsAllowed = false;
            core.NavigationStarting += (_, e) =>
            {
                e.Cancel = !IsLocal(e.Uri);
                Note($"navigation: {e.Uri}; cancelled={e.Cancel}; userInitiated={e.IsUserInitiated}");
            };
            core.FrameNavigationStarting += (_, e) => e.Cancel = !IsLocal(e.Uri);
            core.NewWindowRequested += (_, e) => e.Handled = true;
            core.PermissionRequested += (_, e) =>
            {
                e.State = CoreWebView2PermissionState.Deny;
                Note("permission denied: " + e.PermissionKind);
            };
            if (smokeReport is null) core.DownloadStarting += OnUserDownload;
            else
                // Avoid runner-specific missing Downloads folders. Downloads still
                // travel through the real WebView2 DownloadStarting/StateChanged path.
                core.Profile.DefaultDownloadFolderPath = Path.GetDirectoryName(smokeReport)!;
            core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All,
                CoreWebView2WebResourceRequestSourceKinds.All);
            core.WebResourceRequested += (_, e) =>
            {
                if (!IsAllowedResource(e.Request.Uri))
                    e.Response = env.CreateWebResourceResponse(null, 403, "Blocked by VitriFit desktop", "");
            };

            Stage("backend-ready");
            string exe = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "VitriFit2.exe"));
            await backend.StartAsync(exe, dataDir, lifetime.Token);
            lifetime.Token.ThrowIfCancellationRequested();
            Stage("navigate-app");
            var nav = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
            EventHandler<CoreWebView2NavigationCompletedEventArgs> completed = (_, e) =>
            {
                Note($"navigation completed: success={e.IsSuccess}; status={e.WebErrorStatus}");
                if (e.IsSuccess) nav.TrySetResult(true);
                else nav.TrySetException(new InvalidOperationException("Navigation failed: " + e.WebErrorStatus));
            };
            core.NavigationCompleted += completed;
            try
            {
                core.Navigate(LocalUrl);
                await nav.Task.WaitAsync(TimeSpan.FromSeconds(45), lifetime.Token);
            }
            finally { core.NavigationCompleted -= completed; }
            status.Visible = false;
            web.BringToFront();
            if (smokeReport is not null)
            {
                await RunSmokeAsync(core);
                Stage("release-webview-profile");
                await ReleaseSmokeProfileAsync();
                File.WriteAllText(smokeReport, JsonSerializer.Serialize(new
                {
                    ok = true, runtime,
                    backup = Path.Combine(Path.GetDirectoryName(smokeReport)!, "desktop-backup.zip"),
                    blob = Path.Combine(Path.GetDirectoryName(smokeReport)!, "desktop-probe.json"),
                    mounted = true, project = true, navigationRefused = true, events = smokeEvents
                }));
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
            {
                string failedStage = smokeStage;
                string? cleanupError = null;
                try { await ReleaseSmokeProfileAsync(); }
                catch (Exception cleanup) { cleanupError = cleanup.Message; }
                File.WriteAllText(smokeReport, JsonSerializer.Serialize(new
                {
                    ok = false, stage = failedStage, error = ex.Message,
                    errorType = ex.GetType().Name, cleanupError, events = smokeEvents
                }));
            }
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

    private async Task RunSmokeAsync(CoreWebView2 core)
    {
        // Explicit CI-only mode, disposable library only, no production JS bridge.
        Stage("mount-react");
        bool mounted = false;
        for (int i = 0; i < 80; i++)
        {
            string ok = await ScriptAsync(core, "Boolean(document.querySelector('#vitrifit-studio[data-workspace] button[data-workspace-entry]'))");
            if (ok == "true") { mounted = true; break; }
            await Task.Delay(250, lifetime.Token);
        }
        if (!mounted) throw new InvalidOperationException("React UI did not mount in WebView2.");
        Stage("create-project");
        // Await the actual response instead of starting an unobserved JS promise.
        string created = await EvaluateSmokeAsync(core, """
            (async () => {
                const r = await fetch('/api/projects', {method:'POST', headers:{'Content-Type':'application/json'},
                    body:JSON.stringify({name:'Synthetic desktop smoke'})});
                if (!r.ok) throw new Error('Project POST status '+r.status);
                const list = await fetch('/api/projects');
                if (!list.ok) throw new Error('Project GET status '+list.status);
                return (await list.json()).some(x=>x.name==='Synthetic desktop smoke');
            })()
            """);
        if (created != "true") throw new InvalidOperationException("Local project creation failed inside the desktop window.");
        // Enter the real workspace through trusted input before locating its
        // backup link. Quick Analysis intentionally hides library controls.
        Stage("open-research-workspace");
        await ScriptAsync(core, "window.__vitrifitSmokeTrustedClicks = 0");
        await TrustedClickAsync(core, "button[data-workspace-entry=\"Research Workspace\"]", 1);
        bool researchVisible = false;
        for (int i = 0; i < 80; i++)
        {
            string ok = await ScriptAsync(core, "Boolean(document.querySelector('#vitrifit-studio[data-workspace=\"Research Workspace\"] #library-backup-download')?.getClientRects().length)");
            if (ok == "true") { researchVisible = true; break; }
            await Task.Delay(250, lifetime.Token);
        }
        if (!researchVisible) throw new InvalidOperationException("Research Workspace backup control did not become visible.");
        // A single document and two distinct trusted download gestures. Do not
        // reload the document or allow MultipleAutomaticDownloads in the host.
        await ScriptAsync(core, "window.__vitrifitSmokeTrustedClicks = 0");
        Stage("download-backup");
        var backup = Path.Combine(Path.GetDirectoryName(smokeReport!)!, "desktop-backup.zip");
        await TestDownloadAsync(core, backup, "#library-backup-download", 1);

        // Model the real export pattern: a trusted button click synchronously
        // creates and activates a blob link. This button exists only in CI.
        Stage("download-blob");
        string added = await ScriptAsync(core, """
            (() => {
                const b=document.createElement('button');
                b.id='vitrifit-native-smoke-export';
                b.type='button';
                b.textContent='Synthetic native export';
                Object.assign(b.style,{position:'fixed',top:'8px',left:'8px',
                  zIndex:'2147483647',padding:'12px',background:'#fff',color:'#000'});
                b.addEventListener('click',()=>{
                    const u=URL.createObjectURL(new Blob(['{"synthetic":true}'],{type:'application/json'}));
                    const a=document.createElement('a');
                    a.href=u;a.download='desktop-probe.json';
                    document.body.appendChild(a);a.click();a.remove();
                    setTimeout(()=>URL.revokeObjectURL(u),60000);
                });
                document.body.appendChild(b);
                return true;
            })()
            """);
        if (added != "true")
            throw new InvalidOperationException("Could not mount CI-only blob export control.");
        var blob = Path.Combine(Path.GetDirectoryName(smokeReport!)!, "desktop-probe.json");
        await TestDownloadAsync(core, blob, "#vitrifit-native-smoke-export", 2);
        await ScriptAsync(core, "document.getElementById('vitrifit-native-smoke-export').remove()");
        await TestThermalWorkspaceAsync(core);
        await TestDmaComparisonAsync(core);
        // Block even a different loopback hostname. No external site is contacted.
        Stage("refuse-nonlocal-navigation");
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

    }

    private async Task TestThermalWorkspaceAsync(CoreWebView2 core)
    {
        Stage("thermal-studio-import");
        // CI-only synthetic file, rendered by this WebView2 instance. Existing
        // trusted native download tests above remain unchanged.
        await EvaluateSmokeAsync(core, """
            (async()=>{
                const send=async(path,body)=>{const r=await fetch('/api'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!r.ok)throw Error(await r.text());return r.json();};
                const project=(await (await fetch('/api/projects')).json())[0].id;
                const sample=(await send('/projects/'+project+'/samples',{name:'Native thermal QA'})).id;
                const specimen=(await send('/v2/samples/'+sample+'/specimens',{label:'P-01'})).id;
                await send('/v2/specimens/'+specimen+'/measurements',{technique:'DMA',method:'temperature_ramp'});
                localStorage.setItem('cx66-native',JSON.stringify({project,sample,specimen}));return true;
            })()
            """);
        core.Reload();
        await Task.Delay(1500, lifetime.Token);
        await EvaluateSmokeAsync(core, """
            (async()=>{
                const wait=async(fn,label='thermal control')=>{for(let i=0;i<150;i++){const v=fn();if(v)return v;await new Promise(r=>setTimeout(r,80));}throw Error('Thermal UI wait expired: '+label);};
                const btn=(text)=>[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===text&&!b.disabled);
                const click=async(text)=>(await wait(()=>btn(text),text)).click();
                const select=async(label,value)=>{const el=await wait(()=>[...document.querySelectorAll('select')].find(e=>(e.getAttribute('aria-label')===label||e.closest('label')?.textContent.startsWith(label))&&[...e.options].some(o=>o.value===value)),label+' = '+value);Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(el,value);el.dispatchEvent(new Event('change',{bubbles:true}));};
                const ids=JSON.parse(localStorage.getItem('cx66-native'));
                await click('Research Workspace');await select('Project',ids.project);
                const sampleButton=await wait(()=>[...document.querySelectorAll('button.mb-sample')].find(b=>b.dataset.sampleId===ids.sample),'sample tree entry');
                for(let d=sampleButton.closest('details');d;d=d.parentElement.closest('details'))d.open=true;
                sampleButton.click();
                await click('DMA · DSC · Rheology · Tensile');await select('Specimen',ids.specimen);
                (await wait(()=>[...document.querySelectorAll('button.profile-measurement')].find(b=>b.textContent.includes('DMA')))).click();
                const input=await wait(()=>document.querySelector('.thermal-studio input[type=file]'));
                const lines=['T [°C],Ep [MPa],Epp [MPa]'];for(let i=0;i<=50;i++){const t=20+i;lines.push(t.toFixed(1)+',1000.0,'+(100+400*Math.exp(-(((t-45)/8)**2))).toFixed(8));}
                const transfer=new DataTransfer();transfer.items.add(new File([lines.join('\n')],'Đo nhiệt DMA.txt',{type:'text/plain'}));input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}));
                await click('Inspect & map file (Excel / text)');
                (await wait(()=>[...document.querySelectorAll('.block-list button')].find(b=>!b.disabled))).click();
                await wait(()=>document.querySelector('.thermal-studio .source-drawer')?.open===false);
                const unit=[...document.querySelectorAll('.thermal-studio select')].find(e=>e.closest('label')?.textContent.startsWith('Modulus unit'));
                if(unit.value!=='')throw Error('Implicit DMA unit');
                if(btn('Store file and plot'))throw Error('Unconfirmed import enabled');
                await select('Modulus unit','MPa');
                (await wait(()=>document.querySelector('.thermal-studio .unit-confirmation input:not(:disabled)'))).click();
                await click('Store file and plot');
                (await wait(()=>[...document.querySelectorAll('.thermal-studio button')].find(b=>b.textContent.startsWith('Segment 1: heating')))).click();
                await click('Save analysis (new immutable record)');
                await wait(()=>document.querySelector('.profile-analysis')?.textContent.includes('45.00 °C'));
                if(document.querySelectorAll('.thermal-studio .js-plotly-plot').length!==1)throw Error('Duplicate thermal plots');
                const field=async(label,value)=>{const el=await wait(()=>[...document.querySelectorAll('.axis-properties input')].find(e=>e.closest('label')?.textContent.startsWith(label)));Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,value);el.dispatchEvent(new Event('input',{bubbles:true}));await new Promise(r=>setTimeout(r,80));};
                const axes=await wait(()=>document.querySelector('.thermal-studio .axis-properties'),'axis properties');
                if(axes.tagName==='DETAILS')axes.open=true;
                const editors=axes.querySelectorAll('.axis-editor');editors[1].open=true;editors[2].open=true;
                await select('Y1 range','manual');await field('Y1 minimum','100');await field('Y1 maximum','2000');
                await select('Y2 scale','log');await click('Apply display settings');
                await wait(()=>document.querySelector('.thermal-studio .js-plotly-plot')?._fullLayout.yaxis2.type==='log');
                const plot=document.querySelector('.thermal-studio .js-plotly-plot');
                if(plot.layout.yaxis.range[0]!==2||Math.abs(plot.layout.yaxis.range[1]-Math.log10(2000))>1e-12)throw Error('Display-unit logarithmic limits were not applied');
                await select('Y1 display unit','GPa');await click('Apply display settings');
                await wait(()=>plot.layout.yaxis.title.text.includes('GPa'));
                if(!document.querySelector('.profile-analysis')?.textContent.includes('45.00 °C'))throw Error('Axis display changed scientific result');
                return true;
            })()
            """);
        foreach (var size in new[] { (1280,720,1.0), (1366,768,1.0), (1920,1080,1.25), (1920,1080,1.5) })
        {
            ClientSize = new Size(size.Item1, size.Item2);
            web.ZoomFactor = size.Item3;
            await Task.Delay(350, lifetime.Token);
            string metrics = await EvaluateSmokeAsync(core, """
                (async()=>{window.scrollTo(0,0);document.querySelectorAll('.workspace-property-scroll,.workspace-center').forEach(e=>e.scrollTop=0);await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));const b=document.querySelector('.thermal-studio .workspace-action .primary');const r=b?.getBoundingClientRect();return {ok:!!r&&r.top>=0&&r.bottom<=innerHeight&&document.documentElement.scrollWidth<=innerWidth,width:innerWidth,height:innerHeight,bottom:r?.bottom,scrollWidth:document.documentElement.scrollWidth};})()
                """);
            Note($"thermal viewport requested: {size.Item1}x{size.Item2}, zoom {size.Item3}; actual {metrics}");
            using var measured = JsonDocument.Parse(metrics);
            if(!measured.RootElement.GetProperty("ok").GetBoolean())
                throw new InvalidOperationException($"Thermal action/overflow at {size}: {metrics}");
        }
        web.ZoomFactor = 1;
    }

    private async Task TestDmaComparisonAsync(CoreWebView2 core)
    {
        Stage("dma-comparison-studio");
        await EvaluateSmokeAsync(core, """
            (async()=>{
                const wait=async(fn)=>{for(let i=0;i<150;i++){const v=fn();if(v)return v;await new Promise(r=>setTimeout(r,80));}throw Error('DMA comparison wait expired');};
                const send=async(path,body)=>{const r=await fetch('/api'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!r.ok)throw Error(await r.text());return r.json();};
                const ids=JSON.parse(localStorage.getItem('cx66-native'));
                const specimen=(await send('/v2/samples/'+ids.sample+'/specimens',{label:'P-02'})).id;
                const measurement=(await send('/v2/specimens/'+specimen+'/measurements',{technique:'DMA',method:'temperature_ramp',conditions:{frequency_hz:1,deformation_mode:'tension',heating_rate_c_min:3}})).id;
                const rows=['T,Ep,Epp'];for(let i=0;i<=50;i++)rows.push(`${20+i},1000,${100+400*Math.exp(-(((i-27)/8)**2))}`);
                const form=new FormData();form.append('file',new File([rows.join('\n')],'Native comparison.csv'));
                const upload=await fetch('/api/v2/measurements/'+measurement+'/thermal/workspace/files',{method:'POST',body:form});if(!upload.ok)throw Error(await upload.text());
                const file=await upload.json();
                await send('/v2/measurements/'+measurement+'/thermal/workspace/analyses',{file_id:file.file_id,columns:{temperature_c:'T',storage_modulus:'Ep',loss_modulus:'Epp'},modulus_unit:'MPa',reversal_threshold_c:5,window:{row_start:0,row_end:50,direction:'heating'},label:'Native second specimen'});
                [...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='Compare'&&!b.disabled).click();
                const select=await wait(()=>document.querySelector('select[aria-label="Comparison workspace"]'));
                Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(select,'dma');select.dispatchEvent(new Event('change',{bubbles:true}));
                await wait(()=>document.querySelectorAll('.dma-source input').length===2);
                for(let i=0;i<2;i++){document.querySelectorAll('.dma-source input')[i].click();await new Promise(r=>setTimeout(r,100));}
                await wait(()=>document.querySelectorAll('.dma-results tbody tr').length===2);
                await wait(()=>document.querySelector('.dma-comparison .js-plotly-plot')?.data?.length===4);
                if(![...document.querySelectorAll('.dma-comparison button')].find(b=>b.textContent==='Calculate mean')?.disabled)throw Error('Aggregation unexpectedly enabled');
                if(!document.querySelector('.dma-results')?.textContent.includes('47 / 0.5'))throw Error('Saved DMA peak missing');
                return true;
            })()
            """);
        foreach (var size in new[] { (1280,720,1.0), (1366,768,1.0), (1920,1080,1.5) })
        {
            ClientSize = new Size(size.Item1, size.Item2);
            web.ZoomFactor = size.Item3;
            await Task.Delay(350, lifetime.Token);
            string metrics = await EvaluateSmokeAsync(core, """
                (async()=>{window.scrollTo(0,0);document.querySelectorAll('.workspace-property-scroll,.workspace-center,.workspace-explorer').forEach(e=>e.scrollTop=0);await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));const r=document.querySelector('.dma-comparison .workspace-action .primary').getBoundingClientRect();return {ok:r.top>=0&&r.bottom<=innerHeight&&document.documentElement.scrollWidth<=innerWidth,width:innerWidth,height:innerHeight,bottom:r.bottom};})()
                """);
            Note($"DMA comparison viewport {size}: {metrics}");
            using var measured = JsonDocument.Parse(metrics);
            if (!measured.RootElement.GetProperty("ok").GetBoolean())
                throw new InvalidOperationException($"DMA comparison action/overflow: {metrics}");
        }
        web.ZoomFactor = 1;
    }

    private Task<string> ScriptAsync(CoreWebView2 core, string script) =>
        core.ExecuteScriptAsync(script).WaitAsync(TimeSpan.FromSeconds(10), lifetime.Token);

    private async Task<string> EvaluateSmokeAsync(CoreWebView2 core, string expression)
    {
        // CI only: await DOM/API operations. Do not manufacture a user
        // gesture with Runtime.evaluate; trusted input is dispatched separately.
        var parameters = JsonSerializer.Serialize(new
        {
            expression, awaitPromise = true, returnByValue = true
        });
        string raw = await core.CallDevToolsProtocolMethodAsync("Runtime.evaluate", parameters)
            .WaitAsync(TimeSpan.FromSeconds(60), lifetime.Token);
        using var doc = JsonDocument.Parse(raw);
        if (doc.RootElement.TryGetProperty("exceptionDetails", out var error))
            throw new InvalidOperationException("Smoke script failed: " + error.GetRawText());
        return doc.RootElement.GetProperty("result").GetProperty("value").GetRawText();
    }

    private async Task TrustedClickAsync(CoreWebView2 core, string selector, int expectedCount)
    {
        // Find an on-screen hit target in CSS viewport pixels. A trusted
        // mouse event models actual user input, unlike JS .click() or
        // Runtime.evaluate's userGesture flag. Assert the observed event's
        // isTrusted and the same-document counter for each download.
        string prepare = """
            (() => {
                const el=document.querySelector(SELECTOR);
                if (!el) throw new Error('Missing download control');
                if (window.__vitrifitSmokeTrustedClicks !== EXPECTED-1)
                    throw new Error('Unexpected document or click count');
                el.scrollIntoView({block:'center',inline:'center',behavior:'instant'});
                const r=el.getBoundingClientRect();
                const x=r.left+r.width/2,y=r.top+r.height/2;
                const hit=document.elementFromPoint(x,y);
                if (!hit || !el.contains(hit))
                    throw new Error('Download control is not visible/hittable');
                el.addEventListener('click',e=>{
                    if (e.isTrusted) window.__vitrifitSmokeTrustedClicks++;
                },{capture:true,once:true});
                return {x,y};
            })()
            """
            .Replace("SELECTOR", JsonSerializer.Serialize(selector))
            .Replace("EXPECTED", expectedCount.ToString(System.Globalization.CultureInfo.InvariantCulture));
        string rect = await EvaluateSmokeAsync(core, prepare);
        using var point = JsonDocument.Parse(rect);
        double x = point.RootElement.GetProperty("x").GetDouble();
        double y = point.RootElement.GetProperty("y").GetDouble();
        async Task Dispatch(string type, string button, int buttons, int clickCount)
        {
            string args = JsonSerializer.Serialize(new { type, x, y, button, buttons, clickCount });
            await core.CallDevToolsProtocolMethodAsync("Input.dispatchMouseEvent", args)
                .WaitAsync(TimeSpan.FromSeconds(10), lifetime.Token);
        }
        await Dispatch("mouseMoved", "none", 0, 0);
        await Dispatch("mousePressed", "left", 1, 1);
        await Dispatch("mouseReleased", "left", 0, 1);
        string count = await ScriptAsync(core, "window.__vitrifitSmokeTrustedClicks");
        if (count != expectedCount.ToString(System.Globalization.CultureInfo.InvariantCulture))
            throw new InvalidOperationException("Trusted download click not observed: " + selector + "; count=" + count);
    }

    private async Task TestDownloadAsync(CoreWebView2 core, string path, string selector, int expectedClickCount)
    {
        var downloaded = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        CoreWebView2DownloadOperation? operation = null;
        EventHandler<object>? stateChanged = null;
        EventHandler<CoreWebView2DownloadStartingEventArgs> accept = (_, e) =>
        {
            e.Handled = true; // CI only: no user dialog.
            if (operation is not null)
            {
                e.Cancel = true;
                downloaded.TrySetException(new InvalidOperationException("Unexpected second download."));
                return;
            }
            try
            {
                e.ResultFilePath = path;
                operation = e.DownloadOperation;
                Note("download started: " + operation.Uri);
                void Check()
                {
                    if (operation.State == CoreWebView2DownloadState.Completed)
                        downloaded.TrySetResult(true);
                    if (operation.State == CoreWebView2DownloadState.Interrupted)
                        downloaded.TrySetException(new InvalidOperationException("Download interrupted: " + operation.InterruptReason));
                }
                stateChanged = (_, _) => Check();
                operation.StateChanged += stateChanged;
                Check();
            }
            catch (Exception ex) { e.Cancel = true; downloaded.TrySetException(ex); }
        };
        core.DownloadStarting += accept;
        try
        {
            await TrustedClickAsync(core, selector, expectedClickCount);
            Note("trusted click: " + Path.GetFileName(path));
            await downloaded.Task.WaitAsync(TimeSpan.FromSeconds(45), lifetime.Token);
            Note("download completed: " + Path.GetFileName(path));
        }
        catch (TimeoutException ex)
        {
            throw new TimeoutException(operation is null
                ? "No DownloadStarting event for " + Path.GetFileName(path)
                : $"Download did not finish: {operation.State}, {operation.InterruptReason}", ex);
        }
        finally
        {
            core.DownloadStarting -= accept;
            if (operation is not null && stateChanged is not null) operation.StateChanged -= stateChanged;
        }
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
