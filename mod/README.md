# In-game mod (BepInEx)

Sets up the recommended mentoring groups inside FM27 with one click.

1. Save your game (Ctrl+S).
2. Open **Training → Mentoring** and press **F9** (or click the *Mentoring Optimizer*
   tab in the bottom-right corner).
3. Click **Work out groups**. The bundled engine reads your latest save in the background.
4. Check the groups it suggests, then click **Assign these groups**.

The mod sends the same events FM's own Mentoring screen sends when you edit a group by
hand. Groups the plan keeps are left untouched. It doesn't read or change your save file
directly, and it only acts when you press the button. Test on a copy of your save first.

## Building

Needs the .NET SDK and BepInEx 6 (IL2CPP, build 793 or newer) installed in FM27, with
FM27 started once so BepInEx has generated `BepInEx\interop`. The project compiles against
those generated assemblies on your PC; nothing from Sports Interactive is in this repository.

```powershell
powershell -ExecutionPolicy Bypass -File mod\build.ps1
# FM27 somewhere else:
powershell -ExecutionPolicy Bypass -File mod\build.ps1 -FMDir "D:\Games\Football Manager 27"
```

This builds the mod and the engine (the optimizer packaged without a window, with
PyInstaller) and installs both to `BepInEx\plugins\FMMentoringOptimizer`. It logs mentoring events to
`BepInEx\mentoring-optimizer.log`, which is useful when reporting a problem.
