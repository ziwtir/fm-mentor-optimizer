using System;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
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

    private static Texture2D _bg, _accent, _accentHover, _line, _ghostHover;
    private static GUIStyle _panel, _title, _body, _small, _group, _button, _ghost, _tab;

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

    private void Toggle()
    {
        _open = !_open;
        if (_open && Applier.Current is { Finished: true }) Applier.Current = null;
    }

    private void WorkOut()
    {
        if (!Engine.Installed)
        {
            _message = "The mod's engine is missing. Reinstall the mod.";
            _messageIsError = true;
            return;
        }
        Applier.Current = null;
        _message = null;
        _planReady = false;
        _engine = Engine.Run();
    }

    private void Assign(PlanFile plan)
    {
        Applier.Current = null;
        var why = Applier.TryStart(plan);
        _message = why;
        _messageIsError = why != null && !why.StartsWith("All of these");
    }

    private void OnGUI()
    {
        try
        {
            EnsureStyles();
            var scale = Screen.height / BaseHeight;
            GUI.matrix = Matrix4x4.TRS(Vector3.zero, Quaternion.identity, new Vector3(scale, scale, 1));
            var width = Screen.width / scale;

            if (_open) DrawPanel(width);
            else if (GameState.OnMentoringScreen && DateTime.UtcNow - GameState.LastMentoringScreen < TimeSpan.FromMinutes(3))
                DrawTab(width);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"Panel error: {e}");
            _open = false;
        }
    }

    private void DrawTab(float width)
    {
        if (GUI.Button(new Rect(width - 250, BaseHeight - 64, 226, 34), "Mentoring Optimizer  (F9)", _tab)) Toggle();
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
            heading = "Reading your latest save...";
            detail = "This takes a few seconds. You can keep playing.";
        }
        else if (plan == null)
        {
            heading = "Set up the best mentoring groups";
            detail = "Save your game first (Ctrl+S). The mod reads your latest save to work out who should mentor whom, " +
                     "then sets the groups up for you.";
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

        var titleH = _title.CalcHeight(new GUIContent("Mentoring Optimizer"), inner);
        var headH = _body.CalcHeight(new GUIContent(heading), inner);
        var detailH = _small.CalcHeight(new GUIContent(detail), inner);
        var groupsH = groups.Length > 0 ? _group.CalcHeight(new GUIContent(groups), inner) : 0;
        var statusH = string.IsNullOrEmpty(status) ? 0 : _small.CalcHeight(new GUIContent(status), inner);
        var total = pad + titleH + 6 + headH + 2 + detailH + (groupsH > 0 ? 14 + groupsH : 0) +
                    (statusH > 0 ? 12 + statusH : 0) + 16 + 38 + pad;

        var panel = new Rect(width - PanelWidth - 24, BaseHeight - total - 24, PanelWidth, total);
        GUI.Box(panel, GUIContent.none, _panel);
        GUI.DrawTexture(new Rect(panel.x, panel.y, 4, panel.height), _accent);

        var x = panel.x + pad;
        var y = panel.y + pad;
        GUI.Label(new Rect(x, y, inner, titleH), "Mentoring Optimizer", _title);
        if (GUI.Button(new Rect(panel.xMax - pad - 26, y, 26, 24), "x", _ghost)) _open = false;
        y += titleH + 6;
        GUI.Label(new Rect(x, y, inner, headH), heading, _body);
        y += headH + 2;
        GUI.Label(new Rect(x, y, inner, detailH), detail, _small);
        y += detailH;
        if (groupsH > 0)
        {
            y += 14;
            GUI.DrawTexture(new Rect(x, y - 7, inner, 1), _line);
            GUI.Label(new Rect(x, y, inner, groupsH), groups, _group);
            y += groupsH;
        }
        if (statusH > 0)
        {
            y += 12;
            var old = _small.normal.textColor;
            _small.normal.textColor = statusIsError ? new Color(1f, 0.58f, 0.52f) : new Color(0.6f, 0.95f, 0.7f);
            GUI.Label(new Rect(x, y, inner, statusH), status, _small);
            _small.normal.textColor = old;
            y += statusH;
        }
        y += 16;

        GUI.enabled = !working && !applying;
        if (plan == null)
        {
            if (GUI.Button(new Rect(x, y, 230, 38), working ? "Reading save..." : "Work out groups", _button)) WorkOut();
        }
        else
        {
            if (GUI.Button(new Rect(x, y, 230, 38), applying ? "Setting up groups..." : "Assign these groups", _button)) Assign(plan);
            if (GUI.Button(new Rect(x + 242, y, 150, 38), "Work out again", _ghost)) WorkOut();
        }
        GUI.enabled = true;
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

        _panel = new GUIStyle(GUI.skin.box);
        _panel.normal.background = _bg;

        _title = Text(17, FontStyle.Bold, Color.white);
        _body = Text(15, FontStyle.Bold, new Color(0.92f, 0.92f, 0.95f));
        _small = Text(13, FontStyle.Normal, new Color(0.75f, 0.77f, 0.82f));
        _group = Text(13, FontStyle.Normal, new Color(0.9f, 0.9f, 0.93f));

        _button = new GUIStyle(GUI.skin.button) { fontSize = 14, fontStyle = FontStyle.Bold };
        _button.normal.background = _accent;
        _button.hover.background = _accentHover;
        _button.active.background = _accentHover;
        _button.normal.textColor = Color.white;
        _button.hover.textColor = Color.white;
        _button.active.textColor = Color.white;

        _ghost = new GUIStyle(GUI.skin.button) { fontSize = 13 };
        _ghost.normal.background = _line;
        _ghost.hover.background = _ghostHover;
        _ghost.normal.textColor = new Color(0.9f, 0.9f, 0.93f);
        _ghost.hover.textColor = Color.white;

        _tab = new GUIStyle(_button) { fontSize = 13 };
    }

    private static GUIStyle Text(int size, FontStyle style, Color color)
    {
        var s = new GUIStyle(GUI.skin.label) { fontSize = size, fontStyle = style, wordWrap = true, richText = false };
        s.normal.textColor = color;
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
