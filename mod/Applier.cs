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
/// edit a group by hand, one every few frames so the game handles them like clicks.
///
/// Safety rules, learned the hard way:
/// - It only acts if the groups FM shows match the groups in the save the plan came from.
///   A plan from an older save, or from another career, is refused before anything changes.
/// - It never deletes a group. Emptying a group keeps it (as 0/3).
/// - Groups the plan keeps as they are aren't touched at all.
/// </summary>
internal sealed class Applier
{
    private const int FramesBetweenSteps = 3;
    private const int MaxWaitFrames = 240; // ~4 s for FM to show a newly added group

    // A step returns true when done, false to be called again next tick (waiting on FM).
    private readonly Queue<(string What, Func<bool> Run)> _steps = new();
    private int _wait;
    private int _waited;

    public string Status { get; private set; } = "";
    public string Summary { get; private set; } = "";
    public bool Finished { get; private set; }
    public bool Failed { get; private set; }

    public static Applier Current;

    /// <summary>Checks everything, then starts. Returns why it can't start, or null when it has.</summary>
    public static string TryStart(PlanFile plan)
    {
        if (GameState.Interop == null || !GameState.OnMentoringScreen)
            return "Open Training > Mentoring in FM first. If you have no groups yet, create one with FM's " +
                   "\"Create New Mentoring Group\" button, then press Assign.";

        var inGame = GameState.GroupIds.ToHashSet();
        var inSave = plan.CurrentGroupNumbers;
        if (inSave.Any(n => n == null))
            return "The save reader couldn't tell FM's group numbers apart in this save, so the mod won't risk " +
                   "changing anything. Please report this.";
        var saveIds = inSave.Select(n => n.Value).ToHashSet();

        // Groups created in FM after the save (higher ids) are fine: they're treated as spare.
        var missing = saveIds.Except(inGame).ToList();
        var extra = inGame.Except(saveIds).ToList();
        var maxSaved = saveIds.Count == 0 ? 0 : saveIds.Max();
        if (missing.Count > 0 || extra.Any(id => id <= maxSaved))
        {
            Plugin.L.LogWarning($"Group check failed: save has [{string.Join(",", saveIds.OrderBy(i => i))}], " +
                                $"FM shows [{string.Join(",", inGame.OrderBy(i => i))}]");
            return $"Your groups in FM don't match {plan.Save ?? "the save"} ({saveIds.Count} groups there, " +
                   $"{inGame.Count} in FM now). Save your game (FM menu > Save Game), then click Work out again. " +
                   "Nothing was changed.";
        }
        Plugin.L.LogInfo($"Team check (not enforced yet): save team {plan.TeamId}, FM team {GameState.TeamId}");

        var kept = plan.Groups.Where(g => g.Keep && g.Slot is int s && inGame.Contains(s)).ToList();
        var keptIds = kept.Select(g => g.Slot.Value).ToHashSet();
        var changed = plan.Groups.Except(kept).ToList();
        if (changed.Count == 0)
            return "All of these groups are already set up in your game. Nothing to change.";

        var spare = inGame.Where(id => !keptIds.Contains(id)).OrderBy(id => id).ToList();
        var toAdd = System.Math.Max(0, changed.Count - spare.Count);
        List<(uint Key, int Value)> training = null;
        if (toAdd > 0)
        {
            training = GameState.TeamTraining();
            if (training == null)
                return $"The plan needs {toAdd} more group{(toAdd == 1 ? "" : "s")}. Click FM's \"Create New Mentoring " +
                       $"Group\" {(toAdd == 1 ? "once" : toAdd + " times")}, then press Assign again.";
        }

        var a = new Applier();
        var targets = spare.ToList(); // grows as added groups appear
        for (var i = 0; i < toAdd; i++)
        {
            HashSet<int> before = null;
            a.Step("Adding a group", () =>
            {
                before = GameState.GroupIds.ToHashSet();
                Send(InteropEventIDs.EventFmxAddMentoringGroup, new TeamTrainingReference(Ids(training)), TypedValue.Null);
                return true;
            });
            a.Step("Waiting for FM to show the new group", () =>
            {
                var fresh = GameState.GroupIds.Where(id => !before.Contains(id) && !targets.Contains(id)).ToList();
                if (fresh.Count == 0) return false;
                targets.Add(fresh.Min());
                return true;
            });
        }

        // Empty the groups we're about to change first, so no player is ever in two groups.
        // (Emptying keeps the group, at 0/3.)
        foreach (var id in spare)
            a.Step($"Emptying group {id}", () =>
            {
                Edit(id, new int[0]);
                return true;
            });

        for (var j = 0; j < changed.Count; j++)
        {
            var index = j;
            var uids = changed[j].Members.Select(m => m.Uid).ToArray();
            var names = string.Join(", ", changed[j].Members.Select(m => m.Name));
            a.Step($"Setting up: {names}", () =>
            {
                Edit(targets[index], uids);
                return true;
            });
        }

        var leftEmpty = spare.Count - System.Math.Min(spare.Count, changed.Count);
        a.Summary = $"Set up {changed.Count} group{(changed.Count == 1 ? "" : "s")}" +
                    (kept.Count > 0 ? $" and left {kept.Count} that were already right" : "") + "." +
                    (leftEmpty > 0
                        ? $" {leftEmpty} group{(leftEmpty == 1 ? " is" : "s are")} now empty; delete {(leftEmpty == 1 ? "it" : "them")} in FM if you like."
                        : "") +
                    " Click another tab and back to Mentoring to see the changes.";

        Plugin.L.LogInfo($"Applying plan from {plan.Save}: {changed.Count} to set, {kept.Count} kept, {toAdd} to add, " +
                         $"spare groups {string.Join(",", spare)}");
        Current = a;
        return null;
    }

    private void Step(string what, Func<bool> run) => _steps.Enqueue((what, run));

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
        var (what, run) = _steps.Peek();
        Status = what;
        try
        {
            if (!run())
            {
                _waited += FramesBetweenSteps;
                if (_waited > MaxWaitFrames) throw new System.TimeoutException("FM didn't respond");
                return;
            }
            _steps.Dequeue();
            _waited = 0;
        }
        catch (Exception e)
        {
            Failed = Finished = true;
            Status = $"Stopped at \"{what}\": {e.Message}. Check your groups in FM before saving.";
            Plugin.L.LogError($"Step '{what}' failed: {e}");
        }
    }

    private static void Edit(int groupId, IReadOnlyCollection<int> uids)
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
        // FM's own "Done" sends the edit and then the group name (empty = unchanged) straight
        // after; the edit only sticks with both. FM sends no refresh after this.
        var group = GroupRef(groupId);
        Send(InteropEventIDs.EventFmxEditMentoringGroup, group, Wrap(players));
        Send(InteropEventIDs.EventFmxEditMentoringGroupName, group, TypedValue.Create(""));
    }

    private static MentoringGroupReference GroupRef(int groupId) =>
        new(Ids(GameState.GroupTemplate.Select(p => p.Key == GameState.KeyGroupIndex ? (p.Key, groupId) : p).ToList()));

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
