using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace FMMentoringMod;

internal sealed class PlanMember
{
    public int Uid;
    public string Name;
    public string Role;
}

internal sealed class PlanGroup
{
    public bool Keep;
    public int? Slot;
    public List<PlanMember> Members = new();
}

/// <summary>The plan the engine writes after reading your latest save.</summary>
internal sealed class PlanFile
{
    public string Club;
    public string Save;
    public string GameDate;
    public DateTime CreatedAt;
    public DateTime SavedAt;
    public int SaveGroupCount;
    public int? TeamId;

    /// <summary>FM's ids of the groups in the save; null when the save reader couldn't tell.</summary>
    public List<int?> CurrentGroupNumbers = new();

    public List<PlanGroup> Groups = new();

    public static string PathOnDisk => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "FM-Mentor-Optimizer", "game-plan.json");

    private static PlanFile _cached;
    private static DateTime _cachedStamp;

    /// <summary>The current plan, re-read when the file changes. Null if there isn't one yet.</summary>
    public static PlanFile Load(out string error)
    {
        error = null;
        try
        {
            var path = PathOnDisk;
            if (!File.Exists(path)) return _cached = null;
            var stamp = File.GetLastWriteTimeUtc(path);
            if (_cached != null && stamp == _cachedStamp) return _cached;
            _cached = Parse(File.ReadAllText(path, Encoding.UTF8));
            _cachedStamp = stamp;
            return _cached;
        }
        catch (Exception e)
        {
            error = "Couldn't read the plan: " + e.Message;
            return _cached = null;
        }
    }

    private static PlanFile Parse(string json)
    {
        var root = (Dictionary<string, object>)MiniJson.Parse(json);
        if (Num(root, "format") != 2) throw new InvalidDataException("made by a different version of the engine. Reinstall the mod");
        var plan = new PlanFile
        {
            Club = Str(root, "club"),
            Save = Str(root, "save"),
            GameDate = Str(root, "game_date"),
            SaveGroupCount = (int)Num(root, "save_group_count"),
            TeamId = root.TryGetValue("team_id", out var t) && t is double td ? (int)td : null,
        };
        if (root.TryGetValue("current_groups", out var cg) && cg is List<object> current)
            foreach (Dictionary<string, object> c in current)
                plan.CurrentGroupNumbers.Add(c.TryGetValue("number", out var n) && n is double nd ? (int)nd : null);
        DateTime.TryParse(Str(root, "created_at"), CultureInfo.InvariantCulture,
            DateTimeStyles.AdjustToUniversal | DateTimeStyles.AssumeUniversal, out plan.CreatedAt);
        DateTime.TryParse(Str(root, "saved_at"), CultureInfo.InvariantCulture,
            DateTimeStyles.AdjustToUniversal | DateTimeStyles.AssumeUniversal, out plan.SavedAt);

        foreach (Dictionary<string, object> g in (List<object>)root["groups"])
        {
            var group = new PlanGroup
            {
                Keep = g.TryGetValue("keep", out var k) && k is true,
                Slot = g.TryGetValue("slot", out var s) && s is double d ? (int)d : null,
            };
            foreach (Dictionary<string, object> m in (List<object>)g["members"])
                group.Members.Add(new PlanMember { Uid = (int)Num(m, "uid"), Name = Str(m, "name"), Role = Str(m, "role") });
            plan.Groups.Add(group);
        }
        return plan;
    }

    private static string Str(Dictionary<string, object> o, string key) =>
        o.TryGetValue(key, out var v) ? v as string : null;

    private static double Num(Dictionary<string, object> o, string key) =>
        o.TryGetValue(key, out var v) && v is double d ? d : 0;
}

/// <summary>A small JSON reader, so the mod doesn't depend on which .NET libraries BepInEx ships.</summary>
internal static class MiniJson
{
    public static object Parse(string s)
    {
        var i = 0;
        var value = Value(s, ref i);
        Skip(s, ref i);
        if (i != s.Length) throw new FormatException("unexpected text after JSON");
        return value;
    }

    private static object Value(string s, ref int i)
    {
        Skip(s, ref i);
        if (i >= s.Length) throw new FormatException("unexpected end of JSON");
        switch (s[i])
        {
            case '{':
                var obj = new Dictionary<string, object>();
                i++;
                Skip(s, ref i);
                if (s[i] == '}') { i++; return obj; }
                while (true)
                {
                    Skip(s, ref i);
                    var key = String(s, ref i);
                    Skip(s, ref i);
                    Expect(s, ref i, ':');
                    obj[key] = Value(s, ref i);
                    Skip(s, ref i);
                    if (s[i] == ',') { i++; continue; }
                    Expect(s, ref i, '}');
                    return obj;
                }
            case '[':
                var list = new List<object>();
                i++;
                Skip(s, ref i);
                if (s[i] == ']') { i++; return list; }
                while (true)
                {
                    list.Add(Value(s, ref i));
                    Skip(s, ref i);
                    if (s[i] == ',') { i++; continue; }
                    Expect(s, ref i, ']');
                    return list;
                }
            case '"':
                return String(s, ref i);
            case 't':
                Word(s, ref i, "true");
                return true;
            case 'f':
                Word(s, ref i, "false");
                return false;
            case 'n':
                Word(s, ref i, "null");
                return null;
            default:
                var start = i;
                while (i < s.Length && "+-0123456789.eE".IndexOf(s[i]) >= 0) i++;
                return double.Parse(s.AsSpan(start, i - start), NumberStyles.Float, CultureInfo.InvariantCulture);
        }
    }

    private static string String(string s, ref int i)
    {
        Expect(s, ref i, '"');
        var sb = new StringBuilder();
        while (s[i] != '"')
        {
            var c = s[i++];
            if (c != '\\')
            {
                sb.Append(c);
                continue;
            }
            var e = s[i++];
            switch (e)
            {
                case 'n': sb.Append('\n'); break;
                case 't': sb.Append('\t'); break;
                case 'r': sb.Append('\r'); break;
                case 'b': sb.Append('\b'); break;
                case 'f': sb.Append('\f'); break;
                case 'u':
                    sb.Append((char)int.Parse(s.AsSpan(i, 4), NumberStyles.HexNumber, CultureInfo.InvariantCulture));
                    i += 4;
                    break;
                default: sb.Append(e); break;
            }
        }
        i++;
        return sb.ToString();
    }

    private static void Word(string s, ref int i, string word)
    {
        if (string.CompareOrdinal(s, i, word, 0, word.Length) != 0) throw new FormatException("bad JSON literal");
        i += word.Length;
    }

    private static void Expect(string s, ref int i, char c)
    {
        if (i >= s.Length || s[i] != c) throw new FormatException($"expected '{c}' in JSON");
        i++;
    }

    private static void Skip(string s, ref int i)
    {
        while (i < s.Length && char.IsWhiteSpace(s[i])) i++;
    }
}
