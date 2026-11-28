using System;
using System.Diagnostics;
using System.IO;
using System.Threading.Tasks;

namespace FMMentoringMod;

/// <summary>
/// Runs the bundled engine (the optimizer, without a window) on the most recent save.
/// It runs on a background thread so FM never freezes while the save is read.
/// </summary>
internal static class Engine
{
    private static readonly TimeSpan Timeout = TimeSpan.FromMinutes(3);

    public static string ExePath => Path.Combine(
        Path.GetDirectoryName(typeof(Plugin).Assembly.Location) ?? ".", "engine", "fm-mentor-engine.exe");

    public static bool Installed => File.Exists(ExePath);

    /// <summary>Reads the save with this file name; savedAfter (unix time) waits for a save just made.</summary>
    public static Task<EngineResult> Run(string saveName, long? savedAfter) =>
        Task.Run(() => RunBlocking(saveName, savedAfter));

    private static EngineResult RunBlocking(string saveName, long? savedAfter)
    {
        try
        {
            using var process = Process.Start(new ProcessStartInfo
            {
                FileName = ExePath,
                WorkingDirectory = Path.GetDirectoryName(ExePath) ?? ".",
                Arguments = $"--save-name \"{saveName.Replace("\"", "")}\"" +
                            (savedAfter.HasValue ? $" --saved-after {savedAfter.Value}" : ""),
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
            });
            if (process == null) return EngineResult.Fail("Couldn't start the engine.");

            var stdout = process.StandardOutput.ReadToEndAsync();
            var stderr = process.StandardError.ReadToEndAsync();
            if (!process.WaitForExit((int)Timeout.TotalMilliseconds))
            {
                try { process.Kill(true); } catch { /* already gone */ }
                return EngineResult.Fail("Reading the save took too long.");
            }

            var line = LastLine(stdout.Result);
            if (string.IsNullOrEmpty(line))
            {
                Plugin.L.LogError($"Engine said nothing. stderr: {stderr.Result}");
                return EngineResult.Fail("The engine stopped without an answer. See BepInEx\\LogOutput.log.");
            }
            var json = (System.Collections.Generic.Dictionary<string, object>)MiniJson.Parse(line);
            if (json.TryGetValue("ok", out var ok) && ok is true)
            {
                Plugin.L.LogInfo($"Engine: {line}");
                return new EngineResult { Ok = true };
            }
            var error = json.TryGetValue("error", out var e) ? e as string : null;
            Plugin.L.LogWarning($"Engine error: {line}");
            return EngineResult.Fail(error ?? "The engine couldn't work out a plan.");
        }
        catch (Exception ex)
        {
            Plugin.L.LogError($"Engine failed: {ex}");
            return EngineResult.Fail(ex.Message);
        }
    }

    private static string LastLine(string text)
    {
        var lines = (text ?? "").Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        return lines.Length == 0 ? null : lines[^1];
    }
}

internal sealed class EngineResult
{
    public bool Ok;
    public string Error;

    public static EngineResult Fail(string error) => new() { Ok = false, Error = error };
}
