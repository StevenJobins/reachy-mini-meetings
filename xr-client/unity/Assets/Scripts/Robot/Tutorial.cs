// Interactive guided tour on the first start. Reachy stays still meanwhile (RobotControl: no wake-up, no following,
// mic to nobody): you practise each gesture and the card tells you when it worked.
// Cards: the app's language (Deutsch / English, two buttons; Ui.German), point and pinch, straight ahead (hold left),
// raise your hand, reactions, menu + language (point + pinch), mic (switch it off and on), translation, meeting
// notes, ready. The card stands on the menu row, right in front of you, and goes along with it (QuickMenu). Opened
// again from Help in the menu.
//
// In pictures, with few words (feedback of the supervisors, 2026-11-25: people do not read, the attention span is
// short): each card is a title of a few words, a moving picture of what to do, and one short line when it worked or
// what to do next. Until 2026-12-01 every card had a paragraph of text and a line under it. The pictures are drawn
// from rounded rectangles and icons like the menu's: your hand from the back that pinches (pinch0..5, thumb-up; drawn
// by make_hand_icons.py; on the pinch cards it also closes with your real pinch), the cursor's dot and ring as on
// every panel (Ui.Cursor), a small copy of the menu row, Reachy as on the loading screen (Curtain). Until 2026-12-09
// the pinch was two dots, and your hand-tracked thumb and index finger sat in a box at the top right.

using System.Collections.Generic;
using UnityEngine;

public class Tutorial : MonoBehaviour
{
    const string DoneKey = "tutorial";
    const float Distance = 1.5f;         // m in front of the eye
    const float BottomDeg = -9f;         // the card's lower edge, degrees above the horizon: just above the menu's language list
    const float BodyScale = 0.7f, TitleScale = 0.95f;
    const float Pad = 0.06f, Dot = 0.018f;
    const float Width = 0.9f, PicH = 0.34f;   // every card the same size: the picture area in the middle
    const float PinchS = 2f;                  // the drawn hand pinches once every this long (Pinch)
    static readonly Color Panel = new Color(0.08f, 0.11f, 0.17f, 0.97f);
    static readonly Color Good = new Color(0.29f, 0.87f, 0.5f);            // #4ade80
    static readonly Color Amber = new Color(0.98f, 0.8f, 0.08f);           // #facc15
    static readonly Color Red = new Color(0.9f, 0.28f, 0.3f);              // #e5484d, as the Leave tile
    static readonly Color DotOff = new Color(1, 1, 1, 0.25f);
    static readonly Color Faint = new Color(1, 1, 1, 0.08f), Soft = new Color(1, 1, 1, 0.55f);
    static readonly Color Skin = new Color(0.55f, 0.6f, 0.7f);             // the drawn people
    static readonly Color HandFront = new Color(0.88f, 0.92f, 0.97f);   // the drawn hand

    enum Task { Language, Start, Recenter, RaiseHand, PickLanguage, Mic, Info, Finish }
    enum Picture { ByTask, Reactions, Notes }

    class Card
    {
        public Task Task;
        public Picture Picture;
        public string Title;
        public float DoneS = 1.6f;   // how long the "well done" stays before the next card
    }

    public RobotControl control;
    public QuickMenu menu;
    public NotesPanel notes;
    public Transform head;
    public Material textMaterial, panelMaterial;

    Card[] cards;
    int index = -1;
    Transform root, pic;
    Material text;
    TextMesh title, hint;
    Ui.Rect panel, skipBtn, nextBtn;
    TextMesh skipText, nextText;
    Vector3 skipAt, nextAt;
    readonly bool[] onSkip = new bool[2], onNext = new bool[2];   // per hand: left, right
    readonly Ui.Cursor[] cursors = new Ui.Cursor[2];
    const float BtnW = 0.3f, BtnH = 0.075f;
    Ui.Rect[] dots;
    float width, height, picY;
    string hintText;
    bool done;
    float doneAt;
    int picksAtStart, togglesAtStart;
    // the moving parts of the current picture, called every frame with the time since the card opened
    readonly List<System.Action<float>> moves = new List<System.Action<float>>();
    float cardAt;
    static Texture2D[] pinchFrames;

    public bool Open => index >= 0;
    /// <summary>This card's task is the held left pinch (RobotControl counts the time).</summary>
    public bool WantsHold => Open && cards[index].Task == Task.Recenter;
    static bool De => Ui.German;

    void Awake()
    {
        cards = Cards();
        text = Ui.TextMaterial(textMaterial, 3043);
        root = new GameObject("Card").transform;
        root.SetParent(transform, false);
        panel = Ui.Quad(root, "Panel", panelMaterial, 3040);
        dots = new Ui.Rect[cards.Length];
        for (int i = 0; i < dots.Length; i++) dots[i] = Ui.Quad(root, $"Dot{i}", panelMaterial, 3041);
        title = Ui.Text(root, "Title", text, 64, TitleScale, TextAnchor.UpperCenter, FontStyle.Bold);
        hint = Ui.Text(root, "Hint", text, 52, BodyScale, TextAnchor.MiddleCenter, FontStyle.Bold);
        skipBtn = Ui.Quad(root, "Skip", panelMaterial, 3041);
        nextBtn = Ui.Quad(root, "Next", panelMaterial, 3041);
        skipText = Ui.Text(root, "SkipText", text, 44, BodyScale);
        nextText = Ui.Text(root, "NextText", text, 44, BodyScale, TextAnchor.MiddleCenter, FontStyle.Bold);
        for (int i = 0; i < 2; i++) cursors[i] = new Ui.Cursor(root, panelMaterial);
        root.gameObject.SetActive(false);
    }

    void Start()
    {
        if (PlayerPrefs.GetString(DoneKey, "") != "done") Show();
    }

    // Few words (feedback 2026-11-25: show it in pictures, the attention span is short): a title of a few words, a
    // moving picture of what to do, and a short line when it worked. The long explanations are gone.
    static Card[] Cards() => new[]
    {
        new Card { Task = Task.Language, Title = "Sprache · Language" },
        new Card { Task = Task.Start, Title = De ? "Zeigen und pinchen" : "Point and pinch" },
        new Card { Task = Task.Recenter, Title = De ? "Geradeaus: links halten" : "Straight ahead: hold left" },
        new Card { Task = Task.RaiseHand, Title = De ? "Hand heben, um zu reden" : "Raise a hand to speak" },
        new Card { Task = Task.Info, Picture = Picture.Reactions, Title = De ? "Reachy macht es nach" : "Reachy mirrors you" },
        new Card { Task = Task.PickLanguage, DoneS = 2.5f, Title = De ? "Deine Sprache wählen" : "Pick your language" },
        new Card { Task = Task.Mic, DoneS = 2.5f, Title = De ? "Mikro aus und an" : "Mic off and on" },
        new Card { Task = Task.Info, Title = De ? "Übersetzt über den Köpfen" : "Translated above heads" },
        new Card { Task = Task.Info, Picture = Picture.Notes, Title = De ? "Notizen holen" : "Get the notes" },
        new Card { Task = Task.Finish, Title = De ? "Bereit!" : "Ready!" },
    };

    /// <summary>From the first card, in front of you. Reachy pauses until the end.</summary>
    public void Show()
    {
        root.gameObject.SetActive(true);
        if (notes != null) notes.Open(false);   // same place
        Go(0);
        Place();
        Debug.Log("[tutorial] shown");
    }

    /// <summary>Standing on the menu row, facing you: its lower edge, with Skip and Next, stays where it is.</summary>
    void Place()
    {
        float up = BottomDeg + Mathf.Atan2(height / 2, Distance) * Mathf.Rad2Deg;
        var dir = Quaternion.Euler(-up, menu.Heading, 0) * Vector3.forward;
        root.localPosition = head.localPosition + dir * Distance;
        root.localRotation = Quaternion.LookRotation(dir, Vector3.up);
    }

    void Go(int i)
    {
        if (i >= cards.Length) { Close(); return; }
        index = i;
        done = false;
        hintText = null;
        picksAtStart = menu != null ? menu.LanguagePicks : 0;
        togglesAtStart = menu != null ? menu.MicToggles : 0;
        cardAt = Time.unscaledTime;
        Redraw();
        BuildPicture(cards[i]);
    }

    void Close()
    {
        index = -1;
        root.gameObject.SetActive(false);
        PlayerPrefs.SetString(DoneKey, "done");
        PlayerPrefs.Save();
        Debug.Log("[tutorial] done");
    }

    void Succeed(string message)
    {
        done = true;
        doneAt = Time.unscaledTime;
        hintText = message;
        Redraw();
        Debug.Log($"[tutorial] card {index + 1} done");
    }

    void Hint(string message)
    {
        if (hintText == message) return;
        hintText = message;
        Redraw();
    }

    /// <summary>That hand points at Skip or Next: its pinch goes here (RobotControl).</summary>
    public bool Hovered(bool right) => Open && (onSkip[right ? 1 : 0] || onNext[right ? 1 : 0]);

    public void Press(bool right)
    {
        int hand = right ? 1 : 0;
        if (cards[index].Task == Task.Language)
        {
            if (!onSkip[hand] && !onNext[hand]) return;
            Ui.German = onSkip[hand];
            cards = Cards();
            Debug.Log($"[tutorial] language {(Ui.German ? "de" : "en")}");
            Go(index + 1);
        }
        else if (onSkip[hand]) { Debug.Log("[tutorial] skipped"); Close(); }
        else if (onNext[hand]) Go(index + 1);
    }

    /// <summary>Left pinch, when not on the menu (RobotControl).</summary>
    public void LeftPinch()
    {
        if (!Open || done) return;
        switch (cards[index].Task)
        {
            case Task.Start:
            case Task.Info:
                Go(index + 1);
                break;
            case Task.Recenter:
                control.Recenter();
                Succeed(De ? "Gesetzt!" : "Set!");
                break;
            case Task.PickLanguage:
            case Task.Mic:
                Hint(De ? "Aufs Menü unten zeigen" : "Point at the menu below");
                break;
            case Task.Finish:
                Close();
                break;
        }
    }

    void Update()
    {
        if (!Open) return;
        var c = cards[index];
        if (done)
        {
            if (Time.unscaledTime - doneAt > c.DoneS) { Go(index + 1); if (!Open) return; }
        }
        else Check(c);

        Place();
        float t = Time.unscaledTime - cardAt;
        foreach (var m in moves) m(t);

        // Skip and Next, picked with either hand's ray and a pinch of that hand
        for (int hand = 0; hand < 2; hand++)
        {
            bool right = hand == 1;
            var aim = XrInput.Aim(right, head);
            var p = Ui.Pick(root, aim, head, q => Ui.Inside(q, skipAt, BtnW + 0.04f, BtnH + 0.04f)
                || Ui.Inside(q, nextAt, BtnW + 0.04f, BtnH + 0.04f), out var byHand);
            onSkip[hand] = Ui.Inside(p, skipAt, BtnW + 0.04f, BtnH + 0.04f);
            onNext[hand] = Ui.Inside(p, nextAt, BtnW + 0.04f, BtnH + 0.04f);
            if (aim != null && Ui.Inside(byHand, Vector3.zero, width + 0.1f, height + 0.1f))
                cursors[hand].Show(byHand.Value, right ? control.RightLevel : control.LeftLevel);
            else cursors[hand].Hide();
        }
        skipBtn.Set(BtnW, BtnH, BtnH / 2, skipAt, new Color(1, 1, 1, onSkip[0] || onSkip[1] ? 0.22f : 0f));
        skipBtn.Border(new Color(1, 1, 1, 0.3f), 0.003f);
        var accent = new Color(Ui.Accent.r, Ui.Accent.g, Ui.Accent.b, onNext[0] || onNext[1] ? 1f : 0.85f);
        bool pick = cards[index].Task == Task.Language;   // two equal buttons
        nextBtn.Set(BtnW, BtnH, BtnH / 2, nextAt, pick ? new Color(1, 1, 1, onNext[0] || onNext[1] ? 0.22f : 0f) : accent);
        nextBtn.Border(pick ? new Color(1, 1, 1, 0.3f) : Color.clear, 0.003f);
    }

    /// <summary>Watches the task of the current card.</summary>
    void Check(Card c)
    {
        switch (c.Task)
        {
            case Task.Mic:
                // done once it was switched and is on again, so the meeting does not start muted
                if (menu.MicToggles > togglesAtStart && !control.Muted)
                    Succeed(De ? "Mikro an: man hört dich" : "Mic on: they hear you");
                else if (control.Muted)
                    Hint(De ? "Stumm. Nochmals pinchen" : "Muted. Pinch again");
                else if (menu.MicGazed) Hint(De ? "Jetzt pinchen" : "Now pinch");
                break;
            case Task.PickLanguage:
                if (menu.LanguagePicks > picksAtStart)
                {
                    int i = System.Array.IndexOf(QuickMenu.Langs, menu.Target);
                    var name = i >= 0 ? QuickMenu.LangNames[i] : menu.Target;
                    Succeed(De ? $"Gut! Alles auf {name}" : $"Good! All in {name}");
                }
                else if (menu.ListOpen) Hint(De ? "Deine Sprache pinchen" : "Pinch your language");
                else if (menu.LanguageGazed) Hint(De ? "Jetzt pinchen" : "Now pinch");
                break;
            case Task.RaiseHand:
                if (XrInput.HandRaised) Succeed(De ? "Gesehen! Reachy winkt" : "Seen! Reachy waves");
                break;
        }
    }

    void Redraw()
    {
        var c = cards[index];
        title.text = CaptionView.Escape(c.Title);
        hint.text = hintText == null ? "" : $"<color={(done ? "#4ade80" : "#facc15")}>{CaptionView.Escape(hintText)}</color>";

        var tb = Ui.Size(title);
        width = Mathf.Max(Width, tb.x + 2 * Pad);
        float gap = 0.03f, hintH = 0.07f;
        height = Pad + Dot + gap + tb.y + gap + PicH + hintH + gap + BtnH + Pad;
        skipAt = new Vector3(-width / 2 + Pad + BtnW / 2, -height / 2 + Pad + BtnH / 2, -0.001f);
        nextAt = new Vector3(width / 2 - Pad - BtnW / 2, -height / 2 + Pad + BtnH / 2, -0.001f);
        bool pick = c.Task == Task.Language;
        skipText.text = $"<color=#cbd5e1>{(pick ? "Deutsch" : De ? "Überspringen" : "Skip")}</color>";
        nextText.text = pick ? "<color=#cbd5e1>English</color>"
            : $"<color={Ui.InkHex}>{(c.Task == Task.Finish ? (De ? "Fertig" : "Done") : (De ? "Weiter" : "Next"))}</color>";
        skipText.transform.localPosition = skipAt + new Vector3(0, 0, -0.002f);
        nextText.transform.localPosition = nextAt + new Vector3(0, 0, -0.002f);

        float y = height / 2 - Pad;
        panel.Set(width, height, 0.07f, Vector3.zero, Panel);
        // the edge says how it goes: amber while it guides, green once the step is done
        panel.Border(done ? Good : hintText != null ? Amber : Ui.Edge, done || hintText != null ? 0.006f : Ui.EdgeW);
        float total = 0;
        for (int i = 0; i < dots.Length; i++) total += (i == index ? Dot * 2.4f : Dot) + (i > 0 ? Dot * 0.8f : 0);
        float x = -total / 2;
        for (int i = 0; i < dots.Length; i++)   // progress, centred: the current card is a wider pill
        {
            float w = i == index ? Dot * 2.4f : Dot;
            dots[i].Set(w, Dot, Dot / 2, new Vector3(x + w / 2, y - Dot / 2, -0.001f),
                i < index || i == index && done ? Good : i == index ? Color.white : DotOff);
            x += w + Dot * 0.8f;
        }
        y -= Dot + gap;
        title.transform.localPosition = new Vector3(0, y, -0.002f);
        y -= tb.y + gap;
        picY = y - PicH / 2;
        if (pic != null) pic.localPosition = new Vector3(0, picY, 0);
        hint.transform.localPosition = new Vector3(0, y - PicH - hintH / 2, -0.002f);
    }

    // ---------- the pictures: rounded rectangles and the menu's icons, in the area between title and hint ----------
    // Draw order is the render queue (everything is drawn with ZTest Always): 3041 backs, 3042 shapes, 3043 bars and
    // text, 3044 icons, 3045/3046 the hand, 3050/3051 the cursor (Ui.Cursor).

    Ui.Rect Box(float w, float h, float r, Vector3 at, Color c, int queue = 3042, Transform parent = null)
    {
        var q = Ui.Quad(parent != null ? parent : pic, "Shape", panelMaterial, queue);
        q.Set(w, h, r, at + new Vector3(0, 0, -0.001f), c);
        return q;
    }

    Renderer Icon(string name, float size, Vector3 at, Color tint)
    {
        var i = Ui.Icon(pic, name, textMaterial, size, 3044, tint);
        i.transform.localPosition = at + new Vector3(0, 0, -0.003f);
        return i;
    }

    TextMesh Label(string s, Vector3 at, int size = 44)
    {
        var l = Ui.Text(pic, "Label", text, size, BodyScale, TextAnchor.MiddleCenter, FontStyle.Bold);
        l.text = s;
        l.transform.localPosition = at + new Vector3(0, 0, -0.002f);
        return l;
    }

    /// <summary>Puts q as a bar with round ends from a to b.</summary>
    static void Line(Ui.Rect q, Vector3 a, Vector3 b, float thick)
    {
        var d = b - a;
        q.Set(d.magnitude + thick, thick, thick / 2, (a + b) / 2 + new Vector3(0, 0, -0.001f), q.M.color);
        q.T.localRotation = Quaternion.Euler(0, 0, Mathf.Atan2(d.y, d.x) * Mathf.Rad2Deg);
    }

    /// <summary>A bar from a to b (an arrow's shaft, a tick's stroke, a finger).</summary>
    Ui.Rect Bar(Vector3 a, Vector3 b, float thick, Color c, int queue = 3043, Transform parent = null)
    {
        var q = Box(thick, thick, thick / 2, a, c, queue, parent);
        Line(q, a, b, thick);
        return q;
    }

    /// <summary>An arrow from a to b with its head at b.</summary>
    void Arrow(Vector3 a, Vector3 b, float thick, Color c)
    {
        Bar(a, b, thick, c);
        float ang = Mathf.Atan2(b.y - a.y, b.x - a.x);
        for (int s = -1; s <= 1; s += 2)
        {
            float h = ang + Mathf.PI + s * 0.6f;
            Bar(b, b + new Vector3(Mathf.Cos(h), Mathf.Sin(h), 0) * 0.04f, thick, c);
        }
    }

    /// <summary>How closed the drawn hand is at t, 0 open .. 1 closed: once every PinchS, closed from 1.1 s to 1.5 s.</summary>
    static float Pinch(float t)
    {
        float p = Mathf.Repeat(t, PinchS);
        return p < 0.8f ? 0 : p < 1.1f ? Mathf.SmoothStep(0, 1, (p - 0.8f) / 0.3f)
            : p < 1.5f ? 1 : p < 1.8f ? Mathf.SmoothStep(1, 0, (p - 1.5f) / 0.3f) : 0;
    }

    /// <summary>How many pinches the drawn hand has made by t (one at 1.1 s, then every PinchS).</summary>
    static int Presses(float t) => t < 1.1f ? 0 : 1 + (int)((t - 1.1f) / PinchS);

    /// <summary>Your hand from the back (Resources/Icons/pinch0 to pinch5, drawn by make_hand_icons.py), `size` metres
    /// square, the left one when `mirror`. `tips`: where thumb and index finger meet, relative to `at`. Returns how to
    /// set the pinch, 0 open .. 1 closed.</summary>
    System.Action<float> Hand(Vector3 at, float size, bool mirror, out Renderer hand, out Vector3 tips)
    {
        if (pinchFrames == null)
        {
            pinchFrames = new Texture2D[6];
            for (int i = 0; i < pinchFrames.Length; i++) pinchFrames[i] = Resources.Load<Texture2D>($"Icons/pinch{i}");
        }
        var h = Ui.Icon(pic, "pinch0", textMaterial, size, 3046, HandFront);
        h.transform.localPosition = at + new Vector3(0, 0, -0.003f);
        if (mirror) h.transform.localScale = new Vector3(-size, size, 1);
        hand = h;
        tips = new Vector3((mirror ? 0.245f : -0.245f) * size, 0.02f * size, 0);
        return k => h.sharedMaterial.mainTexture = pinchFrames[Mathf.RoundToInt(Mathf.Clamp01(k) * (pinchFrames.Length - 1))];
    }

    /// <summary>Point at something and pinch: the cursor on it as on every panel (its ring closes with the pinch, the dot
    /// turns amber once it counts) and your right hand above to the right, with dots towards it. Returns how to move
    /// the target and set the pinch.</summary>
    System.Action<Vector3, float> Pointer()
    {
        var cursor = new Ui.Cursor(pic, panelMaterial);
        var offset = new Vector3(0.11f, 0.075f, 0);
        var pinch = Hand(offset, 0.12f, false, out var hand, out var tips);
        var trail = new Ui.Rect[2];
        for (int i = 0; i < trail.Length; i++) trail[i] = Box(0.009f, 0.009f, 0.0045f, Vector3.zero, Soft, 3043);
        return (target, k) =>
        {
            hand.transform.localPosition = target + offset + new Vector3(0, 0, -0.003f);
            pinch(k);
            for (int i = 0; i < trail.Length; i++)
                trail[i].T.localPosition = Vector3.Lerp(target + offset + tips, target, (i + 1f) / (trail.Length + 1)) + new Vector3(0, 0, -0.001f);
            cursor.Show(target, k);
        };
    }

    /// <summary>A drawn person: head and shoulders.</summary>
    void Person(Vector3 at, float s, Color c)
    {
        Box(0.07f * s, 0.07f * s, 0.035f * s, at + new Vector3(0, 0.03f * s, 0), c);
        Box(0.13f * s, 0.08f * s, 0.035f * s, at + new Vector3(0, -0.05f * s, 0), c);
    }

    /// <summary>Reachy as on the loading screen (Curtain): head, eyes, two antennas. Returns the antennas, turned about
    /// their foot: Reachy's right one first (on the left here, it faces you), then its left.</summary>
    Transform[] Reachy(Vector3 at, float s)
    {
        var m = new GameObject("Reachy").transform;
        m.SetParent(pic, false);
        m.localPosition = at;
        m.localScale = Vector3.one * s;
        var white = new Color(0.93f, 0.95f, 0.98f);
        var dark = new Color(0.06f, 0.09f, 0.16f);
        var antennas = new Transform[2];
        for (int i = 0; i < 2; i++)
        {
            float side = i == 0 ? -1 : 1;
            antennas[i] = new GameObject("Antenna").transform;
            antennas[i].SetParent(m, false);
            antennas[i].localPosition = new Vector3(side * 0.09f, 0.085f, 0);
            antennas[i].localRotation = Quaternion.Euler(0, 0, -side * 16f);
            Box(0.012f, 0.13f, 0.006f, new Vector3(0, 0.065f, 0), white, 3042, antennas[i]);
            Box(0.032f, 0.032f, 0.016f, new Vector3(0, 0.135f, 0), new Color(0.22f, 0.74f, 0.97f), 3042, antennas[i]);
            Box(0.075f, 0.075f, 0.0375f, new Vector3(side * 0.07f, 0.005f, 0), dark, 3044, m);
            Box(0.02f, 0.02f, 0.01f, new Vector3(side * 0.07f + 0.014f, 0.02f, 0), white, 3045, m);
        }
        Box(0.3f, 0.2f, 0.085f, Vector3.zero, white, 3043, m);
        return antennas;
    }

    /// <summary>A small copy of the menu row: tile `lit` is on (as in the menu: blue tint, blue edge, blue icon).
    /// Returns the tiles; `litIcon` is the lit tile's icon.</summary>
    Ui.Rect[] MiniMenu(Vector3 at, int lit, out Renderer litIcon)
    {
        string[] names = { "mic", "translate", "globe", "hand", "notes", "help", "power" };
        float tw = 0.095f, th = 0.075f, g = 0.01f;
        float w = names.Length * tw + (names.Length - 1) * g + 0.02f;
        var back = Box(w, th + 0.02f, 0.025f, at, Ui.Glass, 3041);
        back.Border(Ui.Edge, 0.003f);
        var tiles = new Ui.Rect[names.Length];
        litIcon = null;
        for (int i = 0; i < names.Length; i++)
        {
            var c = at + new Vector3(-w / 2 + 0.01f + tw / 2 + i * (tw + g), 0, 0);
            tiles[i] = Box(tw, th, 0.016f, c, i == lit ? new Color(Ui.Accent.r, Ui.Accent.g, Ui.Accent.b, 0.3f) : Faint);
            tiles[i].Border(i == lit ? Ui.Accent : new Color(1, 1, 1, 0.12f), 0.003f);
            var ic = Icon(names[i], 0.048f, c, i == lit ? Ui.Accent : Soft);
            if (i == lit) litIcon = ic;
        }
        return tiles;
    }

    static void Tint(Ui.Rect tile, bool on)
    {
        tile.M.color = on ? new Color(Ui.Accent.r, Ui.Accent.g, Ui.Accent.b, 0.3f) : Faint;
        tile.Border(on ? Ui.Accent : new Color(1, 1, 1, 0.12f), 0.003f);
    }

    void BuildPicture(Card c)
    {
        moves.Clear();
        if (pic != null)
        {
            // every shape and icon has a material of its own (the labels share the card's text material)
            foreach (var r in pic.GetComponentsInChildren<Renderer>(true))
                if (r.sharedMaterial != text) Destroy(r.sharedMaterial);
            Destroy(pic.gameObject);
        }
        pic = new GameObject("Picture").transform;
        pic.SetParent(root, false);
        pic.localPosition = new Vector3(0, picY, 0);
        var o = Vector3.zero;
        if (c.Picture == Picture.Notes) { NotesPicture(o); return; }
        if (c.Picture == Picture.Reactions) { ReactionsPicture(o); return; }
        switch (c.Task)
        {
            case Task.Language:   // the globe, a hand that pinches, arrows to the two buttons below
            {
                var g = Icon("globe", 0.14f, o + new Vector3(0, 0.07f, 0), Color.white);
                moves.Add(t => g.transform.localRotation = Quaternion.Euler(0, 0, 8f * Mathf.Sin(t * 1.5f)));
                Arrow(o + new Vector3(-0.14f, -0.02f, 0), o + new Vector3(-0.26f, -0.14f, 0), 0.01f, Soft);
                Arrow(o + new Vector3(0.14f, -0.02f, 0), o + new Vector3(0.26f, -0.14f, 0), 0.01f, Soft);
                var pinch = Hand(o + new Vector3(0, -0.09f, 0), 0.14f, false, out _, out _);
                moves.Add(t => pinch(Pinch(t)));
                break;
            }
            case Task.Start:      // a hand points at a button and pinches: the button is pressed (also with your own pinch)
            {
                var handAt = o + new Vector3(-0.2f, -0.02f, 0);
                var pinch = Hand(handAt, 0.3f, true, out _, out var tips);
                var btn = o + new Vector3(0.21f, 0.04f, 0);
                var b = Box(0.24f, 0.08f, 0.04f, btn, Ui.Accent);
                Label($"<color={Ui.InkHex}>{(De ? "Weiter" : "Next")}</color>", btn + new Vector3(0.025f, 0, 0));
                var at = btn + new Vector3(-0.08f, 0, 0);
                var from = handAt + tips;
                for (int i = 1; i <= 4; i++) Box(0.011f, 0.011f, 0.0055f, Vector3.Lerp(from, at, i / 5f), Soft, 3043);
                var cursor = new Ui.Cursor(pic, panelMaterial);
                moves.Add(t =>
                {
                    float k = Mathf.Max(Pinch(t), Mathf.Max(control.LeftLevel, control.RightLevel));
                    pinch(k);
                    cursor.Show(at, k);
                    b.M.color = new Color(Ui.Accent.r, Ui.Accent.g, Ui.Accent.b, k > 0.8f ? 1f : 0.55f);
                });
                break;
            }
            case Task.Recenter:   // look where straight ahead should be (two eyes), hold the left pinch: the ring fills up
            {
                var ring = o + new Vector3(0.15f, 0, 0);
                for (int side = -1; side <= 1; side += 2)
                {
                    Box(0.042f, 0.058f, 0.021f, ring + new Vector3(side * 0.027f, 0, 0), Color.white);
                    Box(0.022f, 0.022f, 0.011f, ring + new Vector3(side * 0.027f, -0.006f, 0), Panel, 3043);
                }
                const int n = 16;
                var beads = new Ui.Rect[n];
                for (int i = 0; i < n; i++)
                {
                    float a = Mathf.PI / 2 - i * 2 * Mathf.PI / n;
                    beads[i] = Box(0.02f, 0.02f, 0.01f, ring + new Vector3(Mathf.Cos(a), Mathf.Sin(a), 0) * 0.14f, Faint);
                }
                var pinch = Hand(o + new Vector3(-0.18f, -0.02f, 0), 0.28f, true, out _, out _);
                float heldFrom = -1;
                moves.Add(t =>
                {
                    // the drawn hand pinches and holds, the ring fills in 0.7 s as the real hold counts (RobotControl),
                    // and turns green; your own left pinch, while held, fills it instead
                    float p = Mathf.Repeat(t, 3f);
                    float k = p < 0.4f ? 0 : p < 0.6f ? (p - 0.4f) / 0.2f : p < 2.2f ? 1 : p < 2.4f ? 1 - (p - 2.2f) / 0.2f : 0;
                    float f = p < 0.6f || p > 2.2f ? 0 : (p - 0.6f) / 0.7f;
                    if (control.LeftHeld) { if (heldFrom < 0) heldFrom = t; f = (t - heldFrom) / 0.7f; k = 1; }
                    else { heldFrom = -1; k = Mathf.Max(k, control.LeftLevel); }
                    if (done) { f = 1; k = 1; }
                    pinch(k);
                    for (int i = 0; i < n; i++) beads[i].M.color = i < f * n ? (f >= 1 ? Good : Ui.Accent) : Faint;
                });
                break;
            }
            case Task.RaiseHand:  // a person raises a hand, Reachy waves its antenna in the room
            {
                const float s = 1.4f;
                var at = o + new Vector3(-0.21f, -0.07f, 0);
                Person(at, s, Skin);
                var shoulder = at + new Vector3(0.05f * s, -0.03f * s, 0);
                var arm = Bar(shoulder, shoulder, 0.032f * s, Skin, 3042);
                var palm = Icon("hand", 0.08f, shoulder, Amber);
                Arrow(o + new Vector3(-0.04f, 0, 0), o + new Vector3(0.07f, 0, 0), 0.01f, Soft);
                var antennas = Reachy(o + new Vector3(0.23f, -0.06f, 0), 0.75f);
                moves.Add(t =>
                {
                    float p = Mathf.Repeat(t, 3.4f);
                    float up = Mathf.SmoothStep(0, 1, Mathf.Clamp01((p - 0.3f) / 0.4f)) * (1 - Mathf.SmoothStep(0, 1, Mathf.Clamp01((p - 2.9f) / 0.4f)));
                    var wrist = shoulder + Vector3.Lerp(new Vector3(0.015f, -0.05f, 0), new Vector3(0.05f, 0.11f, 0), up) * s;
                    Line(arm, shoulder, wrist, 0.032f * s);
                    palm.transform.localPosition = wrist + new Vector3(0, 0.035f, -0.003f);
                    palm.sharedMaterial.color = new Color(Amber.r, Amber.g, Amber.b, up);
                    // its right antenna waves while the hand is up (WantToTalk: a calm 1.5 Hz)
                    float wave = up > 0.9f ? 28f * Mathf.Sin((p - 0.7f) * 2 * Mathf.PI * 1.5f) : 0;
                    antennas[0].localRotation = Quaternion.Euler(0, 0, 16f + wave);
                });
                break;
            }
            case Task.PickLanguage:   // pinch the globe tile below, the list opens, pinch a language
            {
                var tiles = MiniMenu(o + new Vector3(0, -0.12f, 0), 2, out _);
                var tile = tiles[2].T.localPosition;
                var list = Box(0.14f, 0.2f, 0.02f, tile + new Vector3(0, 0.155f, 0), Ui.Glass, 3041);
                list.Border(Ui.Edge, 0.003f);
                var rows = new Ui.Rect[5];
                for (int i = 0; i < rows.Length; i++)
                    rows[i] = Box(0.11f, 0.026f, 0.013f, tile + new Vector3(0, 0.227f - i * 0.036f, 0), Faint);
                var point = Pointer();
                moves.Add(t =>
                {
                    // 1.1 s: the tile is pinched, the list opens; 3.1 s: the middle language is pinched; 4.4 s: it closes
                    float p = Mathf.Repeat(t, 5f);
                    bool open = p > 1.1f && p < 4.4f;
                    list.Show(open);
                    for (int i = 0; i < rows.Length; i++)
                    {
                        rows[i].Show(open);
                        Tint(rows[i], i == 2 && p > 3.1f);
                    }
                    var row = rows[2].T.localPosition;
                    var target = Vector3.Lerp(tile, row, Mathf.SmoothStep(0, 1, (p - 1.7f) / 0.5f) * (p < 4.4f ? 1 : 0));
                    point(target, p < 2f ? Pinch(p) : p < 4f ? Pinch(p - 2f) : 0);
                });
                break;
            }
            case Task.Mic:        // pinch the mic tile below: muted (red), pinch again: on
            {
                var tiles = MiniMenu(o + new Vector3(0, -0.12f, 0), 0, out var micIcon);
                var big = Icon("mic", 0.13f, o + new Vector3(0, 0.07f, 0), Ui.Accent);
                var off = Icon("mic-off", 0.13f, o + new Vector3(0, 0.07f, 0), Red);
                var texOn = Resources.Load<Texture2D>("Icons/mic");
                var texOff = Resources.Load<Texture2D>("Icons/mic-off");
                var point = Pointer();
                moves.Add(t =>
                {
                    bool muted = Presses(t) % 2 == 1;
                    big.enabled = !muted;
                    off.enabled = muted;
                    micIcon.sharedMaterial.mainTexture = muted ? texOff : texOn;
                    micIcon.sharedMaterial.color = muted ? Soft : Ui.Accent;
                    Tint(tiles[0], !muted);
                    point(tiles[0].T.localPosition, Pinch(t));
                });
                break;
            }
            case Task.Info:       // someone talks; the bubble above them says it first in their language, then in yours
            {
                var listener = o + new Vector3(-0.2f, -0.08f, 0);
                var speaker = o + new Vector3(0.05f, -0.08f, 0);
                Person(listener, 1.2f, Skin);
                Person(speaker, 1.2f, Skin);
                var ring = Box(0.105f, 0.105f, 0.0525f, speaker + new Vector3(0, 0.036f, 0.001f), Color.clear);
                ring.Border(Good, 0.006f);
                var bubbleAt = o + new Vector3(0.12f, 0.1f, 0);
                Box(0.3f, 0.1f, 0.04f, bubbleAt, new Color(1, 1, 1, 0.14f));
                var tipAt = speaker + new Vector3(0.025f, 0.125f, 0);
                Box(0.03f, 0.03f, 0.006f, tipAt, new Color(1, 1, 1, 0.14f)).T.localRotation = Quaternion.Euler(0, 0, 45);
                var tr = Icon("translate", 0.055f, bubbleAt + new Vector3(-0.1f, 0, 0), Ui.Accent);
                var said = Label("", bubbleAt + new Vector3(0.035f, 0, 0), 56);
                moves.Add(t =>
                {
                    float p = Mathf.Repeat(t, 3.6f);
                    bool yours = p > 1.6f;
                    said.text = yours ? $"<color=#ffffff>{(De ? "Hallo!" : "Hello!")}</color>" : "<color=#a9b4c6><i>Bonjour !</i></color>";
                    float pop = p > 1.3f && p < 1.9f ? 1 + 0.35f * Mathf.Sin((p - 1.3f) / 0.6f * Mathf.PI) : 1;
                    tr.transform.localScale = new Vector3(0.055f * pop, 0.055f * pop, 1);
                });
                break;
            }
            case Task.Finish:     // a big green tick
            {
                var a = o + new Vector3(-0.08f, 0, 0);
                var b = o + new Vector3(-0.02f, -0.06f, 0);
                var d = o + new Vector3(0.1f, 0.08f, 0);
                Bar(a, b, 0.03f, Good);
                Bar(b, d, 0.03f, Good);
                break;
            }
        }
    }

    /// <summary>Thumbs up: Reachy's antennas spring up; a nod: they nod along.</summary>
    void ReactionsPicture(Vector3 o)
    {
        var fistAt = o + new Vector3(-0.21f, 0, 0);
        var thumbs = Icon("thumb-up", 0.2f, fistAt, HandFront).transform;
        // a nod: a head going down and up
        var person = new GameObject("Nod").transform;
        person.SetParent(pic, false);
        person.localPosition = fistAt + new Vector3(0, -0.05f, 0);
        var headBox = Box(0.1f, 0.1f, 0.05f, new Vector3(0, 0.05f, 0), Skin, 3042, person);
        Box(0.18f, 0.1f, 0.045f, new Vector3(0, -0.065f, 0), Skin, 3042, person);
        for (int dir = -1; dir <= 1; dir += 2)   // a small chevron above and one below, beside the head: up and down
        {
            var tip = new Vector3(0.1f, 0.05f + dir * 0.04f, 0);
            for (int side = -1; side <= 1; side += 2)
                Bar(tip, tip + new Vector3(side * 0.016f, -dir * 0.016f, 0), 0.008f, Soft, 3043, person);
        }
        Arrow(o + new Vector3(-0.06f, 0, 0), o + new Vector3(0.06f, 0, 0), 0.01f, Soft);
        var antennas = Reachy(o + new Vector3(0.23f, -0.06f, 0), 0.75f);
        moves.Add(t =>
        {
            float p = Mathf.Repeat(t, 5f);
            bool up = p < 2.5f;
            thumbs.gameObject.SetActive(up);
            person.gameObject.SetActive(!up);
            float q = up ? p : p - 2.5f;
            float a;
            if (up)   // up at once, three quick bounces, back (Reaction)
            {
                float lift = Mathf.Clamp01((q - 0.3f) / 0.15f) * (1 - Mathf.Clamp01((q - 2f) / 0.3f));
                a = 16f * (1 - lift) - lift * 8f * Mathf.Abs(Mathf.Sin((q - 0.3f) * 2 * Mathf.PI * 1.5f)) * (q < 1.6f ? 1 : 0);
                thumbs.localPosition = fistAt + new Vector3(0, 0.012f * lift, -0.003f);
            }
            else      // the head down and up twice, the antennas with it
            {
                float nod = q > 0.3f && q < 1.9f ? Mathf.Sin((q - 0.3f) / 0.8f * 2 * Mathf.PI) : 0;
                headBox.T.localPosition = new Vector3(0, 0.05f - 0.018f * Mathf.Max(0, nod), -0.001f);
                a = 16f + 30f * Mathf.Max(0, nod);
            }
            antennas[0].localRotation = Quaternion.Euler(0, 0, a);
            antennas[1].localRotation = Quaternion.Euler(0, 0, -a);
        });
    }

    /// <summary>The notes: pinch the menu's notes tile, a card of lines with boxes comes up; pinch again, it goes.</summary>
    void NotesPicture(Vector3 o)
    {
        var tiles = MiniMenu(o + new Vector3(0, -0.12f, 0), -1, out _);
        var card = Box(0.32f, 0.17f, 0.02f, o + new Vector3(-0.06f, 0.06f, 0), new Color(1, 1, 1, 0.1f), 3041);
        card.Border(Ui.Edge, 0.003f);
        var stripe = Box(0.006f, 0.13f, 0.003f, o + new Vector3(-0.2f, 0.06f, 0), new Color(1f, 0.58f, 0f));
        var boxes = new Ui.Rect[3];
        var lines = new Ui.Rect[3];
        for (int i = 0; i < 3; i++)
        {
            boxes[i] = Box(0.02f, 0.02f, 0.004f, o + new Vector3(-0.17f, 0.11f - i * 0.045f, 0), Color.clear);
            boxes[i].Border(Color.white, 0.003f);
            lines[i] = Box(0.17f - i * 0.03f, 0.014f, 0.007f, o + new Vector3(-0.065f - i * 0.015f, 0.11f - i * 0.045f, 0), Color.white);
        }
        var point = Pointer();
        moves.Add(t =>
        {
            float p = Mathf.Repeat(t, 4f);   // pinched at 1.1 s: it comes up line by line; pinched again at 3.1 s: away
            bool open = p > 1.1f && p < 3.1f;
            Tint(tiles[4], open);
            card.Show(open);
            stripe.Show(open);
            for (int i = 0; i < 3; i++)
            {
                bool on = open && p > 1.3f + 0.2f * i;
                boxes[i].Show(on);
                lines[i].Show(on);
            }
            point(tiles[4].T.localPosition, Pinch(p));
        });
    }
}
