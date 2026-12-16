using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("Shiny Pilot")]
[assembly: AssemblyProduct("Shiny Pilot Gen3")]
[assembly: AssemblyInformationalVersion("0.0.5")]
[assembly: AssemblyVersion("0.0.5")]

internal static class Launcher {
    const string Build = "@BUILD_ID@";
    const string Profile = "@PROFILE@";

    static void Prepare(string root) {
        Directory.CreateDirectory(root);
        string stamp = Path.Combine(root, ".build");
        if (File.Exists(stamp) && File.ReadAllText(stamp) == Build &&
            File.Exists(Path.Combine(root, "runtime", "pythonw.exe")) &&
            File.Exists(Path.Combine(root, "runtime", "@RUNTIME_DLL@")) &&
            File.Exists(Path.Combine(root, "runtime", "DLLs", "_tkinter.pyd")) &&
            File.Exists(Path.Combine(root, "runtime", "tcl", "tcl8.6", "init.tcl")) &&
            File.Exists(Path.Combine(root, "run.py"))) return;

        // Only replace immutable resources from the embedded allowlist.
        // Work saves, preferences, battery files and backups are never entries.
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("Pilot.files"))
        using (var zip = new ZipArchive(stream, ZipArchiveMode.Read)) {
            foreach (var item in zip.Entries) {
                string dest = Path.GetFullPath(Path.Combine(root, item.FullName));
                if (!dest.StartsWith(root + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException(item.FullName);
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

    [STAThread]
    static int Main(string[] args) {
        try {
            string root = Path.GetFullPath(Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "ShinyPilot", Profile));
            using (var gate = new Mutex(false, @"Local\ShinyPilot." + Profile + ".Install")) {
                try { gate.WaitOne(); } catch (AbandonedMutexException) {}
                try { Prepare(root); } finally { gate.ReleaseMutex(); }
            }
            string region = args.Length == 1 && (args[0] == "jp" || args[0] == "us") ? " " + args[0] : "";
            string runtime = Path.Combine(root, "runtime");
            var start = new ProcessStartInfo(Path.Combine(runtime, "pythonw.exe"),
                "-E -s -B \"" + Path.Combine(root, "run.py") + "\"" + region);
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
            env["TCL_LIBRARY"] = Path.Combine(runtime, "tcl", "tcl8.6");
            env["TK_LIBRARY"] = Path.Combine(runtime, "tcl", "tk8.6");
            using (var child = Process.Start(start)) {
                child.WaitForExit();
                if (child.ExitCode != 0) {
                    MessageBox.Show("工具异常退出，请查看日志。\nShiny Pilot exited with code 0x" +
                        child.ExitCode.ToString("X8") + "\n" + Path.Combine(root, "startup.log"),
                        "Shiny Pilot", MessageBoxButtons.OK, MessageBoxIcon.Error);
                }
                return child.ExitCode;
            }
        } catch (Exception ex) {
            MessageBox.Show("启动失败 / Launch failed\n" + ex.Message, "Shiny Pilot",
                MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
