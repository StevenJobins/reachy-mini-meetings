// The poster-session study in the headset (docs/study.md): the "Reachy challenge". Only there when switched on,
// otherwise the app is the meeting app as always:
//   adb shell am start -n ch.ethz.reachymeetings/com.unity3d.player.UnityPlayerGameActivity -e study on
// ("-e study off" switches back; remembered on the headset; "-e studylag 100" = an extra delay in ms, default 0).
// While the app runs, the laptop switches it on and off (DemoSwitch.cs, ./demo.sh challenge).
//
// A visitor looks at one Christmas ball after the other, as fast as they can; a ball counts once Reachy's measured
// head has stayed on it for a moment (Study.cs, PointingRound). Every round starts at the nutcracker (a plush toy).
// Two rounds of five balls (white, red, clear, silver, red with decoration): one with the normal
// world-locked view (the latency hiding of VideoWindow and the room panorama), one with the picture fixed in front of
// the eyes and no panorama; which comes first alternates per visitor. Every target Reachy gets can be held back by a
// fixed extra delay in both rounds (RobotControl.ExtraLagS, "-e studylag"), a stand-in for a remote connection; it is
// 0 since 2026-12-12: the Reachy 2 over Wi-Fi is late enough by itself.
// After each round: the Fast Motion Sickness Scale with big buttons, so each view has its own rating. After round 2
// also: which round felt more direct, VR experience. Whoever rates round 1 at StopOfferFms or more may leave it at
// that: the session goes to the laptop as incomplete (not on the leaderboard, the rating is kept). The result goes to the laptop ({"type": "study_result"}, backend .../study.py), which shows the
// leaderboard and a QR code for the visitor's phone, and is kept on the headset until the laptop confirms it.
// Setup (gear button on the start card): look at each ball until it sits in the ring that marks Reachy's camera
// centre, hold still, pinch its tile: the measured head pose is the ball's place.
// The meeting app's menu, notes and subtitles are hidden meanwhile, the mic is muted, and nodding / hand gestures do
// not move the antennas (they would hold the head still mid-task, RobotControl.StudyMode).
// The Christmas look of the whole study (xr-client/pages/xmas/xmas.css, the same colours): night-blue cards with the
// string of the nutcracker and the five balls along the top and a little snow, gold for what can be pressed, the balls drawn as
// Christmas balls with a cap. Nothing of it while a round runs except the ball to look at.

using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using UnityEngine;

[DefaultExecutionOrder(1100)]   // after the Curtain (1000): it hides what the study does not use, every frame
public class StudyGame : MonoBehaviour
{
    const string ModeKey = "study", LayoutKey = "study_layout", NumberKey = "study_n", LagKey = "study_lag_ms", PendingKey = "study_pending";
    const float DefaultLagMs = 0;
    const float Distance = 1.5f, FollowRate = 3f, Pad = 0.06f;
    const float CountdownS = 3f, ResultIdleS = 45f, RetryS = 5f, SteadyDeg = 1f, SteadyS = 0.5f, FreshS = 0.5f;
    const int StopOfferFms = 12;  // sickness after round 1 (0..20) from which the visitor is offered to stop
    const float ArrowDeg = 40f;   // the arrow shows the way while the ball is further than this from where you look
    const float HudUp = 0.34f, ArrowR = 0.3f;

    // the real balls of 2026-12-14 (Study.cs StudyLayout); "clear" is drawn see-through with a rim, "decorated" red
    // with gold bands, the nutcracker as a little figure (Ornament.Set). The colour is also the arrow's.
    static readonly Dictionary<string, Color> BallColour = new Dictionary<string, Color>
    {
        { "nutcracker", Hex(0xc8202e) }, { "white", Hex(0xeef2f8) }, { "red", Hex(0xd9363e) }, { "clear", Hex(0xcfe3f5) },
        { "silver", Hex(0xb4bcc8) }, { "decorated", Hex(0xb81f2b) },
    };
    static readonly Color Night = Hex(0x0c1424, 0.94f), Gold = Hex(0xf2c14e), GoldOver = Hex(0xf7d37a),
        GoldInk = Hex(0x1d1503), Frost = Hex(0xa3b3c9), Pine = Hex(0x2f9466), Cap = Hex(0xc9a24a), Thread = Hex(0xa3b3c9, 0.6f);
    const float GarlandH = 0.17f;   // the string of balls along the top of every card

    static Color Hex(int rgb, float a = 1) => new Color(((rgb >> 16) & 255) / 255f, ((rgb >> 8) & 255) / 255f, (rgb & 255) / 255f, a);

    /// <summary>A Christmas ball hanging from its pivot: a thread `drop` long (0 = none), the cap, the ball, a shine;
    /// or, for the nutcracker, a little figure (hat, face, beard, red coat).</summary>
    class Ornament
    {
        public readonly Transform Pivot;
        readonly Ui.Rect thread, cap, ball, shine;
        readonly Ui.Rect[] extra = new Ui.Rect[4];   // gold bands of the decorated ball, parts of the nutcracker

        public Ornament(Transform parent, Material panel, int queue, string name)
        {
            Pivot = new GameObject("Ornament " + name).transform;
            Pivot.SetParent(parent, false);
            thread = Ui.Quad(Pivot, "Thread", panel, queue);
            cap = Ui.Quad(Pivot, "Cap", panel, queue);
            ball = Ui.Quad(Pivot, "Ball", panel, queue);
            shine = Ui.Quad(Pivot, "Shine", panel, queue + 1);
            for (int i = 0; i < extra.Length; i++) extra[i] = Ui.Quad(Pivot, "Extra", panel, queue + 1);
        }

        /// <summary>d = the ball's diameter (m). The pivot is the top of the thread, or of the cap without one.
        /// `name` is a target of StudyLayout (or a colour name of BallColour).</summary>
        public void Set(float d, float drop, string name)
        {
            var colour = BallColour.TryGetValue(name, out var c) ? c : Color.white;
            float capH = d * 0.2f, cy = -drop - capH - d / 2 + d * 0.06f;
            thread.Show(drop > 0);
            if (drop > 0) thread.Set(Mathf.Max(0.002f, d * 0.035f), drop, 0.001f, new Vector3(0, -drop / 2, 0), Thread);
            foreach (var e in extra) e.Show(false);
            ball.Border(new Color(0, 0, 0, 0), 0);
            shine.T.localRotation = Quaternion.Euler(0, 0, 30);
            if (name == StudyLayout.Home)
            {
                // the nutcracker, standing in the ball's place: black hat with a gold band, face, white beard, red coat
                float top = -drop;
                cap.Set(d * 0.46f, d * 0.36f, d * 0.04f, new Vector3(0, top - d * 0.18f, -0.0005f), Hex(0x15171c));
                Part(0, d * 0.5f, d * 0.07f, d * 0.02f, new Vector3(0, top - d * 0.33f, -0.0012f), Cap);
                ball.Set(d * 0.38f, d * 0.34f, d * 0.08f, new Vector3(0, top - d * 0.53f, 0), Hex(0xf1c9a5));
                Part(1, d * 0.4f, d * 0.13f, d * 0.06f, new Vector3(0, top - d * 0.66f, -0.0012f), Hex(0xf4f4f4));
                Part(2, d * 0.62f, d * 0.5f, d * 0.08f, new Vector3(0, top - d * 0.95f, -0.0008f), colour);
                Part(3, d * 0.62f, d * 0.07f, d * 0.02f, new Vector3(0, top - d * 1.0f, -0.0012f), Cap);
                shine.Show(false);
                return;
            }
            cap.Set(d * 0.36f, capH, d * 0.04f, new Vector3(0, -drop - capH / 2, -0.0005f), Cap);
            if (name == "clear")
            {
                ball.Set(d, d, d / 2, new Vector3(0, cy, 0), new Color(colour.r, colour.g, colour.b, 0.22f));
                ball.Border(new Color(1, 1, 1, 0.8f), d * 0.05f);
            }
            else ball.Set(d, d, d / 2, new Vector3(0, cy, 0), colour);
            if (name == "decorated")
            {
                Part(0, d * 0.92f, d * 0.1f, d * 0.05f, new Vector3(0, cy, -0.0012f), Cap);
                Part(1, d * 0.78f, d * 0.04f, d * 0.02f, new Vector3(0, cy + d * 0.22f, -0.0012f), Cap);
                Part(2, d * 0.78f, d * 0.04f, d * 0.02f, new Vector3(0, cy - d * 0.22f, -0.0012f), Cap);
                Part(3, d * 0.14f, d * 0.14f, d * 0.07f, new Vector3(0, cy, -0.0014f), Hex(0xf7e3a1));
            }
            shine.Show(true);
            shine.Set(d * 0.28f, d * 0.16f, d * 0.08f, new Vector3(-d * 0.18f, cy + d * 0.2f, -0.001f), new Color(1, 1, 1, 0.55f));
        }

        void Part(int i, float w, float h, float r, Vector3 at, Color c)
        {
            extra[i].Show(true);
            extra[i].Set(w, h, r, at, c);
        }

        /// <summary>Where the pivot goes so the ball's middle is at `centre` (no thread).</summary>
        public static Vector3 PivotFor(Vector3 centre, float d) => centre + new Vector3(0, d * 0.2f + d / 2 - d * 0.06f, 0);

        public void Show(bool on) => Pivot.gameObject.SetActive(on);
    }
    static readonly Dictionary<string, string> BallDe = new Dictionary<string, string>
    {
        { "nutcracker", "Nussknacker" }, { "white", "weiss" }, { "red", "rot" }, { "clear", "durchsichtig" },
        { "silver", "silber" }, { "decorated", "rot verziert" },
    };
    static readonly Dictionary<string, string> BallEn = new Dictionary<string, string>
    {
        { "decorated", "red, decorated" },
    };

    public RobotControl control;
    public VideoWindow view;
    public RoomSound room;
    public RoomPanorama panorama;
    public QuickMenu menu;
    public NotesPanel notes;
    public CaptionView captions;
    public SpeakerBubbles bubbles;
    public SharePanel share;
    public Tutorial tutorial;
    public Renderer window;
    public Transform head;
    public Material textMaterial, panelMaterial;

    /// <summary>The study is switched on (adb -e study on, remembered): StudyGame is made at the start.</summary>
    public static bool On => PlayerPrefs.GetString(ModeKey, "off") == "on";

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Bootstrap()
    {
        var mode = RobotVideo.ReadIntentExtra("study");
        if (mode == "on" || mode == "off") PlayerPrefs.SetString(ModeKey, mode);
        if (float.TryParse(RobotVideo.ReadIntentExtra("studylag"), NumberStyles.Float, CultureInfo.InvariantCulture, out var lag))
            PlayerPrefs.SetFloat(LagKey, Mathf.Clamp(lag, 0, 1000));
        PlayerPrefs.Save();
        if (On) Create();
    }

    /// <summary>On or off while the app runs (DemoSwitch: asked for on the laptop), remembered like "-e study".</summary>
    public static void Switch(bool on)
    {
        PlayerPrefs.SetString(ModeKey, on ? "on" : "off");
        PlayerPrefs.Save();
        var running = FindFirstObjectByType<StudyGame>();
        if (on && running == null) Create();
        else if (!on && running != null) Destroy(running.gameObject);
    }

    static void Create()
    {
        var control = FindFirstObjectByType<RobotControl>();
        var curtain = FindFirstObjectByType<Curtain>();
        if (control == null || curtain == null) { Debug.LogWarning("[study] no RobotControl / Curtain in the scene"); return; }
        var go = new GameObject("Study");
        go.transform.SetParent(control.head.parent, false);
        var s = go.AddComponent<StudyGame>();
        s.control = control;
        s.head = control.head;
        s.view = FindFirstObjectByType<VideoWindow>();
        s.room = FindFirstObjectByType<RoomSound>();
        s.panorama = FindFirstObjectByType<RoomPanorama>();
        s.menu = FindFirstObjectByType<QuickMenu>();
        s.notes = FindFirstObjectByType<NotesPanel>();
        s.captions = FindFirstObjectByType<CaptionView>();
        s.bubbles = FindFirstObjectByType<SpeakerBubbles>();
        s.share = FindFirstObjectByType<SharePanel>();
        s.tutorial = FindFirstObjectByType<Tutorial>();
        s.window = s.view != null ? s.view.GetComponent<Renderer>() : null;
        s.textMaterial = curtain.textMaterial;
        s.panelMaterial = curtain.panelMaterial;
        control.study = s;
        Debug.Log("[study] on");
    }

    enum Phase { Idle, Setup, Intro, Home, Practice, Countdown, Round, Break, Question, Stop, Result }

    class Button
    {
        public Ui.Rect Back;
        public Ornament Swatch;
        public TextMesh Label;
        public Vector3 At;
        public float W, H;
        public Action Act;
        public bool Enabled;
        public bool Used;
    }

    readonly StudyRules rules = new StudyRules();
    StudyLayout layout;
    StudySession session;
    PointingRound round;
    Phase phase = Phase.Idle, afterHome;
    int roundNo;              // 0 = practice, 1, 2
    int question;
    bool worldLocked = true, panoramaOff, mutedHere;
    float phaseAt, shownAt, bothSince = -1f;
    int countdownShown;
    double lagMs;
    string note = "";
    float noteUntil;
    readonly List<double> delays = new List<double>(), fps = new List<double>();
    readonly System.Random random = new System.Random();
    string rankLine = "";

    // drawing
    Material text;
    Transform card, hud, centre;
    Ui.Rect cardBack;
    TextMesh title, body;
    readonly List<Button> buttons = new List<Button>();
    readonly Button[] hovered = new Button[2];
    readonly Ui.Cursor[] cursors = new Ui.Cursor[2];
    readonly List<Ui.Rect> pictures = new List<Ui.Rect>();
    readonly List<Ornament> garland = new List<Ornament>();
    readonly List<Ui.Rect> garlandString = new List<Ui.Rect>();
    readonly List<(Ui.Rect r, Vector2 p, float v, float size)> flakes = new List<(Ui.Rect, Vector2, float, float)>();
    Ornament cueBall, introBall;
    readonly List<TextMesh> pictureText = new List<TextMesh>();
    Ui.Rect ring, dot, flash;
    float snowTop, snowBottom;
    TextMesh cueText, arrow, big;
    float cardW, cardH, yaw, flashUntil;
    bool haveYaw;
    AudioSource audioOut;
    AudioClip ping, miss, tick, go, done;

    /// <summary>That hand points at a button of the study, or a round is running (then every pinch goes here and does
    /// nothing: no recentering or menus mid-task). RobotControl asks.</summary>
    public bool Hovered(bool right) =>
        hovered[right ? 1 : 0] != null || phase == Phase.Home || phase == Phase.Practice || phase == Phase.Countdown || phase == Phase.Round;

    public void Press(bool right)
    {
        var b = hovered[right ? 1 : 0];
        if (b == null || !b.Enabled) return;
        b.Act?.Invoke();
    }

    void Start()
    {
        layout = StudyLayout.Parse(PlayerPrefs.GetString(LayoutKey, ""));
        lagMs = PlayerPrefs.GetFloat(LagKey, DefaultLagMs);
        control.StudyMode = true;
        control.ExtraLagS = lagMs / 1000;
        if (!control.Muted) { control.ToggleMute(); mutedHere = true; }   // the hall must not hear the visitor through Reachy
        text = Ui.TextMaterial(textMaterial, 3043);   // above the card and its buttons, below the hand cursor (3050)
        BuildCard();
        BuildHud();
        BuildSounds();
        CaptionView.Other += FromLaptop;
        Debug.Log($"[study] layout {(layout.Complete ? "complete" : "incomplete")}: {layout.Serialize()}; extra delay {lagMs:0} ms; " +
                  $"{Pending().Count} result(s) waiting for the laptop");
        Go(Phase.Idle);
    }

    /// <summary>Switched off while the app runs: the meeting app as it was before the study.</summary>
    void OnDestroy()
    {
        CaptionView.Other -= FromLaptop;
        if (room != null) room.Hushed = false;
        if (control != null)
        {
            control.StudyMode = false;
            control.ExtraLagS = 0;
            control.study = null;
            if (mutedHere && control.Muted) control.ToggleMute();
        }
        if (view != null) view.HeadLocked = false;
        if (centre != null) Destroy(centre.gameObject);   // the setup's ring hangs on the video window, not on us
        if (panorama != null && panoramaOff && window != null && window.enabled)
            foreach (var r in panorama.GetComponentsInChildren<Renderer>(true)) r.enabled = true;
    }

    // ---------------------------------------------------------------- drawing blocks

    void BuildCard()
    {
        card = new GameObject("Study Card").transform;
        card.SetParent(transform, false);
        cardBack = Ui.Quad(card, "Back", panelMaterial, 3039);
        cardBack.Border(new Color(Frost.r, Frost.g, Frost.b, 0.18f));
        // the nutcracker and the five balls on a string along the top
        var names = StudyLayout.All.ToArray();
        for (int i = 0; i < names.Length; i++) garland.Add(new Ornament(card, panelMaterial, 3042, names[i]));
        for (int i = 0; i < 12; i++) garlandString.Add(Ui.Quad(card, "String", panelMaterial, 3040));
        var rng = new System.Random(5);
        for (int i = 0; i < 18; i++)
            flakes.Add((Ui.Quad(card, "Snow", panelMaterial, 3040), new Vector2((float)rng.NextDouble(), (float)rng.NextDouble()),
                0.015f + 0.02f * (float)rng.NextDouble(), 0.005f + 0.007f * (float)rng.NextDouble()));
        introBall = new Ornament(card, panelMaterial, 3042, "intro");
        title = Ui.Text(card, "Title", text, 76, 0.8f, TextAnchor.UpperCenter, FontStyle.Bold);
        body = Ui.Text(card, "Body", text, 54, 0.8f, TextAnchor.UpperCenter);
        body.color = Frost;
        for (int i = 0; i < 2; i++) cursors[i] = new Ui.Cursor(card, panelMaterial);
    }

    void BuildHud()
    {
        hud = new GameObject("Study HUD").transform;
        hud.SetParent(transform, false);
        // where you look: a ring with a dot, in the middle of the view
        ring = Ui.Quad(hud, "Ring", panelMaterial, 3046);
        ring.Set(0.05f, 0.05f, 0.025f, new Vector3(0, 0, Distance), new Color(1, 1, 1, 0));
        ring.Border(new Color(1, 1, 1, 0.85f), 0.006f);
        dot = Ui.Quad(hud, "Dot", panelMaterial, 3047);
        dot.Set(0.01f, 0.01f, 0.005f, new Vector3(0, 0, Distance - 0.001f), Color.white);
        // the ball to look at, above the middle
        cueBall = new Ornament(hud, panelMaterial, 3045, "cue");
        flash = Ui.Quad(hud, "Flash", panelMaterial, 3044);
        cueText = Ui.Text(hud, "CueText", text, 56, 0.8f, TextAnchor.MiddleLeft, FontStyle.Bold);
        cueText.transform.localPosition = new Vector3(0.09f, HudUp, Distance - 0.002f);
        arrow = Ui.Text(hud, "Arrow", text, 160, 0.8f, TextAnchor.MiddleCenter, FontStyle.Bold);
        arrow.text = "→";
        big = Ui.Text(hud, "Countdown", text, 220, 0.8f, TextAnchor.MiddleCenter, FontStyle.Bold);
        big.color = Gold;
        big.transform.localPosition = new Vector3(0, 0.12f, Distance - 0.002f);
        // Reachy's camera centre on the video (setup): the ring the ball must sit in
        if (view != null)
        {
            centre = new GameObject("Camera Centre").transform;
            centre.SetParent(view.transform, false);
            var r = Ui.Quad(centre, "Ring", panelMaterial, 3044);
            r.Set(0.16f, 0.16f, 0.08f, new Vector3(0, 0, 2.8f), new Color(1, 1, 1, 0));
            r.Border(Gold, 0.012f);
            Ui.Quad(centre, "Dot", panelMaterial, 3045).Set(0.02f, 0.02f, 0.01f, new Vector3(0, 0, 2.79f), Gold);
        }
    }

    void BuildSounds()
    {
        audioOut = gameObject.AddComponent<AudioSource>();
        audioOut.playOnAwake = false;
        audioOut.spatialBlend = 0;
        ping = Tone("ping", 0.45f, t => Env(t, 0.12f) * (0.6f * Sin(1046.5f, t) + 0.4f * Sin(1568f, t)));
        miss = Tone("miss", 0.35f, t => Env(t, 0.15f) * 0.7f * Sin(220f, t));
        tick = Tone("tick", 0.1f, t => Env(t, 0.03f) * 0.6f * Sin(660f, t));
        go = Tone("go", 0.3f, t => Env(t, 0.1f) * 0.7f * Sin(990f, t));
        done = Tone("done", 0.9f, t =>
        {
            float[] notes = { 523.3f, 659.3f, 784f, 1046.5f };
            int k = Mathf.Min(3, (int)(t / 0.12f));
            return Env(t - k * 0.12f, k == 3 ? 0.3f : 0.08f) * 0.6f * Sin(notes[k], t);
        });
    }

    static float Sin(float hz, float t) => Mathf.Sin(2 * Mathf.PI * hz * t);
    static float Env(float t, float decayS) => Mathf.Min(1, t / 0.005f) * Mathf.Exp(-t / decayS);

    static AudioClip Tone(string name, float seconds, Func<float, float> wave)
    {
        int rate = AudioSettings.outputSampleRate > 0 ? AudioSettings.outputSampleRate : 48000;
        int n = Mathf.CeilToInt(seconds * rate);
        var data = new float[n];
        for (int i = 0; i < n; i++) data[i] = wave((float)i / rate);
        var clip = AudioClip.Create(name, n, 1, rate, false);
        clip.SetData(data, 0);
        return clip;
    }

    void Play(AudioClip clip)
    {
        if (audioOut != null && clip != null) audioOut.PlayOneShot(clip);
    }

    // ---------------------------------------------------------------- cards

    static bool De => Ui.German;
    static string T(string de, string en) => De ? de : en;
    static string BallName(string name) => De ? (BallDe.TryGetValue(name, out var de) ? de : name) : BallEn.TryGetValue(name, out var en) ? en : name;

    void Clear()
    {
        foreach (var b in buttons) { b.Used = false; b.Back.Show(false); b.Swatch.Show(false); b.Label.gameObject.SetActive(false); }
        foreach (var p in pictures) p.Show(false);
        introBall.Show(false);
        foreach (var p in pictureText) p.gameObject.SetActive(false);
        hovered[0] = hovered[1] = null;
    }

    Button NewButton()
    {
        var b = buttons.FirstOrDefault(x => !x.Used);
        if (b == null)
        {
            b = new Button
            {
                Back = Ui.Quad(card, "Button", panelMaterial, 3041),
                Swatch = new Ornament(card, panelMaterial, 3042, "swatch"),
                Label = Ui.Text(card, "Label", text, 56, 0.8f, TextAnchor.MiddleCenter, FontStyle.Bold),
            };
            buttons.Add(b);
        }
        b.Used = true;
        return b;
    }

    /// <summary>A row of buttons, centred, at height y (card coordinates).</summary>
    void Row(float y, float w, float h, params (string label, Action act, bool enabled, string ball)[] items)
    {
        float gap = 0.03f, total = items.Length * w + (items.Length - 1) * gap;
        for (int i = 0; i < items.Length; i++)
        {
            var b = NewButton();
            b.W = w;
            b.H = h;
            b.At = new Vector3(-total / 2 + w / 2 + i * (w + gap), y, -0.002f);
            b.Act = items[i].act;
            b.Enabled = items[i].enabled;
            b.Label.text = items[i].label;
            b.Label.gameObject.SetActive(true);
            b.Back.Show(true);
            bool ball = items[i].ball != null && BallColour.ContainsKey(items[i].ball);
            b.Swatch.Show(ball);
            if (ball)
            {
                float d = h * 0.5f;
                b.Swatch.Set(d, 0, items[i].ball);
                b.Swatch.Pivot.localPosition = Ornament.PivotFor(b.At + new Vector3(-w / 2 + h * 0.42f, -h * 0.04f, -0.001f), d);
                b.Label.anchor = TextAnchor.MiddleLeft;
                b.Label.alignment = TextAlignment.Left;
                b.Label.transform.localPosition = b.At + new Vector3(-w / 2 + h * 0.75f, 0, -0.002f);
            }
            else
            {
                b.Label.anchor = TextAnchor.MiddleCenter;
                b.Label.alignment = TextAlignment.Center;
                b.Label.transform.localPosition = b.At + new Vector3(0, 0, -0.002f);
            }
            Paint(b, false);
        }
    }

    void Paint(Button b, bool over)
    {
        var fill = !b.Enabled ? new Color(1, 1, 1, 0.05f) : over ? GoldOver : Gold;
        b.Back.Set(b.W, b.H, Mathf.Min(b.H / 2, 0.05f), b.At, fill);
        b.Label.color = b.Enabled ? GoldInk : new Color(1, 1, 1, 0.35f);
    }

    /// <summary>Title and text at the top of the card; returns the height they take.</summary>
    float Head(string t, string b)
    {
        title.text = t;
        body.text = b;
        var ts = Ui.Size(title);
        var bs = string.IsNullOrEmpty(b) ? Vector3.zero : Ui.Size(body);
        cardW = Mathf.Max(0.9f, Mathf.Max(ts.x, bs.x) + 2 * Pad);
        title.transform.localPosition = new Vector3(0, -GarlandH, -0.002f);
        body.transform.localPosition = new Vector3(0, -GarlandH - ts.y - 0.03f, -0.002f);
        return GarlandH + ts.y + 0.03f + bs.y;
    }

    /// <summary>The card's background around what is on it, from `top` down to `bottom` (card coordinates).</summary>
    void Frame(float top, float bottom)
    {
        foreach (var b in buttons.Where(x => x.Used)) cardW = Mathf.Max(cardW, 2 * Mathf.Abs(b.At.x) + b.W + 2 * Pad);
        cardH = top - bottom + 2 * Pad;
        cardBack.Set(cardW, cardH, 0.06f, new Vector3(0, (top + bottom) / 2, 0), Night);
        LayGarland(top + Pad);
        snowTop = top + Pad;
        snowBottom = bottom - Pad;
    }

    Ui.Rect Picture(Vector3 at, float d, Color fill, Color? border = null)
    {
        var p = pictures.FirstOrDefault(x => !x.T.gameObject.activeSelf);
        if (p.T == null)
        {
            p = Ui.Quad(card, "Picture", panelMaterial, 3042);
            pictures.Add(p);
        }
        p.Show(true);
        p.Set(d, d, d / 2, at, fill);
        p.Border(border ?? new Color(0, 0, 0, 0), border != null ? 0.008f : 0);
        return p;
    }

    void PictureText(Vector3 at, string s, int size)
    {
        var t = pictureText.FirstOrDefault(x => !x.gameObject.activeSelf);
        if (t == null)
        {
            t = Ui.Text(card, "PictureText", text, size, 0.8f, TextAnchor.MiddleCenter, FontStyle.Bold);
            pictureText.Add(t);
        }
        t.fontSize = size;
        t.text = s;
        t.transform.localPosition = at;
        t.gameObject.SetActive(true);
    }

    // ---------------------------------------------------------------- phases

    void Go(Phase p)
    {
        Debug.Log($"[study] {p}{(session != null ? $" (session #{session.Number}, round {roundNo})" : "")}");
        phase = p;
        phaseAt = Time.unscaledTime;
        if (room != null) room.Hushed = p == Phase.Practice || p == Phase.Countdown || p == Phase.Round;
        Show();
    }

    /// <summary>The card of the current phase, drawn again (also to bring "ready" and notes up to date).</summary>
    void Show()
    {
        shownAt = Time.unscaledTime;
        Clear();
        switch (phase)
        {
            case Phase.Idle: IdleCard(); break;
            case Phase.Setup: SetupCard(); break;
            case Phase.Intro: IntroCard(); break;
            case Phase.Break: BreakCard(); break;
            case Phase.Question: QuestionCard(); break;
            case Phase.Stop: StopCard(); break;
            case Phase.Result: ResultCard(); break;
        }
    }

    bool Ready => control.IsFollowing && view != null && view.Measured.Count > 0;

    void IdleCard()
    {
        bool ready = layout.Complete && Ready;
        string why = !layout.Complete ? T("\n\n<color=#f59e0b>Zuerst die Kugeln einlernen: Setup.</color>", "\n\n<color=#f59e0b>Teach the balls first: Setup.</color>")
            : !Ready ? T("\n\n<color=#f59e0b>Reachy ist noch nicht bereit …</color>", "\n\n<color=#f59e0b>Reachy is not ready yet …</color>") : "";
        float y = -Head("Reachy Challenge",
            T("Steuere Reachy mit deinem Kopf.\nWie schnell findest du die Kugeln?", "Steer Reachy with your head.\nHow fast can you find the balls?") + why) - 0.1f;
        Row(y - 0.07f, 0.5f, 0.16f, (T("Start", "Start"), () => Go(Phase.Intro), ready, null));
        Row(y - 0.27f, 0.24f, 0.09f, ("Setup", () => Go(Phase.Setup), true, null));
        Frame(0.0f, y - 0.32f);
    }

    void SetupCard()
    {
        float y = -Head("Setup",
            T($"Schau zu einer Kugel, bis sie im goldenen Ring liegt, halte still und pinche ihr Feld.\nZusatz-Verzögerung {lagMs:0} ms · Zone {rules.ZoneDeg:0}° · {rules.DwellS:0.0} s halten · nächste Nummer #{PlayerPrefs.GetInt(NumberKey, 0) + 1}",
              $"Look at a ball until it sits in the golden ring, hold still and pinch its tile.\nExtra delay {lagMs:0} ms · zone {rules.ZoneDeg:0}° · hold {rules.DwellS:0.0} s · next number #{PlayerPrefs.GetInt(NumberKey, 0) + 1}")
            + (note != "" && Time.unscaledTime < noteUntil ? $"\n<color=#f59e0b>{note}</color>" : "")) - 0.08f;
        var names = StudyLayout.All.ToArray();
        string Label(string n) => layout.Has(n)
            ? $"{BallName(n)}  {layout.Get(n).Yaw.ToString("0", CultureInfo.InvariantCulture)}° / {layout.Get(n).Pitch.ToString("0", CultureInfo.InvariantCulture)}°"
            : $"{BallName(n)}  —";
        for (int row = 0; row < 3; row++)
        {
            var items = names.Skip(row * 3).Take(3).Select(n => (Label(n), (Action)(() => Teach(n)), true, n)).ToArray();
            if (items.Length > 0) Row(y - 0.06f - row * 0.15f, 0.44f, 0.12f, items);
        }
        Row(y - 0.55f, 0.3f, 0.1f, (T("Fertig", "Done"), () => Go(Phase.Idle), true, null));
        Frame(0.0f, y - 0.6f);
    }

    void Teach(string name)
    {
        var m = view.Measured;
        double now = DaemonClient.NowS();
        if (now - m.LastTime > FreshS || !m.TryAt(m.LastTime, out var a))
        {
            Say(T("Keine Pose von Reachy", "No pose from Reachy"));
        }
        else if (m.SpanDeg(now - SteadyS, now) > SteadyDeg)
        {
            Say(T("Halte still", "Hold still"));
        }
        else
        {
            layout.Set(name, a.Yaw, a.Pitch);
            PlayerPrefs.SetString(LayoutKey, layout.Serialize());
            PlayerPrefs.Save();
            Play(ping);
            Debug.Log($"[study] taught {name}: yaw {a.Yaw:0.0} pitch {a.Pitch:0.0}");
            Show();
            return;
        }
        Play(miss);
        Show();
    }

    void Say(string s)
    {
        note = s;
        noteUntil = Time.unscaledTime + 3f;
    }

    void IntroCard()
    {
        float y = -Head("Reachy Challenge",
            T($"Oben siehst du eine Kugel. Schau sie an und halte sie in der Mitte, bis es pingt.\nDann kommt die nächste. So schnell du kannst!\n\nZwei Runden, jede höchstens {RoundMaxS:0} Sekunden.\nAbbrechen: in der Runde beide Hände 1,5 s lang pinchen.",
              $"At the top you see a ball. Look at it and keep it in the middle until it pings.\nThen comes the next one. As fast as you can!\n\nTwo rounds, each {RoundMaxS:0} seconds at most.\nTo stop: in a round, pinch with both hands for 1.5 s.")) - 0.16f;
        // the task as a picture: where you look -> the ball -> ping
        Picture(new Vector3(-0.32f, y, -0.002f), 0.1f, new Color(1, 1, 1, 0), Color.white);
        Picture(new Vector3(-0.32f, y, -0.003f), 0.02f, Color.white);
        PictureText(new Vector3(-0.16f, y, -0.002f), "→", 110);
        introBall.Show(true);
        introBall.Set(0.12f, 0, "red");
        introBall.Pivot.localPosition = Ornament.PivotFor(new Vector3(0.0f, y, -0.002f), 0.12f);
        PictureText(new Vector3(0.16f, y, -0.002f), "→", 110);
        PictureText(new Vector3(0.33f, y, -0.002f), "ping!", 70);
        Row(y - 0.2f, 0.4f, 0.14f, (T("Los!", "Go!"), () => Begin(), true, null));
        Frame(0.0f, y - 0.27f);
    }

    void Begin()
    {
        int n = PlayerPrefs.GetInt(NumberKey, 0) + 1;
        PlayerPrefs.SetInt(NumberKey, n);
        PlayerPrefs.Save();
        string date = DateTime.Now.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        session = new StudySession
        {
            Id = StudySession.MakeId(date, n, random), Number = n, Date = date,
            Started = DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ss", CultureInfo.InvariantCulture),
            Device = SystemInfo.deviceModel, WorldLockedFirst = Counterbalance.WorldLockedFirst(n), LagMs = lagMs,
            Rules = rules, Targets = layout.Targets.ToList(),
        };
        rankLine = "";
        control.Recenter();   // where the visitor looks now is straight ahead
        roundNo = 0;
        SetView(session.WorldLockedFirst);
        Home(Phase.Practice);
        Debug.Log($"[study] session {session.Id}: {(session.WorldLockedFirst ? "world-locked" : "head-locked")} first");
    }

    /// <summary>Look at the nutcracker first; then `next`.</summary>
    void Home(Phase next)
    {
        afterHome = next;
        var home = layout.Get(StudyLayout.Home);
        round = new PointingRound(new[] { home }, home, rules);
        round.Begin(DaemonClient.NowS(), Robot(out _));
        Go(Phase.Home);
    }

    void BreakCard()
    {
        var r1 = session.Rounds[0].round;
        float y = -Head(T($"Runde 1: {r1.TotalS:0.0} s", $"Round 1: {r1.TotalS:0.0} s"),
            T("Gleich nochmal, mit den Kugeln in neuer Reihenfolge.\nSchlägst du dich selbst?", "Once more, the balls in a new order.\nCan you beat yourself?")) - 0.1f;
        Row(y - 0.07f, 0.45f, 0.14f, (T("Runde 2", "Round 2"), () => SecondRound(), true, null));
        Frame(0.0f, y - 0.14f);
    }

    void SecondRound()
    {
        roundNo = 2;
        SetView(!session.WorldLockedFirst);
        Home(Phase.Countdown);
    }

    /// <summary>The longest a round can take: every ball running into its timeout.</summary>
    double RoundMaxS => rules.TimeoutS * StudyLayout.Colours.Length;

    /// <summary>After round 1 with a high sickness rating: the visitor may leave it at that.</summary>
    void StopCard()
    {
        float y = -Head(T("Dir ist ziemlich übel.", "You feel quite sick."),
            T($"Du kannst hier aufhören oder die zweite Runde noch spielen.\nSie dauert höchstens {RoundMaxS:0} Sekunden.",
              $"You can stop here or still play the second round.\nIt takes {RoundMaxS:0} seconds at most.")) - 0.1f;
        Row(y - 0.07f, 0.36f, 0.14f,
            (T("Aufhören", "Stop here"), () => StopEarly(), true, null),
            (T("Runde 2", "Round 2"), () => SecondRound(), true, null));
        Frame(0, y - 0.14f);
    }

    void StopEarly()
    {
        Debug.Log($"[study] session {session.Id} stopped after round 1 (sickness {session.Fms[0]})");
        Save(session.Id, session.ToJson());   // incomplete: not on the leaderboard, the rating of round 1 is kept
        Play(tick);
        session = null;
        round = null;
        Go(Phase.Idle);
    }

    void QuestionCard()
    {
        float y;
        switch (question)
        {
            case 0:   // after each round, so each view has its own rating
                y = -Head(T("Ist dir gerade übel?", "Do you feel sick right now?"),
                    T("0 = gar nicht, 20 = sehr stark", "0 = not at all, 20 = very strongly")) - 0.1f;
                Row(y - 0.06f, 0.08f, 0.12f, Enumerable.Range(0, 11).Select(i =>
                {
                    int v = i * 2;
                    return (v.ToString(CultureInfo.InvariantCulture), (Action)(() => Answer(() => session.Fms[roundNo - 1] = v)), true, (string)null);
                }).ToArray());
                Frame(0, y - 0.12f);
                break;
            case 1:
                y = -Head(T("Welche Runde fühlte sich direkter an?", "Which round felt more direct?"),
                    T("Reachy folgte deinem Blick schneller und ruhiger.", "Reachy followed your gaze faster and more calmly.")) - 0.1f;
                Row(y - 0.07f, 0.36f, 0.14f,
                    (T("Runde 1", "Round 1"), () => Answer(() => session.Answers.DirectRound = 1), true, null),
                    (T("Runde 2", "Round 2"), () => Answer(() => session.Answers.DirectRound = 2), true, null));
                Frame(0, y - 0.14f);
                break;
            default:
                y = -Head(T("Wie oft hast du schon eine VR-Brille getragen?", "How often have you worn a VR headset?"), "") - 0.1f;
                Row(y - 0.07f, 0.34f, 0.14f,
                    (T("Noch nie", "Never"), () => Answer(() => session.Answers.VrExperience = "never"), true, null),
                    (T("Ein paar Mal", "A few times"), () => Answer(() => session.Answers.VrExperience = "sometimes"), true, null),
                    (T("Oft", "Often"), () => Answer(() => session.Answers.VrExperience = "often"), true, null));
                Frame(0, y - 0.14f);
                break;
        }
    }

    void Answer(Action set)
    {
        set();
        Play(tick);
        question++;
        if (roundNo == 1) Go(session.Fms[0] >= StopOfferFms ? Phase.Stop : Phase.Break);   // after round 1 only the sickness rating
        else if (question < 3) Go(Phase.Question);
        else Finish();
    }

    void Finish()
    {
        string json = session.ToJson();
        Save(session.Id, json);
        Play(done);
        Go(Phase.Result);
    }

    void ResultCard()
    {
        var r = session.Rounds;
        float y = -Head(T("Geschafft!", "Done!"),
            T($"Deine Zeit: <b>{session.TotalS:0.0} s</b>   (Runde 1: {r[0].round.TotalS:0.0} s · Runde 2: {r[1].round.TotalS:0.0} s)\nDeine Nummer: #{session.Number}{rankLine}\n\nNimm die Brille ab: dein Resultat und der QR-Code sind auf dem Bildschirm.",
              $"Your time: <b>{session.TotalS:0.0} s</b>   (round 1: {r[0].round.TotalS:0.0} s · round 2: {r[1].round.TotalS:0.0} s)\nYour number: #{session.Number}{rankLine}\n\nTake the headset off: your result and the QR code are on the screen.")) - 0.1f;
        Row(y - 0.07f, 0.34f, 0.13f, (T("Fertig", "Done"), () => { session = null; Go(Phase.Idle); }, true, null));
        Frame(0, y - 0.14f);
    }

    // ---------------------------------------------------------------- the rounds

    /// <summary>The newest measured head pose (its time on the local clock), or the last commanded one before any.</summary>
    RobotAngles Robot(out double poseS)
    {
        var m = view.Measured;
        poseS = m.LastTime;
        if (m.TryAt(poseS, out var a)) return a;
        poseS = double.NegativeInfinity;
        return default;
    }

    RobotAngles UserHead() => PoseMath.HeadsetToRobot(control.Frame.ToRelative(control.HeadRotation));

    void SetView(bool locked)
    {
        worldLocked = locked;
        if (view != null) view.HeadLocked = !locked;
        Debug.Log($"[study] view {(locked ? "world-locked + panorama" : "head-locked, no panorama")}");
    }

    void Run(double now)
    {
        var robot = Robot(out double poseS);
        var user = UserHead();
        string phaseName = phase.ToString().ToLowerInvariant();
        control.Commanded.TryAt(now, out var commanded);
        session?.Trace.Add(now, phaseName, roundNo, phase == Phase.Countdown ? "" : round?.Target.Name, worldLocked, user, commanded, poseS, robot);

        if (phase == Phase.Countdown)
        {
            float left = CountdownS - (Time.unscaledTime - phaseAt);
            int shown = Mathf.CeilToInt(left);
            if (shown != countdownShown) { countdownShown = shown; if (shown > 0) Play(tick); }
            if (left <= 0)
            {
                Play(go);
                round = new PointingRound(layout.Sequence(random), layout.Get(StudyLayout.Home), rules);
                round.Begin(now, robot);
                delays.Clear();
                fps.Clear();
                Go(Phase.Round);
            }
            return;
        }

        if (phase == Phase.Round)
        {
            delays.Add(control.video.VideoDelayS * 1000);
            if (Time.unscaledDeltaTime > 0) fps.Add(1 / Time.unscaledDeltaTime);
        }
        var e = round.Step(now, poseS, robot, user);
        if (e == PointingRound.Event.None) return;
        Play(e == PointingRound.Event.Hit ? ping : miss);
        flashUntil = Time.unscaledTime + 0.3f;
        if (!round.Done) return;

        switch (phase)
        {
            case Phase.Home:
                if (afterHome == Phase.Practice)
                {
                    round = new PointingRound(layout.PracticeTargets(), layout.Get(StudyLayout.Home), rules);
                    round.Begin(now, robot);
                    Go(Phase.Practice);
                }
                else
                {
                    if (roundNo == 0) roundNo = 1;
                    countdownShown = -1;
                    Go(Phase.Countdown);
                }
                break;
            case Phase.Practice:
                session.Practice = round;
                roundNo = 1;
                Home(Phase.Countdown);
                break;
            case Phase.Round:
                session.Rounds.Add((worldLocked, round, StudyMath.Median(delays), StudyMath.Median(fps)));
                Debug.Log($"[study] round {roundNo} ({(worldLocked ? "world" : "head")}): {round.TotalS:0.00} s, {round.Timeouts} timeouts");
                SetView(true);
                question = 0;
                Go(Phase.Question);
                break;
        }
    }

    // ---------------------------------------------------------------- every frame

    void LateUpdate()
    {
        // the meeting app's panels stay away (the Curtain sets them every frame before us)
        if (menu != null) menu.Hidden = true;
        if (notes != null) notes.Hidden = true;
        if (captions != null) captions.Hidden = true;
        if (bubbles != null) bubbles.Hidden = true;
        if (share != null) share.Hidden = true;
        // head-locked: no panorama either, it is latency hiding too
        if (panorama != null)
        {
            if (!worldLocked) { foreach (var r in panorama.GetComponentsInChildren<Renderer>(true)) r.enabled = false; panoramaOff = true; }
            else if (panoramaOff && window != null && window.enabled)
            {
                foreach (var r in panorama.GetComponentsInChildren<Renderer>(true)) r.enabled = true;
                panoramaOff = false;
            }
        }
        if (centre != null) centre.gameObject.SetActive(phase == Phase.Setup);

        // the tutorial, and the Curtain (Reachy waking up, the room scan: no picture) have the stage to themselves
        bool aside = tutorial != null && tutorial.Open || window != null && !window.enabled;
        bool running = phase == Phase.Home || phase == Phase.Practice || phase == Phase.Countdown || phase == Phase.Round;
        card.gameObject.SetActive(!aside && !running);
        hud.gameObject.SetActive(!aside && (running || phase == Phase.Setup));
        Resend();
        if (aside) { hovered[0] = hovered[1] = null; foreach (var c in cursors) c.Hide(); return; }

        double now = DaemonClient.NowS();
        if (running && round != null && session != null) Run(now);
        // keep "ready" and the setup's note up to date
        if ((phase == Phase.Idle || phase == Phase.Setup) && Time.unscaledTime - shownAt > 1f) Show();
        if (phase == Phase.Result && Time.unscaledTime - phaseAt > ResultIdleS) { session = null; Go(Phase.Idle); }
        // the operator's way out of a session (the visitor gave up): both hands pinched for 1.5 s
        if (running && control.LeftHeld && control.RightHeld)
        {
            if (bothSince < 0) bothSince = Time.unscaledTime;
            else if (Time.unscaledTime - bothSince > 1.5f)
            {
                Debug.Log($"[study] session {session?.Id} given up");
                Play(miss);
                SetView(true);
                session = null;
                round = null;
                Go(Phase.Idle);
            }
        }
        else bothSince = -1f;

        if (card.gameObject.activeSelf) PlaceCard();
        DrawHud(now);
    }

    /// <summary>The string sags from corner to corner just under the card's top edge; the balls hang from it.</summary>
    void LayGarland(float top)
    {
        float w = cardW - 0.08f, sag = 0.035f, y0 = top - 0.02f;
        float Y(float t) => y0 - 4 * sag * t * (1 - t);
        int n = garlandString.Count;
        for (int i = 0; i < n; i++)
        {
            float t0 = (float)i / n, t1 = (float)(i + 1) / n;
            var a = new Vector3(-w / 2 + t0 * w, Y(t0), -0.001f);
            var b = new Vector3(-w / 2 + t1 * w, Y(t1), -0.001f);
            var seg = garlandString[i];
            seg.Set((b - a).magnitude + 0.002f, 0.003f, 0.0015f, (a + b) / 2, Thread);
            seg.T.localRotation = Quaternion.Euler(0, 0, Mathf.Atan2(b.y - a.y, b.x - a.x) * Mathf.Rad2Deg);
        }
        float[] drops = { 0.03f, 0.055f, 0.022f, 0.06f, 0.026f, 0.048f, 0.034f };
        var names = StudyLayout.All.ToArray();
        for (int i = 0; i < garland.Count; i++)
        {
            float t = (i + 1f) / (garland.Count + 1);
            garland[i].Pivot.localPosition = new Vector3(-w / 2 + t * w, Y(t), -0.002f);
            garland[i].Set(0.05f, drops[i], names[i]);
        }
    }

    /// <summary>The balls sway a little and a little snow falls on the card (only while a card is up, never in a round).</summary>
    void AnimateCard()
    {
        float now = Time.unscaledTime, dt = Time.unscaledDeltaTime;
        for (int i = 0; i < garland.Count; i++)
            garland[i].Pivot.localRotation = Quaternion.Euler(0, 0, 3f * Mathf.Sin(now * (0.9f + 0.17f * i) + i * 1.7f));
        for (int i = 0; i < flakes.Count; i++)
        {
            var f = flakes[i];
            f.p.y -= f.v * dt / Mathf.Max(0.1f, snowTop - snowBottom);
            if (f.p.y < 0) { f.p.y = 1; f.p.x = UnityEngine.Random.value; }
            float x = (f.p.x - 0.5f) * (cardW - 0.06f) + 0.01f * Mathf.Sin(now * 0.8f + i);
            float y = snowBottom + f.p.y * (snowTop - snowBottom - GarlandH);
            f.r.Set(f.size, f.size, f.size / 2, new Vector3(x, y, -0.0008f), new Color(1, 1, 1, 0.35f));
            flakes[i] = f;
        }
    }

    void PlaceCard()
    {
        AnimateCard();
        float headYaw = head.localEulerAngles.y;
        if (!haveYaw) { yaw = headYaw; haveYaw = true; }
        yaw = Mathf.LerpAngle(yaw, headYaw, 1 - Mathf.Exp(-Time.unscaledDeltaTime * FollowRate));
        card.localRotation = Quaternion.Euler(0, yaw, 0);
        card.localPosition = head.localPosition + card.localRotation * new Vector3(0, 0.12f, Distance);
        for (int hand = 0; hand < 2; hand++)
        {
            bool right = hand == 1;
            var aim = XrInput.Aim(right, head);
            var p = aim != null ? Ui.PointOn(card, aim.Value) : null;
            Button over = null;
            foreach (var b in buttons)
                if (b.Used && b.Enabled && Ui.Inside(p, b.At, b.W + 0.03f, b.H + 0.03f)) over = b;
            if (hovered[hand] != over)
            {
                if (hovered[hand] != null && hovered[hand].Used) Paint(hovered[hand], hovered[1 - hand] == hovered[hand]);
                hovered[hand] = over;
                if (over != null) Paint(over, true);
            }
            bool onCard = p is Vector3 q && Mathf.Abs(q.x) < cardW / 2 + 0.1f && q.y < 0.1f && q.y > -cardH - 0.1f;
            if (onCard) cursors[hand].Show(p.Value, right ? control.RightLevel : control.LeftLevel);
            else cursors[hand].Hide();
        }
    }

    void DrawHud(double now)
    {
        if (!hud.gameObject.activeSelf) return;
        hud.localPosition = head.localPosition;
        hud.localRotation = head.localRotation;
        bool running = phase != Phase.Setup;
        bool counting = phase == Phase.Countdown;
        bool cueing = running && !counting && round != null && !round.Done;
        cueBall.Show(cueing);
        flash.Show(cueing && Time.unscaledTime < flashUntil);
        cueText.gameObject.SetActive(running && !counting);
        big.gameObject.SetActive(counting);
        arrow.gameObject.SetActive(false);
        if (counting) big.text = Mathf.Max(1, Mathf.CeilToInt(CountdownS - (Time.unscaledTime - phaseAt))).ToString(CultureInfo.InvariantCulture);
        if (!cueing) { if (running && !counting) cueText.text = ""; return; }

        var target = round.Target;
        float d = 0.11f;
        var colour = BallColour.TryGetValue(target.Name, out var c) ? c : Color.white;
        float pulse = 1 + 0.06f * Mathf.Sin(Time.unscaledTime * 6f);
        cueBall.Set(d * pulse, 0, target.Name);
        cueBall.Pivot.localPosition = Ornament.PivotFor(new Vector3(0, HudUp, Distance), d * pulse);
        flash.Set(d * 1.7f, d * 1.7f, d * 0.85f, new Vector3(0, HudUp, Distance + 0.001f), new Color(Pine.r, Pine.g, Pine.b, 0.75f));
        string where = phase == Phase.Home ? T("Start", "Start")
            : phase == Phase.Practice ? T($"Probe {round.Index + 1}/{round.Count}", $"Practice {round.Index + 1}/{round.Count}")
            : $"{round.Index + 1}/{round.Count}";
        string clock = phase == Phase.Round ? $"   {round.TotalS + (now - round.CueS):0.0} s" : "";
        cueText.text = $"{where}{clock}";

        // the way to the ball while it is far from where you look
        var look = ToUnity(control.Frame.ToWorld(PoseMath.RobotToHeadset(0, target.Pitch, target.Yaw))) * Vector3.forward;
        var local = Quaternion.Inverse(head.localRotation) * look;
        float off = Vector3.Angle(Vector3.forward, local);
        if (off > ArrowDeg && new Vector2(local.x, local.y).sqrMagnitude > 1e-6f)
        {
            float a = Mathf.Atan2(local.y, local.x);
            arrow.gameObject.SetActive(true);
            arrow.color = colour;
            arrow.transform.localPosition = new Vector3(Mathf.Cos(a) * ArrowR, Mathf.Sin(a) * ArrowR, Distance - 0.002f);
            arrow.transform.localRotation = Quaternion.Euler(0, 0, a * Mathf.Rad2Deg);
        }
    }

    static Quaternion ToUnity(Quat q) => new Quaternion(-(float)q.X, -(float)q.Y, (float)q.Z, (float)q.W);   // as VideoWindow

    // ---------------------------------------------------------------- results to the laptop

    string Folder => Path.Combine(Application.persistentDataPath, "study");

    List<string> Pending() => PlayerPrefs.GetString(PendingKey, "").Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries).ToList();

    void SetPending(List<string> ids)
    {
        PlayerPrefs.SetString(PendingKey, string.Join(";", ids));
        PlayerPrefs.Save();
    }

    float sentAt = -100f;

    /// <summary>On the headset first (the app closes 2 s after the headset is taken off), then to the laptop.</summary>
    void Save(string id, string json)
    {
        try
        {
            Directory.CreateDirectory(Folder);
            File.WriteAllText(Path.Combine(Folder, id + ".json"), json);
        }
        catch (Exception e) { Debug.LogWarning($"[study] could not save {id}: {e.Message}"); }
        var p = Pending();
        if (!p.Contains(id)) p.Add(id);
        SetPending(p);
        sentAt = -100f;
        Debug.Log($"[study] result {id} saved ({json.Length / 1024} kB), sending to the laptop");
    }

    /// <summary>Every few seconds while the laptop has not confirmed a result: send it (again). The laptop keeps each id once.</summary>
    void Resend()
    {
        var backend = room != null ? room.Backend : null;
        if (backend == null || !backend.Connected || Time.unscaledTime - sentAt < RetryS) return;
        var p = Pending();
        if (p.Count == 0) return;
        sentAt = Time.unscaledTime;
        // one per try, they are large (the trace); the laptop's answer brings the next one at once
        var path = Path.Combine(Folder, p[0] + ".json");
        if (File.Exists(path)) backend.Send(File.ReadAllText(path));
        else
        {
            Debug.LogWarning($"[study] result {p[0]} is gone from the headset");
            p.RemoveAt(0);
            SetPending(p);
        }
    }

    [Serializable] class Saved { public string type, id; public int rank, of; }

    /// <summary>A message from the laptop that the subtitles do not use (CaptionView.Other).</summary>
    void FromLaptop(string type, string json)
    {
        if (type != "study_saved") return;
        var s = JsonUtility.FromJson<Saved>(json);
        var p = Pending();
        if (p.Remove(s.id)) SetPending(p);
        Debug.Log($"[study] laptop has {s.id}: rank {s.rank} of {s.of}");
        sentAt = -100f;   // the next one at once
        if (session != null && s.id == session.Id && s.rank > 0)
        {
            rankLine = T($"   ·   Platz {s.rank} von {s.of}", $"   ·   place {s.rank} of {s.of}");
            if (phase == Phase.Result) Go(Phase.Result);
        }
    }
}
