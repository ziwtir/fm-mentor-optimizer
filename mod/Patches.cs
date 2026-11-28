using System;
using FM.GamePlugin;
using HarmonyLib;
using SI.Core;
using SI.Interop;

namespace FMMentoringMod;

// Every change the UI makes in the game goes through GameInteropSubsystem.
// This hook only reads the arguments; it never changes or blocks anything.
// It's how the mod learns the open career's ids, and what it logs to BepInEx\mentoring-optimizer.log.
// Only SendEvent is hooked: hooking the binding methods that take Key/DataKey structs
// by value crashed FM27 at startup (Il2CppInterop detours on blittable-struct params).

[HarmonyPatch(typeof(GameInteropSubsystem), nameof(GameInteropSubsystem.SendEvent))]
internal static class SendEventPatch
{
    private static void Prefix(GameInteropSubsystem __instance, uint eventID, InteropReference objectTo, TypedValue data)
    {
        try
        {
            GameState.Interop = __instance;
            GameState.Observe(eventID, objectTo);
            GameState.ObserveSaveAndLoad(eventID, data);
            Recorder.OnSendEvent(eventID, objectTo, data);
        }
        catch (Exception e)
        {
            Recorder.Error("SendEvent", e);
        }
    }
}
