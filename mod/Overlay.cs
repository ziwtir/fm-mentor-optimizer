using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using Il2CppInterop.Runtime.Attributes;
using UnityEngine;
using UnityEngine.InputSystem;

namespace FMMentoringMod;

/// <summary>
/// The in-game panel. F9 opens it anywhere; on the Mentoring screen a small tab also appears.
/// "Work out groups" reads your latest save with the bundled engine; "Assign these groups"
/// sets them up. Drawn with Unity's IMGUI so it sits on top of FM without touching its UI.
/// </summary>
public class Overlay : MonoBehaviour
{
    private const float BaseHeight = 1080f;
    private const float PanelWidth = 480f;
    private static readonly TimeSpan OldSave = TimeSpan.FromMinutes(15);

    private bool _open;
    private bool _started;
    private bool _inputWarned;
    private string _message;
    private bool _messageIsError;
    private bool _planReady; // the engine has read a save in this session
    private Task<EngineResult> _engine;

    // FM's full-screen interface eats IMGUI's mouse events, so buttons are only drawn with
    // IMGUI and clicks are read straight from the mouse and matched against these rects.
    private readonly List<(Rect Rect, Action Act)> _hits = new();
    private readonly List<(Rect Rect, Action Act)> _drawing = new();
    private Vector2 _mouse; // in panel coordinates (1080p-scaled, y down)
    private float _scale = 1f;
    private bool _clickLogged;

    private static Texture2D _bg, _accent, _accentHover, _line, _ghostHover;
    private static GUIStyle _panel, _stripe, _rule, _title, _body, _small, _group, _ok, _error, _button, _ghost, _tab;
    private const int TitleSize = 17, BodySize = 15, SmallSize = 13;

    public Overlay(IntPtr ptr) : base(ptr)
    {
    }

    private void Update()
    {
        if (!_started)
        {
            _started = true;
            Plugin.L.LogInfo(Engine.Installed ? "Panel ready (F9)." : $"Panel ready (F9). Engine missing: {Engine.ExePath}");
        }
        try
        {
            var keyboard = Keyboard.current;
            if (keyboard != null && keyboard.f9Key.wasPressedThisFrame) Toggle();
        }
        catch (Exception e)
        {
            if (!_inputWarned)
            {
                _inputWarned = true;
                Plugin.L.LogError($"Keyboard input unavailable: {e.Message}");
            }
        }

        try
        {
            var mouse = Mouse.current;
            if (mouse != null)
            {
                var pos = mouse.position.ReadValue();
                _mouse = new Vector2(pos.x / _scale, (Screen.height - pos.y) / _scale);
                if (mouse.leftButton.wasPressedThisFrame) Click();
            }
        }
        catch (Exception e)
        {
            if (!_inputWarned)
            {
                _inputWarned = true;
                Plugin.L.LogError($"Mouse input unavailable: {e.Message}");
            }
        }

        if (_engine is { IsCompleted: true })
        {
            var result = _engine.Result;
            _engine = null;
            _planReady = result.Ok;
            _message = result.Ok ? null : result.Error;
            _messageIsError = !result.Ok;
        }
        Applier.Current?.Tick();
    }

    private void Click()
    {
        foreach (var (rect, act) in _hits)
        {
            if (!rect.Contains(_mouse)) continue;
            if (!_clickLogged)
            {
                _clickLogged = true;
                Plugin.L.LogInfo("Panel buttons respond to clicks.");
            }
            act();
            return;
        }
    }

    /// <summary>Draws a button and registers where it is; Update handles the click.</summary>
    [HideFromIl2Cpp]
    private void Button(Rect rect, string label, GUIStyle style, Action act, bool enabled = true)
    {
        var hover = enabled && rect.Contains(_mouse);
        var old = GUI.color;
        if (!enabled) GUI.color = new Color(1f, 1f, 1f, 0.45f);
        var bg = style.normal.background;
        if (hover) style.normal.background = style.hover.background;
        GUI.Box(rect, label, style);
        style.normal.background = bg;
        GUI.color = old;
        if (enabled) _drawing.Add((rect, act));
    }

    private void Toggle()
    {
        _open = !_open;
        if (_open && Applier.Current is { Finished: true }) Applier.Current = null;
    }

    private void WorkOut()
    {
        Plugin.L.LogInfo($"Work out groups clicked (career: {GameState.LoadedSave ?? "unknown"}).");
        if (!Engine.Installed)
        {
            _message = "The mod's engine is missing. Reinstall the mod.";
            _messageIsError = true;
            return;
        }
        if (GameState.LoadedSave == null)
        {
            _message = "The mod didn't see which career you loaded. Load it again from FM's Load Game screen, " +
                       "then try again.";
            _messageIsError = true;
            Plugin.L.LogInfo("Not working out: loaded save unknown.");
            return;
        }
        Applier.Current = null;
        _message = null;
        _planReady = false;
        long? savedAfter = null;
        if (GameState.SavedAt is DateTime saved && (GameState.LoadedAt is not DateTime loaded || saved >= loaded))
            savedAfter = new DateTimeOffset(saved).ToUnixTimeSeconds();
        _engine = Engine.Run(GameState.LoadedSave, savedAfter);
    }

    [HideFromIl2Cpp]
    private void Assign(PlanFile plan)
    {
        Plugin.L.LogInfo("Assign these groups clicked.");
        Applier.Current = null;
        var why = Applier.TryStart(plan);
        if (why != null) Plugin.L.LogInfo($"Not assigning: {why}");
        _message = why;
        _messageIsError = why != null && !why.StartsWith("All of these");
    }

    private void OnGUI()
    {
        try
        {
            EnsureStyles();
            var repaint = Event.current.type == EventType.Repaint;
            if (repaint) _drawing.Clear();
            var scale = Screen.height / BaseHeight;
            _scale = scale;
            GUI.matrix = Matrix4x4.TRS(Vector3.zero, Quaternion.identity, new Vector3(scale, scale, 1));
            var width = Screen.width / scale;

            if (_open) DrawPanel(width);
            else if (GameState.OnMentoringScreen && DateTime.UtcNow - GameState.LastMentoringScreen < TimeSpan.FromMinutes(3))
                DrawTab(width);
            if (repaint)
            {
                _hits.Clear();
                _hits.AddRange(_drawing);
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"Panel error: {e}");
            _open = false;
        }
    }

    private void DrawTab(float width)
    {
        Button(new Rect(width - 250, BaseHeight - 64, 226, 34), "Mentoring Optimizer  (F9)", _tab, Toggle);
    }

    private void DrawPanel(float width)
    {
        const float pad = 18f;
        var inner = PanelWidth - 2 * pad;
        var working = _engine != null;
        var applier = Applier.Current;
        var applying = applier is { Finished: false };
        PlanFile plan = null;
        string readError = null;
        if (_planReady) plan = PlanFile.Load(out readError);

        string heading, detail;
        var groupsText = new StringBuilder();
        if (working)
        {
            heading = $"Reading {GameState.LoadedSave ?? "your save"}...";
            detail = "This takes a few seconds (longer if FM is still saving). You can keep playing.";
        }
        else if (plan == null)
        {
            heading = "Set up the best mentoring groups";
            detail = (GameState.LoadedSave != null ? $"Career: {GameState.LoadedSave}. " : "") +
                     "The mod reads this career's save file to work out who should mentor whom. If you've changed " +
                     "anything since your last save, save first (FM menu > Save Game).";
        }
        else
        {
            heading = plan.Club ?? "Your squad";
            detail = Describe(plan);
            var n = 0;
            foreach (var g in plan.Groups)
            {
                n++;
                var names = string.Join(", ", g.Members.Select(m => m.Role == "mentor" ? m.Name + " (mentor)" : m.Name));
                groupsText.Append(n).Append(". ").Append(g.Keep ? "Already set up: " : "").Append(names).Append('\n');
            }
        }

        var status = readError ?? (applier != null ? applier.Status : _message);
        var statusIsError = readError != null || (applier?.Failed ?? _messageIsError);
        var groups = groupsText.ToString().TrimEnd();

        // FM's Unity strips GUIStyle.CalcHeight, so text height is estimated (generously).
        var titleH = TextHeight("Mentoring Optimizer", TitleSize, inner);
        var headH = TextHeight(heading, BodySize, inner);
        var detailH = TextHeight(detail, SmallSize, inner);
        var groupsH = groups.Length > 0 ? TextHeight(groups, SmallSize, inner) : 0;
        var statusH = string.IsNullOrEmpty(status) ? 0 : TextHeight(status, SmallSize, inner);
        var total = pad + titleH + 6 + headH + 2 + detailH + (groupsH > 0 ? 14 + groupsH : 0) +
                    (statusH > 0 ? 12 + statusH : 0) + 16 + 38 + pad;

        var panel = new Rect(width - PanelWidth - 24, BaseHeight - total - 24, PanelWidth, total);
        GUI.Box(panel, "", _panel);
        GUI.Box(new Rect(panel.x, panel.y, 4, panel.height), "", _stripe);

        var x = panel.x + pad;
        var y = panel.y + pad;
        GUI.Box(new Rect(x, y, inner, titleH), "Mentoring Optimizer", _title);
        Button(new Rect(panel.xMax - pad - 26, y, 26, 24), "x", _ghost, () => _open = false);
        y += titleH + 6;
        GUI.Box(new Rect(x, y, inner, headH), heading, _body);
        y += headH + 2;
        GUI.Box(new Rect(x, y, inner, detailH), detail, _small);
        y += detailH;
        if (groupsH > 0)
        {
            y += 14;
            GUI.Box(new Rect(x, y - 7, inner, 1), "", _rule);
            GUI.Box(new Rect(x, y, inner, groupsH), groups, _group);
            y += groupsH;
        }
        if (statusH > 0)
        {
            y += 12;
            GUI.Box(new Rect(x, y, inner, statusH), status, statusIsError ? _error : _ok);
            y += statusH;
        }
        y += 16;

        var enabled = !working && !applying;
        var assignedAlready = applier is { Finished: true, Failed: false }; // work out again before re-assigning
        if (plan == null)
        {
            Button(new Rect(x, y, 230, 38), working ? "Reading save..." : "Work out groups", _button, WorkOut, enabled);
        }
        else
        {
            var current = plan;
            Button(new Rect(x, y, 230, 38),
                applying ? "Setting up groups..." : assignedAlready ? "Done" : "Assign these groups", _button,
                () => Assign(current), enabled && !assignedAlready);
            Button(new Rect(x + 242, y, 150, 38), "Work out again", _ghost, WorkOut, enabled);
        }
    }

    private static string Describe(PlanFile plan)
    {
        var sb = new StringBuilder();
        sb.Append(plan.Groups.Count).Append(plan.Groups.Count == 1 ? " group" : " groups");
        if (!string.IsNullOrEmpty(plan.Save)) sb.Append(" from ").Append(plan.Save);
        if (plan.SavedAt != default)
        {
            var age = DateTime.UtcNow - plan.SavedAt;
            sb.Append(", saved ").Append(Ago(age)).Append('.');
            if (age > OldSave)
                sb.Append(" If your squad has changed since then, save again and click Work out again.");
        }
        else
        {
            sb.Append('.');
        }
        sb.Append(GameState.OnMentoringScreen
            ? $" FM shows {GameState.GroupCount} group{(GameState.GroupCount == 1 ? "" : "s")} now."
            : " Open Training > Mentoring before assigning.");
        return sb.ToString();
    }

    private static string Ago(TimeSpan age) =>
        age.TotalMinutes < 1 ? "just now"
        : age.TotalHours < 1 ? $"{(int)age.TotalMinutes} min ago"
        : age.TotalDays < 1 ? $"{(int)age.TotalHours} h ago"
        : $"{(int)age.TotalDays} days ago";

    private static void EnsureStyles()
    {
        if (_panel != null && _bg != null) return;

        _bg = Solid(new Color(0.08f, 0.085f, 0.1f, 0.97f));
        _accent = Solid(new Color(0.48f, 0.18f, 0.94f));
        _accentHover = Solid(new Color(0.56f, 0.28f, 0.98f));
        _line = Solid(new Color(1f, 1f, 1f, 0.08f));
        _ghostHover = Solid(new Color(1f, 1f, 1f, 0.16f));

        // Built from scratch: FM's Unity build strips GUIStyle's copy constructor.
        _panel = Fill(_bg);
        _stripe = Fill(_accent);
        _rule = Fill(_line);

        _title = Style(TitleSize, FontStyle.Bold, Color.white, TextAnchor.UpperLeft, true, 0, 0);
        _body = Style(BodySize, FontStyle.Bold, new Color(0.92f, 0.92f, 0.95f), TextAnchor.UpperLeft, true, 0, 0);
        _small = Style(SmallSize, FontStyle.Normal, new Color(0.75f, 0.77f, 0.82f), TextAnchor.UpperLeft, true, 0, 0);
        _group = Style(SmallSize, FontStyle.Normal, new Color(0.9f, 0.9f, 0.93f), TextAnchor.UpperLeft, true, 0, 0);
        _ok = Style(SmallSize, FontStyle.Normal, new Color(0.6f, 0.95f, 0.7f), TextAnchor.UpperLeft, true, 0, 0);
        _error = Style(SmallSize, FontStyle.Normal, new Color(1f, 0.58f, 0.52f), TextAnchor.UpperLeft, true, 0, 0);

        _button = Button(14, FontStyle.Bold, _accent, _accentHover, Color.white);
        _ghost = Button(13, FontStyle.Normal, _line, _ghostHover, new Color(0.9f, 0.9f, 0.93f));
        _tab = Button(13, FontStyle.Bold, _accent, _accentHover, Color.white);
    }

    private static GUIStyle Fill(Texture2D background)
    {
        var s = new GUIStyle();
        s.normal.background = background;
        return s;
    }

    /// <summary>Lines the text wraps to at this width, times line height. Errs on the tall side.</summary>
    private static float TextHeight(string text, int fontSize, float width)
    {
        if (string.IsNullOrEmpty(text)) return 0;
        var perLine = Math.Max(8, (int)(width / (fontSize * 0.56f)));
        var lines = 0;
        foreach (var paragraph in text.Split('\n'))
        {
            var used = 0;
            var count = 1;
            foreach (var word in paragraph.Split(' '))
            {
                if (used == 0) used = word.Length;
                else if (used + 1 + word.Length > perLine)
                {
                    count++;
                    used = word.Length;
                }
                else used += 1 + word.Length;
            }
            lines += count;
        }
        return lines * fontSize * 1.42f + 2;
    }

    private static GUIStyle Style(int size, FontStyle fontStyle, Color color, TextAnchor anchor, bool wrap, int padX, int padY)
    {
        var s = new GUIStyle();
        s.fontSize = size;
        s.fontStyle = fontStyle;
        s.alignment = anchor;
        s.wordWrap = wrap;
        s.richText = false;
        s.normal.textColor = color;
        var pad = s.padding;
        pad.left = padX;
        pad.right = padX;
        pad.top = padY;
        pad.bottom = padY;
        return s;
    }

    private static GUIStyle Button(int size, FontStyle fontStyle, Texture2D bg, Texture2D hover, Color text)
    {
        var s = Style(size, fontStyle, text, TextAnchor.MiddleCenter, false, 10, 6);
        s.normal.background = bg;
        s.hover.background = hover;
        s.active.background = hover;
        s.hover.textColor = Color.white;
        s.active.textColor = Color.white;
        return s;
    }

    private static Texture2D Solid(Color c)
    {
        var t = new Texture2D(1, 1) { hideFlags = HideFlags.HideAndDontSave };
        t.SetPixel(0, 0, c);
        t.Apply();
        return t;
    }
}
