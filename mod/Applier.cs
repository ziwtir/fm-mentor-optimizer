using System;
using System.Collections.Generic;
using System.Linq;
using FM.GamePlugin;
using FM.UI;
using SI.Core;
using SI.Interop;
using IlList = Il2CppSystem.Collections.Generic.List<SI.Interop.InteropReference.Pair>;
using IlValues = Il2CppSystem.Collections.Generic.List<SI.Core.TypedValue>;

namespace FMMentoringMod;

/// <summary>
/// Sets up the plan's groups by sending the same events FM's Mentoring screen sends when you
/// edit a group by hand. One event every few frames, so the game handles them like clicks.
/// </summary>
internal sealed class Applier
{
    private const int FramesBetweenSteps = 3;

    private readonly Queue<(string What, Action Run)> _steps = new();
    private int _wait;

    public string Status { get; private set; } = "";
    public string Summary { get; private set; } = "";
    public bool Finished { get; private set; }
    public bool Failed { get; private set; }

    public static Applier Current;

    /// <summary>Works out what to send. Returns why it can't start, or null when it has started.</summary>
    public static string TryStart(PlanFile plan)
    {
        if (GameState.Interop == null || !GameState.OnMentoringScreen)
            return "Open Training > Mentoring in FM first, then press Assign.";

        var inGame = GameState.GroupCount;
        if (inGame < plan.SaveGroupCount)
            return $"FM shows {inGame} mentoring groups, but the plan was made from a save with {plan.SaveGroupCount}. " +
                   "Save your game, then click Reload and Send to game in the app again.";

        var kept = plan.Groups.Where(g => g.Keep && g.Slot is int s && s >= 1 && s <= plan.SaveGroupCount).ToList();
        var keptSlots = kept.Select(g => g.Slot.Value).ToHashSet();
        var changed = plan.Groups.Except(kept).ToList();
        if (changed.Count == 0)
            return "All of these groups are already set up in your game. Nothing to change.";

        var free = Enumerable.Range(1, inGame).Where(s => !keptSlots.Contains(s)).ToList();
        var toAdd = System.Math.Max(0, changed.Count - free.Count);
        List<(uint Key, int Value)> training = null;
        if (toAdd > 0)
        {
            training = GameState.TeamTraining();
            if (training == null)
                return $"The plan needs {toAdd} more group{(toAdd == 1 ? "" : "s")}. Click FM's \"Create New Mentoring Group\" " +
                       $"{(toAdd == 1 ? "once" : toAdd + " times")}, then press Assign again.";
        }

        var a = new Applier();
        var existingFree = free.ToList();
        for (var i = 1; i <= toAdd; i++)
        {
            free.Add(inGame + i);
            a.Step($"Adding group {inGame + i}", () => Send(InteropEventIDs.EventFmxAddMentoringGroup, new TeamTrainingReference(Ids(training)), TypedValue.Null));
        }

        // Empty every group we're about to change first, so no player is in two groups at once.
        foreach (var slot in existingFree)
            a.Step($"Clearing group {slot}", () => Edit(slot, new int[0]));

        for (var j = 0; j < changed.Count; j++)
        {
            var slot = free[j];
            var uids = changed[j].Members.Select(m => m.Uid).ToArray();
            var names = string.Join(", ", changed[j].Members.Select(m => m.Name));
            a.Step($"Group {slot}: {names}", () => Edit(slot, uids));
        }

        var total = inGame + toAdd;
        for (var slot = 1; slot <= total; slot++)
        {
            var s = slot;
            a.Step("Refreshing the screen", () => Send(InteropEventIDs.EventFmxClearMentoringGroupCache, GroupRef(s), TypedValue.Null));
        }

        var leftEmpty = free.Skip(changed.Count).ToList();
        a.Summary = $"Set up {changed.Count} group{(changed.Count == 1 ? "" : "s")}" +
                    (kept.Count > 0 ? $", left {kept.Count} that were already right" : "") + "." +
                    (leftEmpty.Count > 0
                        ? $" Group{(leftEmpty.Count == 1 ? "" : "s")} {string.Join(", ", leftEmpty)} {(leftEmpty.Count == 1 ? "is" : "are")} now empty; delete {(leftEmpty.Count == 1 ? "it" : "them")} in FM if you don't need {(leftEmpty.Count == 1 ? "it" : "them")}."
                        : "") +
                    " Click another tab and back to Mentoring to see the changes.";

        Plugin.L.LogInfo($"Applying plan: {changed.Count} to set, {kept.Count} kept, {toAdd} to add, slots {string.Join(",", free)}");
        Current = a;
        return null;
    }

    private void Step(string what, Action run) => _steps.Enqueue((what, run));

    /// <summary>Called every frame by the overlay.</summary>
    public void Tick()
    {
        if (Finished) return;
        if (_wait-- > 0) return;
        _wait = FramesBetweenSteps;

        if (_steps.Count == 0)
        {
            Finished = true;
            Status = Summary;
            Plugin.L.LogInfo("Plan applied.");
            return;
        }
        var (what, run) = _steps.Dequeue();
        Status = what;
        try
        {
            run();
        }
        catch (Exception e)
        {
            Failed = Finished = true;
            Status = $"Stopped at \"{what}\": {e.Message}. Check your groups in FM before carrying on.";
            Plugin.L.LogError($"Step '{what}' failed: {e}");
        }
    }

    private static void Edit(int slot, IReadOnlyCollection<int> uids)
    {
        var players = new IlValues();
        foreach (var uid in uids)
        {
            var person = new PersonReference(Ids(new List<(uint Key, int Value)>
            {
                (GameState.KeyType, GameState.TypePerson),
                (GameState.KeyGame, GameState.GameId),
                (GameState.KeyPersonUid, uid),
            }));
            players.Add(Wrap(person));
        }
        Send(InteropEventIDs.EventFmxEditMentoringGroup, GroupRef(slot), Wrap(players));
    }

    private static MentoringGroupReference GroupRef(int slot) =>
        new(Ids(GameState.GroupTemplate.Select(p => p.Key == GameState.KeyGroupIndex ? (p.Key, slot) : p).ToList()));

    /// <summary>FM's id list for a reference, in the same order FM itself uses.</summary>
    private static IlList Ids(List<(uint Key, int Value)> ids)
    {
        var list = new IlList();
        foreach (var (key, value) in ids)
            list.Add(new InteropReference.Pair { m_id = key, m_value = value });
        return list;
    }

    private static TypedValue Wrap(Il2CppSystem.Object value)
    {
        var tv = new ReferenceTypedValue();
        tv.SetValue(value); // the non-generic overload, as FM's UI uses
        return tv;
    }

    private static void Send(InteropEventIDs id, InteropReference target, TypedValue data) =>
        GameState.Interop.SendEvent((uint)id, target, data);
}
