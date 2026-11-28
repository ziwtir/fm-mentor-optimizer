using System;
using System.IO;
using System.Text;
using FM.GamePlugin;
using SI.Core;
using SI.Interop;
using DateTime = System.DateTime;
using TimeSpan = System.TimeSpan;

namespace FMMentoringMod;

/// <summary>
/// Writes what the game's UI sends to the engine into BepInEx\mentoring-optimizer.log.
/// Mentoring events are always written, plus every other UI event for two minutes after one
/// (or while recording with F7).
/// </summary>
internal static class Recorder
{
    private const int MaxLines = 60000;

    private static readonly object Gate = new();
    private static StreamWriter _writer;
    private static string _last;
    private static int _repeats;
    private static int _lines;

    public static bool Recording { get; private set; }
    public static int Session { get; private set; }

    public static void Open(string path)
    {
        try
        {
            _writer = new StreamWriter(path, append: false, Encoding.UTF8) { AutoFlush = true };
            Write($"FM Mentoring Optimizer log, started {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"Could not open {path}: {e.Message}");
        }
    }

    public static void Toggle()
    {
        lock (Gate)
        {
            Recording = !Recording;
            if (Recording)
            {
                Session++;
                Write($"\n=== Recording {Session} started {DateTime.Now:HH:mm:ss} ===");
            }
            else
            {
                Write($"=== Recording {Session} stopped {DateTime.Now:HH:mm:ss} ===\n");
            }
        }
        Plugin.L.LogInfo(Recording ? $"Recording {Session} started" : $"Recording {Session} stopped");
    }

    public static string EventName(uint id) =>
        Enum.IsDefined(typeof(InteropEventIDs), id) ? ((InteropEventIDs)id).ToString() : id.ToString();

    private static bool _firstEventLogged;
    private static DateTime _lastMentoringEvent = DateTime.MinValue;

    /// <summary>For two minutes after any mentoring event, every UI event is captured, no F7 needed.</summary>
    private static readonly TimeSpan AutoCaptureWindow = TimeSpan.FromMinutes(2);

    public static void OnSendEvent(uint id, InteropReference target, TypedValue data)
    {
        var name = EventName(id);
        if (!_firstEventLogged)
        {
            _firstEventLogged = true;
            Plugin.L.LogInfo($"Hook working: first UI event seen ({name})");
        }

        var now = DateTime.UtcNow;
        var mentoring = name.IndexOf("Mentor", StringComparison.OrdinalIgnoreCase) >= 0;
        var saveOrLoad = name.IndexOf("SaveGame", StringComparison.OrdinalIgnoreCase) >= 0 ||
                         name.IndexOf("LoadGame", StringComparison.OrdinalIgnoreCase) >= 0 ||
                         name.IndexOf("LoadedSaveGame", StringComparison.OrdinalIgnoreCase) >= 0 ||
                         name.IndexOf("LoadUnsavedGame", StringComparison.OrdinalIgnoreCase) >= 0;
        if (mentoring) _lastMentoringEvent = now;
        var nearMentoring = now - _lastMentoringEvent < AutoCaptureWindow;
        if (!mentoring && !saveOrLoad && !nearMentoring && !Recording) return;

        var sb = new StringBuilder();
        sb.Append(DateTime.Now.ToString("HH:mm:ss.fff")).Append(' ');
        sb.Append(mentoring ? "[MENTORING] " : "").Append(name).Append(" (").Append(id).Append(')');
        sb.Append("\n    target: ");
        Dumper.Il2Cpp(target, 5, sb);
        sb.Append("\n    data:   ");
        Dumper.Il2Cpp(data, 5, sb);
        Write(sb.ToString(), dedupeKey: name + "|" + Strip(sb));

        if (mentoring && name != "EventFmxClearMentoringGroupCache") Plugin.L.LogInfo($"Saw {name}");
    }

    private static string Strip(StringBuilder sb)
    {
        // Same event and arguments, different timestamp -> treat as a repeat.
        var s = sb.ToString();
        var space = s.IndexOf(' ');
        return space > 0 ? s.Substring(space + 1) : s;
    }

    public static void Error(string where, Exception e)
    {
        Write($"!! error in {where}: {e.GetType().Name}: {e.Message}");
    }

    private static void Write(string text, string dedupeKey = null)
    {
        lock (Gate)
        {
            if (_writer == null) return;
            if (dedupeKey != null)
            {
                if (_lines >= MaxLines) return;
                if (dedupeKey == _last)
                {
                    _repeats++;
                    return;
                }
                _last = dedupeKey;
            }
            if (_repeats > 0)
            {
                _writer.WriteLine($"    (same event repeated {_repeats} more times)");
                _repeats = 0;
            }
            _writer.WriteLine(text);
            _lines++;
            if (_lines == MaxLines) _writer.WriteLine("    (log limit reached)");
        }
    }
}
