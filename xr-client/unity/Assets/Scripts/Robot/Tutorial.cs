// Interactive guided tour on the first start. Reachy stays still meanwhile (RobotControl: no wake-up, no following,
// mic to nobody): you practise each gesture and the card tells you when it worked. The two dots on the card are your
// real thumb and index finger (pinch strength from the hand tracking), so you see the pinch being recognised.
// Cards: the app's language (Deutsch / English, two buttons; Ui.German), pinch, straight ahead (hold left), raise your
// hand, menu + language (point + pinch), mic (switch it off and on), translation, meeting notes, ready. The card stands
// on the menu row, right in front of you, and goes along with it (QuickMenu). Opened again from Help in the menu.
//
// In pictures, with few words (feedback of the supervisors, 2026-11-25: people do not read, the attention span is
// short): each card is a title of a few words, a moving picture of what to do (built from the menu's own icons and
// rounded rectangles), and one short line when it worked or what to do next. Until 2026-12-01 every card had a
// paragraph of text and a line under it.

using System.Collections.Generic;
using UnityEngine;

public class Tutorial : MonoBehaviour
{
    const string DoneKey = "tutorial";
    const float Distance = 1.5f;         // m in front of the eye
    const float BottomDeg = -9f;         // the card's lower edge, degrees above the horizon: just above the menu's language list
    const float BodyScale = 0.7f, TitleScale = 0.95f;
    const float Pad = 0.06f, Dot = 0.018f;
    const float Width = 0.86f, PicH = 0.3f;   // every card the same size: the picture area in the middle
    static readonly Color Panel = Ui.Season(new Color(0.08f, 0.11f, 0.17f, 0.97f), new Color(0.18f, 0.06f, 0.08f, 0.97f));
    static readonly Color Left = new Color(0.22f, 0.74f, 0.97f);           // #38bdf8
    static readonly Color Right = new Color(1f, 0.58f, 0f);                // #ff9500
    static readonly Color Good = new Color(0.29f, 0.87f, 0.5f);            // #4ade80
    static readonly Color Amber = new Color(0.98f, 0.8f, 0.08f);           // #facc15
    static readonly Color DotOff = new Color(1, 1, 1, 0.25f);
    static readonly Color Faint = new Color(1, 1, 1, 0.08f), Soft = new Color(1, 1, 1, 0.55f);
    static readonly Color Skin = new Color(0.55f, 0.6f, 0.7f);             // the drawn people

    enum Task { Language, Start, Recenter, RaiseHand, PickLanguage, Mic, Info, Finish }
    enum Hand { None, Left, Right }
    enum Picture { ByTask, Notes }

    class Card
    {
        public Task Task;
        public Hand Hand;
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
    Ui.Rect panel, thumb, finger, skipBtn, nextBtn, fingerBack;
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
        thumb = Ui.Quad(root, "Thumb", panelMaterial, 3042);
        finger = Ui.Quad(root, "Finger", panelMaterial, 3042);
        dots = new Ui.Rect[cards.Length];
        for (int i = 0; i < dots.Length; i++) dots[i] = Ui.Quad(root, $"Dot{i}", panelMaterial, 3041);
        title = Ui.Text(root, "Title", text, 64, TitleScale, TextAnchor.UpperCenter, FontStyle.Bold);
        hint = Ui.Text(root, "Hint", text, 52, BodyScale, TextAnchor.MiddleCenter, FontStyle.Bold);
        fingerBack = Ui.Quad(root, "FingerBack", panelMaterial, 3041);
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
        new Card { Task = Task.Language, Hand = Hand.Left, Title = "Sprache · Language" },
        new Card { Task = Task.Start, Hand = Hand.Left, Title = De ? "Alles mit einem Pinch" : "Everything with a pinch" },
        new Card { Task = Task.Recenter, Hand = Hand.Left, Title = De ? "Geradeaus: links halten" : "Straight ahead: hold left" },
        new Card { Task = Task.RaiseHand, Hand = Hand.None, Title = De ? "Hand heben: du willst reden" : "Raise a hand to speak" },
        new Card { Task = Task.PickLanguage, Hand = Hand.Left, DoneS = 2.5f, Title = De ? "Deine Sprache wählen" : "Pick your language" },
        new Card { Task = Task.Mic, Hand = Hand.Left, DoneS = 2.5f, Title = De ? "Mikro aus und an" : "Mic off and on" },
        new Card { Task = Task.Info, Hand = Hand.Left, Title = De ? "Übersetzt über den Köpfen" : "Translated above heads" },
        new Card { Task = Task.Info, Hand = Hand.Left, Title = De ? "Notizen holen" : "Get the notes", Picture = Picture.Notes },
        new Card { Task = Task.Finish, Hand = Hand.Left, Title = De ? "Bereit!" : "Ready!" },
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
            if (Time.unscaledTime - doneAt > c.DoneS) { Go(index + 1); if (!Open) return; c = cards[index]; }
        }
        else Check(c);

        Place();
        DrawFingers(c);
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
        var accent = new Color(Ui.Button.r, Ui.Button.g, Ui.Button.b, onNext[0] || onNext[1] ? 1f : 0.85f);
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
        width = Mathf.Max(Width, tb.x + 2 * Pad + 0.3f);
        float gap = 0.03f, hintH = 0.07f;
        height = Pad + Dot + gap + tb.y + gap + PicH + hintH + gap + BtnH + Pad;
        skipAt = new Vector3(-width / 2 + Pad + BtnW / 2, -height / 2 + Pad + BtnH / 2, -0.001f);
        nextAt = new Vector3(width / 2 - Pad - BtnW / 2, -height / 2 + Pad + BtnH / 2, -0.001f);
        bool pick = c.Task == Task.Language;
        skipText.text = $"<color=#cbd5e1>{(pick ? "Deutsch" : De ? "Überspringen" : "Skip")}</color>";
        nextText.text = pick ? "<color=#cbd5e1>English</color>"
            : $"<color={Ui.ButtonInkHex}>{(c.Task == Task.Finish ? (De ? "Fertig" : "Done") : (De ? "Weiter" : "Next"))}</color>";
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

        // your own thumb and index finger, top right: only where a pinch is what to do
        bool fingers = c.Hand != Hand.None && c.Task != Task.Info && c.Task != Task.Finish;
        thumb.Show(fingers);
        finger.Show(fingers);
        fingerBack.Show(fingers);
        if (fingers)
        {
            fingerBack.Set(0.16f, 0.16f, 0.08f, FingersAt + new Vector3(0, 0, 0.001f), new Color(1, 1, 1, 0.05f));
            fingerBack.Border(new Color(1, 1, 1, 0.12f), 0.003f);
        }
    }

    Vector3 FingersAt => new Vector3(width / 2 - Pad - 0.08f, height / 2 - Pad - 0.08f, -0.002f);

    /// <summary>Thumb and index finger, top right: their gap is your real pinch, they light up once it counts.</summary>
    void DrawFingers(Card c)
    {
        if (!thumb.T.gameObject.activeSelf) return;
        float level = c.Hand == Hand.Right ? control.RightLevel : control.LeftLevel;
        var col = c.Hand == Hand.Right ? Right : Left;
        if (level > 0.8f) col = Color.Lerp(col, Color.white, 0.35f);
        float gap = 0.004f + 0.05f * (1 - Mathf.Clamp01(level)), r = 0.024f;
        var centre = FingersAt;
        thumb.Set(r * 1.15f, r * 1.15f, r * 0.575f, centre + new Vector3(-0.012f, -(gap + r) / 2, 0), col);
        finger.Set(r, r, r / 2, centre + new Vector3(0.012f, (gap + r) / 2, 0), new Color(col.r, col.g, col.b, 0.6f + 0.4f * level));
    }

    // ---------- the pictures: the menu's icons and rounded rectangles, in the area between title and hint ----------

    Ui.Rect Box(float w, float h, float r, Vector3 at, Color c, int queue = 3042)
    {
        var q = Ui.Quad(pic, "Shape", panelMaterial, queue);
        q.Set(w, h, r, at + new Vector3(0, 0, -0.001f), c);
        return q;
    }

    Renderer Icon(string name, float size, Vector3 at, Color tint)
    {
        var i = Ui.Icon(pic, name, textMaterial, size, 3044, tint);
        i.transform.localPosition = at + new Vector3(0, 0, -0.003f);
        return i;
    }

    /// <summary>A bar from a to b (an arrow's shaft, a tick's stroke).</summary>
    Ui.Rect Bar(Vector3 a, Vector3 b, float thick, Color c)
    {
        var d = b - a;
        var q = Box(d.magnitude + thick, thick, thick / 2, (a + b) / 2, c, 3043);
        q.T.localRotation = Quaternion.Euler(0, 0, Mathf.Atan2(d.y, d.x) * Mathf.Rad2Deg);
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

    /// <summary>A big pinch, opening and closing: thumb and index finger in the hand's colour.</summary>
    void Pinch(Vector3 at, Color col, float scale = 1f)
    {
        float r = 0.045f * scale;
        var th = Box(r * 1.15f, r * 1.15f, r * 0.575f, at, col);
        var fi = Box(r, r, r / 2, at, col);
        moves.Add(t =>
        {
            float closed = Mathf.SmoothStep(0, 1, Mathf.PingPong(t * 1.2f, 1f));
            float gap = 0.006f + 0.07f * scale * (1 - closed);
            th.T.localPosition = at + new Vector3(-0.02f * scale, -(gap + r) / 2, -0.001f);
            fi.T.localPosition = at + new Vector3(0.02f * scale, (gap + r) / 2, -0.001f);
            var c = closed > 0.85f ? Color.Lerp(col, Color.white, 0.4f) : col;
            th.M.color = c;
            fi.M.color = c;
        });
    }

    /// <summary>A drawn person: head and shoulders.</summary>
    void Person(Vector3 at, float s, Color c)
    {
        Box(0.07f * s, 0.07f * s, 0.035f * s, at + new Vector3(0, 0.03f * s, 0), c);
        Box(0.13f * s, 0.08f * s, 0.035f * s, at + new Vector3(0, -0.05f * s, 0), c);
    }

    /// <summary>A small copy of the menu row, with `lit` glowing (the tile to point at) and its icon.</summary>
    Ui.Rect[] MiniMenu(Vector3 at, int lit, out Renderer litIcon)
    {
        string[] names = { "mic-off", "translate", "globe", "hand", "notes", "help", "power" };
        float tw = 0.075f, th = 0.055f, g = 0.008f;
        float w = names.Length * tw + (names.Length - 1) * g + 0.02f;
        Box(w, th + 0.02f, 0.02f, at, Ui.Glass, 3041);
        var tiles = new Ui.Rect[names.Length];
        litIcon = null;
        for (int i = 0; i < names.Length; i++)
        {
            var c = at + new Vector3(-w / 2 + 0.01f + tw / 2 + i * (tw + g), 0, 0);
            tiles[i] = Box(tw, th, 0.012f, c, i == lit ? Ui.Accent : Faint);
            var ic = Icon(names[i], 0.034f, c, i == lit ? Color.white : Soft);
            if (i == lit) litIcon = ic;
        }
        return tiles;
    }

    void BuildPicture(Card c)
    {
        moves.Clear();
        if (pic != null) Destroy(pic.gameObject);
        pic = new GameObject("Picture").transform;
        pic.SetParent(root, false);
        pic.localPosition = new Vector3(0, picY, 0);
        var o = Vector3.zero;
        if (c.Picture == Picture.Notes) { NotesPicture(o); return; }
        switch (c.Task)
        {
            case Task.Language:   // the globe, and arrows to the two buttons below
            {
                var g = Icon("globe", 0.16f, o + new Vector3(0, 0.03f, 0), Color.white);
                moves.Add(t => g.transform.localRotation = Quaternion.Euler(0, 0, 8f * Mathf.Sin(t * 1.5f)));
                Arrow(o + new Vector3(-0.12f, -0.06f, 0), o + new Vector3(-0.22f, -0.13f, 0), 0.01f, Soft);
                Arrow(o + new Vector3(0.12f, -0.06f, 0), o + new Vector3(0.22f, -0.13f, 0), 0.01f, Soft);
                break;
            }
            case Task.Start:      // pinch → the Next button
            {
                Pinch(o + new Vector3(-0.08f, 0.02f, 0), Left);
                var a = o + new Vector3(0.02f, 0.02f, 0);
                Arrow(a, a + new Vector3(0.12f, 0, 0), 0.012f, Soft);
                var b = Box(0.16f, 0.06f, 0.03f, o + new Vector3(0.24f, 0.02f, 0), Ui.Button);
                moves.Add(t => b.M.color = new Color(Ui.Button.r, Ui.Button.g, Ui.Button.b, Mathf.PingPong(t * 1.2f, 1f) > 0.85f ? 1f : 0.6f));
                break;
            }
            case Task.Recenter:   // look ahead (a target), hold the left pinch: the ring fills up
            {
                var ring = o + new Vector3(0.08f, 0, 0);
                var back = Box(0.2f, 0.2f, 0.1f, ring, Color.clear);
                back.Border(Soft, 0.006f);
                Box(0.03f, 0.03f, 0.015f, ring, Color.white);
                const int n = 16;
                var beads = new Ui.Rect[n];
                for (int i = 0; i < n; i++)
                {
                    float a = Mathf.PI / 2 - i * 2 * Mathf.PI / n;
                    beads[i] = Box(0.018f, 0.018f, 0.009f, ring + new Vector3(Mathf.Cos(a), Mathf.Sin(a), 0) * 0.13f, Faint);
                }
                Pinch(o + new Vector3(-0.2f, 0, 0), Left, 0.8f);
                float heldFrom = -1;
                moves.Add(t =>
                {
                    // the beads fill while the left pinch is held, as the real hold counts (0.7 s, RobotControl)
                    if (control.LeftHeld) { if (heldFrom < 0) heldFrom = t; } else heldFrom = -1;
                    float f = done ? 1 : heldFrom < 0 ? 0 : Mathf.Clamp01((t - heldFrom) / 0.7f);
                    for (int i = 0; i < n; i++) beads[i].M.color = i < f * n ? (done ? Good : Left) : Faint;
                });
                break;
            }
            case Task.RaiseHand:  // a person raising a hand, again and again
            {
                Person(o + new Vector3(0, -0.04f, 0), 1.4f, Skin);
                var h = Icon("hand", 0.08f, o, Amber);
                moves.Add(t =>
                {
                    float up = Mathf.SmoothStep(0, 1, Mathf.PingPong(t * 0.9f, 1f));
                    h.transform.localPosition = o + new Vector3(0.11f, -0.04f + 0.15f * up, -0.003f);
                    h.transform.localRotation = Quaternion.Euler(0, 0, up > 0.95f ? 12f * Mathf.Sin(t * 12f) : 0);
                });
                break;
            }
            case Task.PickLanguage:   // the menu below, the globe tile lit, a list rising from it
            {
                var tiles = MiniMenu(o + new Vector3(0, -0.1f, 0), 2, out _);
                var lit = tiles[2];
                var listAt = lit.T.localPosition + new Vector3(0, 0.12f, 0);
                var rows = new Ui.Rect[3];
                for (int i = 0; i < 3; i++) rows[i] = Box(0.12f, 0.03f, 0.012f, listAt + new Vector3(0, 0.04f - i * 0.04f, 0), i == 1 ? Ui.Accent : Faint);
                Arrow(o + new Vector3(0.18f, 0.1f, 0), o + new Vector3(0.18f, -0.03f, 0), 0.01f, Soft);
                moves.Add(t =>
                {
                    bool open = Mathf.Repeat(t, 2.4f) > 1.2f;   // closed, then the list is open
                    foreach (var r in rows) r.Show(open);
                    lit.M.color = new Color(Ui.Accent.r, Ui.Accent.g, Ui.Accent.b, open ? 0.5f : 0.7f + 0.3f * Mathf.Sin(t * 6f));
                });
                break;
            }
            case Task.Mic:        // the menu below, the mic tile switching off and on
            {
                MiniMenu(o + new Vector3(0, -0.1f, 0), 0, out var micIcon);
                var big = Icon("mic", 0.13f, o + new Vector3(0, 0.06f, 0), Color.white);
                var off = Icon("mic-off", 0.13f, o + new Vector3(0, 0.06f, 0), new Color(0.9f, 0.28f, 0.3f));
                var texOn = Resources.Load<Texture2D>("Icons/mic");
                var texOff = Resources.Load<Texture2D>("Icons/mic-off");
                moves.Add(t =>
                {
                    bool muted = Mathf.Repeat(t, 2f) > 1f;
                    big.enabled = !muted;
                    off.enabled = muted;
                    if (micIcon != null) micIcon.sharedMaterial.mainTexture = muted ? texOff : texOn;
                });
                break;
            }
            case Task.Info:       // two people, a speech bubble above the one who speaks, its text writing itself
            {
                Person(o + new Vector3(-0.16f, -0.07f, 0), 1.1f, Skin);
                Person(o + new Vector3(0.16f, -0.07f, 0), 1.1f, Skin);
                var ring = Box(0.1f, 0.1f, 0.05f, o + new Vector3(0.16f, -0.037f, 0.001f), Color.clear);
                ring.Border(Good, 0.006f);
                var bubbleAt = o + new Vector3(0.16f, 0.09f, 0);
                Box(0.26f, 0.09f, 0.03f, bubbleAt, new Color(1, 1, 1, 0.12f));
                Icon("translate", 0.05f, bubbleAt + new Vector3(-0.09f, 0, 0), Ui.Accent);
                var l1 = Box(0.13f, 0.014f, 0.007f, bubbleAt + new Vector3(0.03f, 0.015f, 0), Color.white);
                var l2 = Box(0.09f, 0.014f, 0.007f, bubbleAt + new Vector3(0.01f, -0.015f, 0), Soft);
                moves.Add(t =>
                {
                    float f = Mathf.Clamp01(Mathf.Repeat(t, 2.5f) / 1.2f);
                    l1.T.localScale = new Vector3(0.13f * f, 0.014f, 1);
                    l2.T.localScale = new Vector3(0.09f * Mathf.Clamp01(f * 1.5f - 0.5f), 0.014f, 1);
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
                if (Ui.Christmas) Ui.Hat(pic, textMaterial, 0.12f, o + new Vector3(0.17f, 0.06f, -0.004f), 18f, 3045);
                break;
            }
        }
    }

    /// <summary>The notes: the menu's notes tile lit, a card of lines with boxes coming up from it.</summary>
    void NotesPicture(Vector3 o)
    {
        MiniMenu(o + new Vector3(0, -0.11f, 0), 4, out _);
        var card = Box(0.3f, 0.17f, 0.02f, o + new Vector3(0, 0.05f, 0), new Color(1, 1, 1, 0.1f));
        var stripe = Box(0.006f, 0.13f, 0.003f, o + new Vector3(-0.13f, 0.05f, 0), Right);
        var boxes = new Ui.Rect[3];
        var lines = new Ui.Rect[3];
        for (int i = 0; i < 3; i++)
        {
            boxes[i] = Box(0.02f, 0.02f, 0.004f, o + new Vector3(-0.1f, 0.1f - i * 0.045f, 0), Color.clear);
            boxes[i].Border(Color.white, 0.003f);
            lines[i] = Box(0.17f - i * 0.03f, 0.014f, 0.007f, o + new Vector3(-0.005f - i * 0.015f, 0.1f - i * 0.045f, 0), Color.white);
        }
        moves.Add(t =>
        {
            float f = Mathf.Repeat(t, 2.4f);   // the card comes up from the tile, line by line
            card.Show(f > 0.4f);
            stripe.Show(f > 0.4f);
            for (int i = 0; i < 3; i++) { boxes[i].Show(f > 0.6f + 0.25f * i); lines[i].Show(f > 0.6f + 0.25f * i); }
        });
    }
}
