using System;
using System.IO;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;

namespace FMMentoringMod;

[BepInPlugin(Guid, Name, Version)]
public class Plugin : BasePlugin
{
    public const string Guid = "ziwtir.fm-mentoring-optimizer";
    public const string Name = "FM Mentoring Optimizer";
    public const string Version = "0.2.1";

    internal static ManualLogSource L;

    public override void Load()
    {
        L = Log;
        Recorder.Open(Path.Combine(Paths.BepInExRootPath, "mentoring-optimizer.log"));

        var harmony = new Harmony(Guid);
        foreach (var patch in new[]
                 {
                     typeof(SendEventPatch),
                 })
        {
            try
            {
                harmony.CreateClassProcessor(patch).Patch();
                L.LogInfo($"Hooked {patch.Name}");
            }
            catch (Exception e)
            {
                L.LogError($"Could not hook {patch.Name}: {e}");
            }
        }

        AddComponent<Overlay>();
        L.LogInfo($"{Name} {Version} loaded. Press F9 in game to open the panel.");
    }
}
