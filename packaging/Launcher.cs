using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("Shiny Pilot")]
[assembly: AssemblyProduct("Shiny Pilot Gen3")]
[assembly: AssemblyInformationalVersion("0.0.5")]
[assembly: AssemblyVersion("0.0.5")]

internal static class Launcher {
    const string Build = "@BUILD_ID@";
    const string Profile = "@PROFILE@";

    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr window);
    [DllImport("user32.dll")] static extern bool ShowWindowAsync(IntPtr window, int command);

    // Match only this edition's GUI, including an older launcher still in use.
    static bool ActivateExisting(string runtime) {
        string exe = Path.Combine(runtime, "pythonw.exe");
        foreach (var process in Process.GetProcessesByName("pythonw")) {
            using (process) {
                try {
                    IntPtr window = process.MainWindowHandle;
                    if (window == IntPtr.Zero ||
                        !String.Equals(process.MainModule.FileName, exe, StringComparison.OrdinalIgnoreCase))
                        continue;
                    if (IsIconic(window)) ShowWindowAsync(window, 9); // SW_RESTORE
                    SetForegroundWindow(window);
                    return true;
                } catch (InvalidOperationException) {
                    // A process can exit during enumeration.
                } catch (System.ComponentModel.Win32Exception) {
                    // An unrelated process may be inaccessible.
                }
            }
        }
        return false;
    }

    static bool Ready(string root) {
        string stamp = Path.Combine(root, ".build");
        return File.Exists(stamp) && File.ReadAllText(stamp) == Build &&
            File.Exists(Path.Combine(root, "runtime", "pythonw.exe")) &&
            File.Exists(Path.Combine(root, "runtime", "@RUNTIME_DLL@")) &&
            File.Exists(Path.Combine(root, "runtime", "DLLs", "_tkinter.pyd")) &&
            File.Exists(Path.Combine(root, "runtime", "tcl", "tcl8.6", "init.tcl")) &&
            File.Exists(Path.Combine(root, "run.py"));
    }

    // On update most of the runtime and game files are identical.
    static bool Unchanged(ZipArchiveEntry item, string path, HashAlgorithm sha) {
        var file = new FileInfo(path);
        if (!file.Exists || file.Length != item.Length) return false;
        using (var installed = file.OpenRead())
        using (var bundled = item.Open())
            return Convert.ToBase64String(sha.ComputeHash(installed)) ==
                   Convert.ToBase64String(sha.ComputeHash(bundled));
    }

    static volatile int progress;
    static void Prepare(string root) {
        Directory.CreateDirectory(root);
        string stamp = Path.Combine(root, ".build");
        File.Delete(stamp);  // An interrupted update must be retried.

        // Only replace immutable resources from the embedded allowlist.
        // Work saves, preferences, battery files and backups are never entries.
        using (var sha = new SHA256CryptoServiceProvider())
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("Pilot.files"))
        using (var zip = new ZipArchive(stream, ZipArchiveMode.Read)) {
            int index = 0;
            foreach (var item in zip.Entries) {
                progress = 100 * index++ / zip.Entries.Count;
                string dest = Path.GetFullPath(Path.Combine(root, item.FullName));
                if (!dest.StartsWith(root + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException(item.FullName);
                if (Unchanged(item, dest, sha)) continue;
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                string tmp = dest + ".install-" + Guid.NewGuid().ToString("N");
                try {
                    using (var src = item.Open())
                    using (var output = new FileStream(tmp, FileMode.CreateNew, FileAccess.Write)) {
                        src.CopyTo(output);
                        if (output.Length != item.Length) throw new InvalidDataException(item.FullName);
                    }
                    if (File.Exists(dest)) File.Replace(tmp, dest, null);
                    else File.Move(tmp, dest);
                } finally {
                    if (File.Exists(tmp)) File.Delete(tmp);
                }
            }
        }
        File.WriteAllText(stamp, Build);
    }

    static void StartWithFeedback(string root, Process child) {
        bool install = !Ready(root);
        if (!install) {
            child.Start();
            if (child.WaitForExit(400) || child.MainWindowHandle != IntPtr.Zero) return;
        }
        using (var form = new Form {
            Text = "Shiny Pilot", Width = 392, Height = 132,
            StartPosition = FormStartPosition.CenterScreen, FormBorderStyle = FormBorderStyle.FixedDialog,
            ControlBox = false, Padding = new Padding(18, 12, 18, 18)
        }) {
            var label = new Label { Dock = DockStyle.Top, AutoSize = false, Height = 28 };
            var bar = new ProgressBar { Dock = DockStyle.Bottom, Height = 12 };
            form.Controls.Add(label);
            form.Controls.Add(bar);
            if (install) {
                label.Text = "正在准备运行文件，请稍候…";
                form.Show();
                var task = Task.Run(() => Prepare(root));
                while (!task.IsCompleted) {
                    bar.Value = progress;
                    Application.DoEvents();
                    Thread.Sleep(40);
                }
                task.GetAwaiter().GetResult();
                child.Start();
            }
            label.Text = "正在启动，请勿重复打开…";
            bar.Style = ProgressBarStyle.Marquee;
            if (!form.Visible) form.Show();
            while (!child.WaitForExit(40)) {
                child.Refresh();
                if (child.MainWindowHandle != IntPtr.Zero) break;
                Application.DoEvents();
            }
        }
    }

    [STAThread]
    static int Main(string[] args) {
        try {
            string root = Path.GetFullPath(Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "ShinyPilot", Profile));
            string runtime = Path.Combine(root, "runtime");
            // Hold the lock from before extraction until the last GUI exits.
            using (var gate = new Mutex(false, @"Local\ShinyPilot." + Profile + ".Running")) {
                bool acquired;
                try { acquired = gate.WaitOne(0); } catch (AbandonedMutexException) { acquired = true; }
                if (!acquired) {
                    ActivateExisting(runtime);
                    return 0;
                }
                try {
                    if (ActivateExisting(runtime)) return 0;
                    Application.EnableVisualStyles();
                    string region = args.Length == 1 && (args[0] == "jp" || args[0] == "us") ? args[0] : "";
                    return Run(root, runtime, region);
                } finally { gate.ReleaseMutex(); }
            }
        } catch (Exception ex) {
            MessageBox.Show("启动失败\n" + ex.Message, "Shiny Pilot",
                MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    static int Run(string root, string runtime, string region) {
        var start = new ProcessStartInfo(Path.Combine(runtime, "pythonw.exe"));
        start.UseShellExecute = false;
        start.CreateNoWindow = true;
        start.WorkingDirectory = root;
        var env = start.EnvironmentVariables;
        env.Remove("GBA_AGENT_PATH_ALIAS");
        env.Remove("GBA_AGENT_IPC_BASE");
        env.Remove("PYTHONHOME");
        env.Remove("PYTHONPATH");
        env.Remove("SHINY_PILOT_VIEWS");
        env["SHINY_PILOT_EXE"] = Application.ExecutablePath;
        env["SHINY_PILOT_MANAGED"] = "1";
        env["TCL_LIBRARY"] = Path.Combine(runtime, "tcl", "tcl8.6");
        env["TK_LIBRARY"] = Path.Combine(runtime, "tcl", "tk8.6");
        for (;;) {
            start.Arguments = "-E -s -B \"" + Path.Combine(root, "run.py") + "\" " + region;
            int code;
            using (var child = new Process { StartInfo = start }) {
                StartWithFeedback(root, child);
                child.WaitForExit();
                code = child.ExitCode;
            }
            // QuickFlow requests a region change without launching a second EXE.
            if (code == 5100 || code == 5102) {
                region = code >= 5102 ? "us" : "jp";
                continue;
            }
            if (code != 0) {
                MessageBox.Show("工具异常退出，请查看日志。\n退出代码 0x" +
                    code.ToString("X8") + "\n" + Path.Combine(root, "startup.log"),
                    "Shiny Pilot", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
            return code;
        }
    }
}
