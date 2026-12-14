// Subtitles: the backend's live captions and your own words, on a panel low in front of you. Protocol at the top of
// backend/.../captions.py; what is shown when: Subtitles.cs.
//
// Everything said stands here and only here. Each line starts with who said it: "Speaker A", "B", ... or their name,
// in their own colour, the same as on the tag above their head (SpeakerBubbles; the backend decides who it was from
// the voice, the mouths and the mic direction), or "You" (while you speak into the open mic, the backend transcribes
// it). Italic text is still changing; with translation the translation is the main text and the original stands
// small underneath.
// The panel stays where it is while you look around and glides after you once you look clearly elsewhere, like the
// video window when it stands in front of you: text fixed to the head is uncomfortable.
// Text in bubbles above the speaker's head was tried twice (git 130ee11, 33ff389): it showed only when the backend
// was sure where the speaker was, so some sentences stood up there and others down here.

using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using UnityEngine;

public class CaptionView : MonoBehaviour
{
    [Serializable] class TypeMsg { public string type; }
    [Serializable] class HelloMsg { public double t; }
    [Serializable]
    class CaptionMsg
    {
        public int id;
        public bool final;
        public string text, lang, translation, name;
        public int speaker;
        public double t_end;
        public SpeakerBubbles.At at;
        public bool translating;
    }
    [Serializable] class MeMsg { public string text; }
    [Serializable] class FaceMsg { public float cx; }
    [Serializable] class FacesMsg { public FaceMsg[] people; }

    const float Distance = 2f, PitchDeg = 35f, AboveMenuDeg = 6f;    // below eye height, over the lower part of the video
    const float GlideAwayDeg = 25f, GlideAfterS = 0.5f, GlideS = 0.25f;
    const int RowChars = 56, MaxRows = 2;          // per line, keeping the end: that is what is being said now
    const float Pad = 0.04f, TextScale = 0.6f, MinWidth = 0.6f;
    const float FadeS = 0.3f;
    const string YouColor = "#ffffff";

    public RoomSound room;
    public RobotControl control;
    public VideoWindow view;
    public Transform head;
    public Material textMaterial, panelMaterial;
    public QuickMenu menu;
    public NotesPanel notes;
    public SpeakerBubbles bubbles;
    /// <summary>Not shown (Curtain).</summary>
    public bool Hidden;

    readonly Subtitles subs = new Subtitles();
    Font font;
    Material text, panel;
    Transform root, panelT;
    TextMesh mesh;
    MeshRenderer meshRenderer;
    string shownText;
    double clockOffsetS;
    float frontYaw, awaySince = -1f, alpha;
    bool glide, haveFront;
    int faces = -1;   // faces the backend sees in the robot camera now; -1 = no word from it yet

    public string Status { get; private set; } = "";

    void Awake()
    {
        font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
        text = new Material(textMaterial) { renderQueue = 3013 };
        UpdateAtlas(font);
        Font.textureRebuilt += UpdateAtlas;

        root = new GameObject("Subtitles").transform;
        root.SetParent(view.transform.parent, false);
        var quad = GameObject.CreatePrimitive(PrimitiveType.Quad);
        quad.name = "Panel";
        Destroy(quad.GetComponent<Collider>());
        panelT = quad.transform;
        panelT.SetParent(root, false);
        panel = new Material(panelMaterial) { renderQueue = 3012 };
        quad.GetComponent<Renderer>().sharedMaterial = panel;
        var t = new GameObject("Text");
        t.transform.SetParent(root, false);
        t.transform.localScale = Vector3.one * TextScale;
        mesh = t.AddComponent<TextMesh>();
        mesh.font = font;
        mesh.fontSize = 64;
        mesh.characterSize = 0.01f;
        mesh.anchor = TextAnchor.LowerCenter;
        mesh.alignment = TextAlignment.Left;
        mesh.richText = true;
        meshRenderer = t.GetComponent<MeshRenderer>();
        meshRenderer.sharedMaterial = text;
        root.gameObject.SetActive(false);
    }

    void OnDestroy() => Font.textureRebuilt -= UpdateAtlas;

    void UpdateAtlas(Font f)
    {
        if (f == font) text.mainTexture = font.material.mainTexture;
    }

    static double WallS() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000.0;

    void Update()
    {
        double now = Time.unscaledTimeAsDouble;
        var backend = room.Backend;
        if (backend != null)
            while (backend.TryGetMessage(out var json)) Handle(json, now);
        subs.Mic(control.Speaking, now);

        var lines = subs.Shown(now);
        var body = Compose(lines);
        if (body != shownText) Redraw(body);
        alpha = Mathf.MoveTowards(alpha, lines.Count > 0 ? 1 : 0, Time.unscaledDeltaTime / FadeS);
        root.gameObject.SetActive(alpha > 0 && !Hidden);
        panel.color = new Color(Ui.Glass.r, Ui.Glass.g, Ui.Glass.b, Ui.Glass.a * alpha);
        panel.SetColor("_Border", new Color(1, 1, 1, Ui.Edge.a * alpha));
        panel.SetFloat("_BorderW", Ui.EdgeW);
        meshRenderer.enabled = alpha > 0.5f;
        Place();
        Status = backend == null ? "" : $"subtitles {lines.Count(l => !l.Live)}  faces {(faces < 0 ? "?" : faces.ToString())}  {bubbles?.Status}";
    }

    /// <summary>A message from the backend that the subtitles do not use, with its type (the poster study's answers,
    /// StudyGame). Only one reader may take the backend's queue: this one.</summary>
    public static event Action<string, string> Other;

    void Handle(string json, double now)
    {
        var type = JsonUtility.FromJson<TypeMsg>(json).type;
        switch (type)
        {
            case "hello":
                clockOffsetS = WallS() - JsonUtility.FromJson<HelloMsg>(json).t;
                break;
            case "faces":   // only counted, for the status line
                faces = JsonUtility.FromJson<FacesMsg>(json).people?.Length ?? 0;
                break;
            case "people":   // who is where: the tags above the heads, and names for the lines on show
                var people = JsonUtility.FromJson<SpeakerBubbles.PeopleMsg>(json);
                foreach (var p in people.people ?? Array.Empty<SpeakerBubbles.PersonMsg>())
                    if (!string.IsNullOrEmpty(p.name)) subs.Named(p.id, p.name);
                if (bubbles != null) bubbles.People(people, now);
                break;
            case "caption":
                var c = JsonUtility.FromJson<CaptionMsg>(json);
                if (c.final && c.t_end < WallS() - clockOffsetS - Subtitles.FinalS) return;   // replayed history
                int? speaker = json.Contains("\"speaker\": ") && !json.Contains("\"speaker\": null") ? c.speaker : (int?)null;
                subs.Caption(c.id, c.final, c.text, c.translation, c.lang, speaker, now, c.translating, c.name);
                Debug.Log($"[captions] {(c.final ? "final" : "partial")} #{c.id} speaker {speaker?.ToString() ?? "?"} {c.lang}: {c.text}");
                break;
            case "me":
                var m = JsonUtility.FromJson<MeMsg>(json);
                subs.Me(m.text, now);
                Debug.Log($"[captions] you: {m.text}");
                // with Translate me, also what Reachy said for you
                if (menu != null && menu.Translate) menu.ShowMe(JsonUtility.FromJson<QuickMenu.MeMsg>(json));
                break;
            case "summary":   // meeting notes; the latest also comes right after hello
                if (notes != null) notes.Show(JsonUtility.FromJson<NotesPanel.SummaryMsg>(json));
                break;
            default:
                Other?.Invoke(type, json);
                break;
        }
    }

    /// <summary>Word wrap; keeps the end, that is what is being said now.</summary>
    internal static List<string> Wrap(string s, int width, int maxLines)
    {
        var lines = new List<string>();
        var line = new StringBuilder();
        foreach (var word in s.Split(' ', StringSplitOptions.RemoveEmptyEntries))
        {
            if (line.Length > 0 && line.Length + 1 + word.Length > width) { lines.Add(line.ToString()); line.Clear(); }
            if (line.Length > 0) line.Append(' ');
            line.Append(word);
        }
        if (line.Length > 0) lines.Add(line.ToString());
        return lines.Skip(Math.Max(0, lines.Count - maxLines)).ToList();
    }

    internal static string Escape(string s) => s.Replace('<', '‹').Replace('>', '›');

    static string Who(SubtitleLine l, out string color)
    {
        color = l.You ? YouColor : SpeakerLabel.Color(l.Speaker);
        return l.You ? "You" : Escape(SpeakerLabel.Name(l.Speaker, l.Name));
    }

    static string Compose(List<SubtitleLine> lines)
    {
        var body = new StringBuilder();
        foreach (var l in lines)
        {
            if (body.Length > 0) body.Append('\n');
            var who = Who(l, out var color);
            var name = who.Length > 0 ? $"<color={color}><b>{who}</b></color>  " : "";
            if (l.Live) { body.Append($"{name}<color=#9ca3af>● …</color>"); continue; }
            if (l.Waiting) { body.Append(name + Ui.Dots()); continue; }
            var rows = Wrap(Escape(l.Text), RowChars - who.Length - 2, MaxRows);   // the name takes room in the first row
            var textColor = l.Final ? "#ffffff" : "#d1d5db";
            body.Append(name);
            body.Append(string.Join("\n", rows.Select(row =>
                l.Final ? $"<color={textColor}>{row}</color>" : $"<color={textColor}><i>{row}</i></color>")));
            if (l.Original != null)
                foreach (var row in Wrap(Escape(l.Original), RowChars * 3 / 2, 1))
                    body.Append($"\n<size=40><color=#9ca3af>{row}</color></size>");
        }
        return body.ToString();
    }

    void Redraw(string body)
    {
        shownText = body;
        mesh.text = body;
        var size = meshRenderer.localBounds.size * TextScale;
        float w = Mathf.Max(MinWidth, size.x + 2 * Pad), h = size.y + 2 * Pad;
        panelT.localScale = new Vector3(w, h, 1);
        panelT.localPosition = new Vector3(0, h / 2, 0);
        panel.SetVector("_Rect", new Vector4(w, h, 0.06f, 0));
        mesh.transform.localPosition = new Vector3(0, Pad, -0.002f);
    }

    /// <summary>Below your gaze, yaw only; glides after you once you look away for a moment (VideoWindow.Front).</summary>
    void Place()
    {
        if (menu != null)
        {
            root.localRotation = Quaternion.Euler(menu.Pitch - AboveMenuDeg, menu.Heading, 0);
            root.localPosition = head.localPosition + root.localRotation * new Vector3(0, 0, Distance);
            return;
        }
        float yaw = head.localEulerAngles.y;
        if (!haveFront) { frontYaw = yaw; haveFront = true; }
        float diff = Mathf.DeltaAngle(frontYaw, yaw);
        if (Mathf.Abs(diff) > GlideAwayDeg)
        {
            if (awaySince < 0) awaySince = Time.unscaledTime;
            if (Time.unscaledTime - awaySince > GlideAfterS) glide = true;
        }
        else
        {
            awaySince = -1f;
            if (Mathf.Abs(diff) < 2f) glide = false;
        }
        if (glide) frontYaw += diff * (1 - Mathf.Exp(-Time.unscaledDeltaTime / GlideS));
        root.localRotation = Quaternion.Euler(PitchDeg, frontYaw, 0);
        root.localPosition = head.localPosition + root.localRotation * new Vector3(0, 0, Distance);
    }
}
