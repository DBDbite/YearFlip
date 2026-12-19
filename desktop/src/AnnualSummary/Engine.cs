using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace AnnualSummary;

/// <summary>渲染引擎桥：定位内置 Python / 核心脚本 / ffmpeg，并运行它。</summary>
public static class Engine
{
    public static string CorePath(string baseDir)
    {
        string a = Path.Combine(baseDir, "core", "generate.py");
        if (File.Exists(a)) return a;
        return Path.Combine(baseDir, "generate.py");
    }

    public static string PythonPath(string baseDir)
    {
        string a = Path.Combine(baseDir, "python", "python.exe");
        if (File.Exists(a)) return a;
        string b = Path.Combine(baseDir, "tools", "python", "python.exe");
        if (File.Exists(b)) return b;
        return "py"; // 回落系统 Python 启动器
    }

    private static ProcessStartInfo StartInfo(string baseDir, string args)
    {
        string python = PythonPath(baseDir);
        var psi = new ProcessStartInfo
        {
            FileName = python,
            Arguments = (python == "py" ? "-3 " : "") + args,
            WorkingDirectory = baseDir,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
        };
        string tmpDir = Path.Combine(baseDir, ".tmp");
        Directory.CreateDirectory(tmpDir);
        psi.Environment["TMP"] = tmpDir;
        psi.Environment["TEMP"] = tmpDir;
        psi.Environment["PYTHONUTF8"] = "1";
        psi.Environment["PYTHONIOENCODING"] = "utf-8";
        return psi;
    }

    public static (int exit, string output) RunSync(string baseDir, string args)
    {
        using var p = Process.Start(StartInfo(baseDir, args))!;
        string outText = p.StandardOutput.ReadToEnd();
        string errText = p.StandardError.ReadToEnd();
        p.WaitForExit();
        return (p.ExitCode, outText + errText);
    }

    /// <summary>异步运行，逐行回调输出（进度行用 \r 分隔，也一并切开）。</summary>
    public static async Task<int> RunAsync(string baseDir, string args,
        Action<string> onLine, System.Threading.CancellationToken cancel)
    {
        using var p = Process.Start(StartInfo(baseDir, args))!;
        using var reg = cancel.Register(() =>
        {
            try { if (!p.HasExited) p.Kill(entireProcessTree: true); } catch { }
        });
        var errTask = Task.Run(async () =>
        {
            string? line;
            while ((line = await p.StandardError.ReadLineAsync()) != null)
                onLine(line);
        });
        var buf = new StringBuilder();
        var reader = p.StandardOutput;
        var chunk = new char[512];
        int n;
        while ((n = await reader.ReadAsync(chunk, 0, chunk.Length)) > 0)
        {
            for (int i = 0; i < n; i++)
            {
                char c = chunk[i];
                if (c == '\n' || c == '\r')
                {
                    if (buf.Length > 0) { onLine(buf.ToString()); buf.Clear(); }
                }
                else buf.Append(c);
            }
        }
        if (buf.Length > 0) onLine(buf.ToString());
        await errTask;
        await p.WaitForExitAsync();
        return p.ExitCode;
    }

    /// <summary>生成一张渐变测试照片（自检用）。</summary>
    public static void MakeTestPhoto(string path)
    {
        const int w = 800, h = 1000;
        var pixels = new byte[w * h * 4];
        for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++)
        {
            int i = (y * w + x) * 4;
            pixels[i] = (byte)(40 + 160 * y / h);       // B
            pixels[i + 1] = (byte)(60 + 90 * x / w);    // G
            pixels[i + 2] = (byte)(180 - 100 * y / h);  // R
            pixels[i + 3] = 255;
        }
        var bmp = BitmapSource.Create(w, h, 96, 96, PixelFormats.Bgra32, null, pixels, w * 4);
        var enc = new JpegBitmapEncoder { QualityLevel = 90 };
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using var fs = File.Create(path);
        enc.Save(fs);
    }
}
