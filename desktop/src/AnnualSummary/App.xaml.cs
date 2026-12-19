using System;
using System.IO;
using System.Windows;

namespace AnnualSummary;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        if (e.Args.Length >= 2 && e.Args[0] == "--selftest")
        {
            int code = SelfTest.Run(e.Args[1]);
            Shutdown(code);
        }
    }
}

/// <summary>自检：核心引擎、内置 Python、ffmpeg 是否齐全，能否导出封面。</summary>
public static class SelfTest
{
    public static int Run(string dir)
    {
        Directory.CreateDirectory(dir);
        string log = Path.Combine(dir, "selftest-result.txt");
        var lines = new System.Collections.Generic.List<string>();
        bool ok = true;
        string baseDir = AppContext.BaseDirectory;
        string core = Engine.CorePath(baseDir);
        string python = Engine.PythonPath(baseDir);
        string ffmpeg = Path.Combine(baseDir, "tools", "ffmpeg", "ffmpeg.exe");
        lines.Add($"base={baseDir}");
        lines.Add($"core={core} exists={File.Exists(core)}");
        lines.Add($"python={python}");
        lines.Add($"ffmpeg={ffmpeg} exists={File.Exists(ffmpeg)}");
        if (!File.Exists(core)) ok = false;
        if (!File.Exists(ffmpeg)) ok = false;
        try
        {
            string cover = Path.Combine(dir, "selftest-cover.jpg");
            string photo = Path.Combine(dir, "selftest-photo.jpg");
            Engine.MakeTestPhoto(photo);
            var (exit, output) = Engine.RunSync(baseDir,
                $"\"{core}\" \"{photo}\" --cover-only --cover-out \"{cover}\" --width 540 --height 960");
            lines.Add($"cover-exit={exit}");
            lines.Add(output.Trim());
            bool coverOk = exit == 0 && File.Exists(cover) && new FileInfo(cover).Length > 5000;
            lines.Add($"cover-ok={coverOk}");
            if (!coverOk) ok = false;
        }
        catch (Exception ex)
        {
            lines.Add("exception=" + ex.Message);
            ok = false;
        }
        lines.Add(ok ? "SELFTEST-PASS" : "SELFTEST-FAIL");
        File.WriteAllLines(log, lines);
        return ok ? 0 : 1;
    }
}
