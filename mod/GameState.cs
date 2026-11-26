using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using BepInEx;
using FM.GamePlugin;
using SI.Interop;

namespace FMMentoringMod;

/// <summary>
/// What the mod has learned about the open career by watching the UI's own events:
/// the game's interop object, the mentoring groups on screen and the team's training record.
/// Nothing here is read from FM's memory directly; it all comes from events FM sends anyway.
/// </summary>
internal static class GameState
{
    // Id keys inside FM's references (hashes of property names), seen in FM27 27.1.
    public const uint KeyType = 825307168;
    public const uint KeyGame = 1198877028;
    public const uint KeyPersonUid = 1685218662;
    public const uint KeyGroupTeam = 1769566810;
    public const uint KeyGroupIndex = 1835493732;
    public const uint KeyTrainingTeam = 1416914273;

    public const int TypePerson = 28;
    public const int TypeMentoringGroup = 65;
    public const int TypeTeamTraining = 128;

    public static GameInteropSubsystem Interop;

    /// <summary>Id pairs of a mentoring group seen on screen; other groups differ only in the index.</summary>
    public static List<(uint Key, int Value)> GroupTemplate;

    /// <summary>Highest group number in the most recent refresh of the mentoring screen.</summary>
    public static int GroupCount;

    public static DateTime LastMentoringScreen = DateTime.MinValue;

    private static readonly HashSet<int> Burst = new();
    private static DateTime _lastClear = DateTime.MinValue;

    private static string StorePath => Path.Combine(Paths.ConfigPath, "FMMentoringOptimizer.teams.txt");
    private static Dictionary<int, List<(uint Key, int Value)>> _training;

    public static int GameId => Value(GroupTemplate, KeyGame);
    public static int TeamId => Value(GroupTemplate, KeyGroupTeam);
    public static bool OnMentoringScreen => GroupTemplate != null && DateTime.UtcNow - LastMentoringScreen < TimeSpan.FromMinutes(30);

    public static void Observe(uint eventId, InteropReference target)
    {
        if (target == null) return;
        var ids = Read(target);
        if (ids.Count == 0) return;
        var type = Value(ids, KeyType);

        if (type == TypeMentoringGroup && eventId == (uint)InteropEventIDs.EventFmxClearMentoringGroupCache)
        {
            var now = DateTime.UtcNow;
            if (now - _lastClear > TimeSpan.FromSeconds(1)) Burst.Clear(); // FM refreshes every group in one go
            _lastClear = now;
            LastMentoringScreen = now;
            Burst.Add(Value(ids, KeyGroupIndex));
            GroupCount = Burst.Max();
            GroupTemplate = ids;
        }
        else if (type == TypeTeamTraining)
        {
            RememberTraining(ids);
        }
    }

    /// <summary>The team's training record, needed to add a group. Learned the first time FM adds or deletes one.</summary>
    public static List<(uint Key, int Value)> TeamTraining()
    {
        LoadTraining();
        if (GroupTemplate == null || !_training.TryGetValue(TeamId, out var stored)) return null;
        // The game id can change between sessions; everything else belongs to the team.
        return stored.Select(p => p.Key == KeyGame ? (p.Key, GameId) : p).ToList();
    }

    private static void RememberTraining(List<(uint Key, int Value)> ids)
    {
        LoadTraining();
        var team = Value(ids, KeyTrainingTeam);
        if (team == 0) return;
        _training[team] = ids;
        try
        {
            File.WriteAllLines(StorePath, _training.Select(kv =>
                kv.Key + "=" + string.Join(",", kv.Value.Select(p => p.Key + ":" + p.Value))));
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"Couldn't remember the team's training record: {e.Message}");
        }
    }

    private static void LoadTraining()
    {
        if (_training != null) return;
        _training = new Dictionary<int, List<(uint Key, int Value)>>();
        try
        {
            if (!File.Exists(StorePath)) return;
            foreach (var line in File.ReadAllLines(StorePath))
            {
                var eq = line.IndexOf('=');
                if (eq <= 0) continue;
                var pairs = line[(eq + 1)..].Split(',', StringSplitOptions.RemoveEmptyEntries)
                    .Select(s => s.Split(':'))
                    .Select(a => (uint.Parse(a[0]), int.Parse(a[1])))
                    .ToList();
                _training[int.Parse(line[..eq])] = pairs;
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"Ignoring {StorePath}: {e.Message}");
        }
    }

    public static List<(uint Key, int Value)> Read(InteropReference r)
    {
        var list = new List<(uint, int)>();
        var ids = r.m_id;
        if (ids == null) return list;
        for (var i = 0; i < ids.Count; i++)
        {
            var p = ids[i];
            list.Add((p.m_id, p.m_value));
        }
        return list;
    }

    public static int Value(List<(uint Key, int Value)> ids, uint key)
    {
        if (ids == null) return 0;
        foreach (var p in ids)
            if (p.Key == key)
                return p.Value;
        return 0;
    }
}
