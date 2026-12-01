// Interactive guided tour on the first start. Reachy stays still meanwhile (RobotControl: no wake-up, no following,
// mic to nobody): you practise each gesture and the card tells you when it worked. The two dots on the card are your
// real thumb and index finger (pinch strength from the hand tracking), so you see the pinch being recognised.
// Cards: the app's language (Deutsch / English, two buttons; Ui.German), welcome, straight ahead (hold left), raise your hand, menu + language (look + pinch left), mic (switch it on), translation,
// meeting notes, ready. The card stands on the menu row, right in front of you, and goes along with it (QuickMenu).
// Opened again from Help in the menu. Until the language is chosen: German if the headset is German, else English.

using UnityEngine;

public class Tutorial : MonoBehaviour
{
    const string DoneKey = "tutorial";
    const float Distance = 1.5f;         // m in front of the eye
    const float BottomDeg = -9f;         // the card's lower edge, degrees above the horizon: just above the menu's language list
    const float BodyScale = 0.7f, TitleScale = 0.95f;
    const int BodyChars = 42;
    const float Pad = 0.06f, StripH = 0.012f, Dot = 0.018f, Illus = 0.14f;
    static readonly Color Panel = Ui.Season(new Color(0.08f, 0.11f, 0.17f, 0.97f), new Color(0.18f, 0.06f, 0.08f, 0.97f));
    static readonly Color Left = new Color(0.22f, 0.74f, 0.97f);           // #38bdf8
    static readonly Color Right = new Color(1f, 0.58f, 0f);                // #ff9500
    static readonly Color Good = new Color(0.29f, 0.87f, 0.5f);            // #4ade80
    static readonly Color DotOff = new Color(1, 1, 1, 0.25f);

    enum Task { Language, Start, Recenter, RaiseHand, PickLanguage, Mic, Info, Finish }
    enum Hand { None, Left, Right }

    class Card
    {
        public Task Task;
        public Hand Hand;
        public string Title, Body, Footer;
        public float DoneS = 1.6f;   // how long the "well done" stays before the next card
    }

    public RobotControl control;
    public QuickMenu menu;
    public NotesPanel notes;
    public Transform head;
    public Material textMaterial, panelMaterial;

    Card[] cards;
    int index = -1;
    Transform root;
    TextMesh title, body, hint, footer;
    Ui.Rect panel, strip, thumb, finger, skipBtn, nextBtn, hintBox, fingerBack;
    TextMesh skipText, nextText, stepText;
    Vector3 skipAt, nextAt;
    readonly bool[] onSkip = new bool[2], onNext = new bool[2];   // per hand: left, right
    readonly Ui.Cursor[] cursors = new Ui.Cursor[2];
    const float BtnW = 0.3f, BtnH = 0.075f;
    Ui.Rect[] dots;
    float width, height;
    string hintText;
    bool done;
    float doneAt;
    int picksAtStart, togglesAtStart;

    public bool Open => index >= 0;
    /// <summary>This card's task is the held left pinch (RobotControl counts the time).</summary>
    public bool WantsHold => Open && cards[index].Task == Task.Recenter;
    static bool De => Ui.German;

    void Awake()
    {
        cards = Cards();
        var text = Ui.TextMaterial(textMaterial, 3043);
        root = new GameObject("Card").transform;
        root.SetParent(transform, false);
        panel = Ui.Quad(root, "Panel", panelMaterial, 3040);
        strip = Ui.Quad(root, "Strip", panelMaterial, 3041);
        thumb = Ui.Quad(root, "Thumb", panelMaterial, 3042);
        finger = Ui.Quad(root, "Finger", panelMaterial, 3042);
        dots = new Ui.Rect[cards.Length];
        for (int i = 0; i < dots.Length; i++) dots[i] = Ui.Quad(root, $"Dot{i}", panelMaterial, 3041);
        title = Ui.Text(root, "Title", text, 64, TitleScale, TextAnchor.UpperLeft, FontStyle.Bold);
        body = Ui.Text(root, "Body", text, 52, BodyScale, TextAnchor.UpperLeft);
        hint = Ui.Text(root, "Hint", text, 52, BodyScale, TextAnchor.UpperLeft, FontStyle.Bold);
        footer = Ui.Text(root, "Footer", text, 46, BodyScale, TextAnchor.UpperLeft);
        hintBox = Ui.Quad(root, "HintBox", panelMaterial, 3041);
        fingerBack = Ui.Quad(root, "FingerBack", panelMaterial, 3041);
        stepText = Ui.Text(root, "Step", text, 40, BodyScale, TextAnchor.MiddleRight);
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

    static Card[] Cards() => De
        ? new[]
        {
            new Card { Task = Task.Language, Hand = Hand.Left, Title = "Sprache · Language",
                Body = "In welcher Sprache soll die App mit dir sprechen? Zeig mit einer Hand auf eine der beiden Sprachen und führe Daumen und Zeigefinger zusammen.\n\nWhich language should the app use? Point at one of the two with one hand and bring thumb and index finger together.",
                Footer = "Deutsch / English" },
            new Card { Task = Task.Start, Hand = Hand.Left, Title = "Willkommen bei Reachy Meetings",
                Body = "Du sitzt gleich durch Reachy mit am Tisch. Bedient wird alles mit einer Geste: Daumen und Zeigefinger zusammen, ein «Pinch». Reachy macht sich währenddessen bereit.",
                Footer = "Auf «Weiter» zeigen und pinchen" },
            new Card { Task = Task.Recenter, Hand = Hand.Left, Title = "Geradeaus festlegen",
                Body = "Schau dorthin, wo für dich «geradeaus» sein soll, und halte links Daumen und Zeigefinger 1 bis 2 Sekunden zusammen, bis die Karte grün wird. Das geht später jederzeit wieder.",
                Footer = "Links pinchen und 1 bis 2 Sekunden halten" },
            new Card { Task = Task.RaiseHand, Hand = Hand.None, Title = "Wortmeldung und Reaktionen",
                Body = "Heb eine Hand über den Kopf: Reachy winkt dann im Raum, damit alle sehen, dass du etwas sagen willst. Daumen hoch, Daumen runter, Nicken und Kopfschütteln zeigt Reachy mit seinen Antennen. Probier das Hand heben jetzt.",
                Footer = "Eine Hand über den Kopf heben" },
            new Card { Task = Task.PickLanguage, Hand = Hand.Left, DoneS = 2.5f, Title = "Menü: Sprache des Meetings",
                Body = "Unten am Bild ist das Menü. Die dritte Kachel, mit der Weltkugel, heisst «Sprache» und zeigt daneben die gewählte Sprache: In diese wird übersetzt, was im Raum gesagt wird. Zeig mit einer Hand darauf: Ein Punkt zeigt, wohin du zeigst. Wird die Kachel heller, pinche mit dieser Hand und wähle dann eine Sprache aus der Liste.",
                Footer = "Auf die Kachel mit der Weltkugel zeigen, pinchen, Sprache wählen" },
            new Card { Task = Task.Mic, Hand = Hand.Left, DoneS = 2.5f, Title = "Sprechen",
                Body = "Ganz links im Menü ist dein Mikrofon. Es ist an: Man hört dich, sobald du sprichst. Zeig darauf und pinche, um es stumm zu schalten, und nochmals, um es wieder einzuschalten (die Übung bleibt still).",
                Footer = "Auf «Mic» zeigen, pinchen" },
            new Card { Task = Task.Info, Hand = Hand.Left, Title = "Übersetzung",
                Body = "Was im Raum gesagt wird, erscheint als Sprechblase über der Person, in deiner Sprache. Ist «Translate me» an (im Menü), sagt Reachy deine Sätze übersetzt in der Sprache des Raums. Ist es aus, hört man deine eigene Stimme.",
                Footer = "«Weiter»" },
            new Card { Task = Task.Info, Hand = Hand.Left, Title = "Meeting-Notizen",
                Body = "«Notizen» im Menü holt die Notizen direkt vor dich: laufend die Zusammenfassung, wer was bis wann erledigt, und die nächsten Schritte. Nochmals darauf pinchen blendet sie wieder aus.",
                Footer = "«Weiter»" },
            new Card { Task = Task.Finish, Hand = Hand.Left, Title = "Bereit",
                Body = "Das war's. Diese Anleitung findest du jederzeit unter «Hilfe» im Menü.",
                Footer = "«Fertig»: los geht's" },
        }
        : new[]
        {
            new Card { Task = Task.Language, Hand = Hand.Left, Title = "Sprache · Language",
                Body = "In welcher Sprache soll die App mit dir sprechen? Zeig mit einer Hand auf eine der beiden Sprachen und führe Daumen und Zeigefinger zusammen.\n\nWhich language should the app use? Point at one of the two with one hand and bring thumb and index finger together.",
                Footer = "Deutsch / English" },
            new Card { Task = Task.Start, Hand = Hand.Left, Title = "Welcome to Reachy Meetings",
                Body = "You are about to sit at the table through Reachy. Everything works with one gesture: thumb and index finger together, a \"pinch\". Reachy gets ready meanwhile.",
                Footer = "Point at \"Next\" and pinch" },
            new Card { Task = Task.Recenter, Hand = Hand.Left, Title = "Set straight ahead",
                Body = "Look where \"straight ahead\" should be for you and keep your left thumb and index finger together for 1 to 2 seconds, until the card turns green. You can do this again any time.",
                Footer = "Pinch left and hold for 1 to 2 seconds" },
            new Card { Task = Task.RaiseHand, Hand = Hand.None, Title = "Asking for the word, reactions",
                Body = "Raise a hand above your head: Reachy then waves in the room, so everyone sees you want to say something. Thumbs up, thumbs down, a nod and a head shake are shown by Reachy's antennas. Try raising your hand now.",
                Footer = "Raise a hand above your head" },
            new Card { Task = Task.PickLanguage, Hand = Hand.Left, DoneS = 2.5f, Title = "Menu: the meeting's language",
                Body = "The menu is at the foot of the picture. The third tile, with the globe, is called \"Language\" and shows the chosen language next to it: what is said in the room is translated into it. Point at it with one hand: a dot shows where you point. Once the tile lights up, pinch with that hand, then pick a language from the list.",
                Footer = "Point at the tile with the globe, pinch, pick a language" },
            new Card { Task = Task.Mic, Hand = Hand.Left, DoneS = 2.5f, Title = "Talking",
                Body = "On the far left of the menu is your mic. It is on: they hear you whenever you speak. Point at it and pinch to mute it, and again to switch it back on (the practice stays silent).",
                Footer = "Point at \"Mic\", pinch" },
            new Card { Task = Task.Info, Hand = Hand.Left, Title = "Translation",
                Body = "What is said in the room appears as a speech bubble above the person, in your language. With \"Translate me\" on (in the menu), Reachy says your sentences in the room's language. With it off, they hear your own voice.",
                Footer = "\"Next\"" },
            new Card { Task = Task.Info, Hand = Hand.Left, Title = "Meeting notes",
                Body = "\"Notes\" in the menu brings the notes right in front of you: a live summary, who does what by when, and the next steps. Pinch it again to put them away.",
                Footer = "\"Next\"" },
            new Card { Task = Task.Finish, Hand = Hand.Left, Title = "Ready",
                Body = "That's it. You find this guide again under \"Help\" in the menu.",
                Footer = "\"Done\": off you go" },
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
        Redraw();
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
                Succeed(De ? "Gesetzt: Das ist jetzt geradeaus." : "Set: this is straight ahead now.");
                break;
            case Task.PickLanguage:
            case Task.Mic:
                Hint(De ? "Zeig dazu auf das Menü unten am Bild." : "Point at the menu at the foot of the picture for this.");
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
                    Succeed(De ? "Das Mikro ist wieder an: Im Meeting hört man dich, sobald du sprichst."
                               : "The mic is on again: in the meeting they hear you whenever you speak.");
                else if (control.Muted)
                    Hint(De ? "Stumm: Jetzt hört dich niemand. Pinche nochmals darauf, um es wieder einzuschalten."
                            : "Muted: now nobody hears you. Pinch it again to switch it back on.");
                else if (menu.MicGazed) Hint(De ? "Genau, jetzt pinchen." : "That's it, now pinch.");
                break;
            case Task.PickLanguage:
                if (menu.LanguagePicks > picksAtStart)
                {
                    int i = System.Array.IndexOf(QuickMenu.Langs, menu.Target);
                    var name = i >= 0 ? QuickMenu.LangNames[i] : menu.Target;
                    Succeed(De ? $"Gut! Sprechblasen und Notizen kommen jetzt auf {name}." : $"Good! Bubbles and notes now come in {name}.");
                }
                else if (menu.ListOpen) Hint(De ? "Zeig auf deine Sprache und pinche." : "Point at your language and pinch.");
                else if (menu.LanguageGazed) Hint(De ? "Genau, jetzt pinchen." : "That's it, now pinch.");
                break;
            case Task.RaiseHand:
                if (XrInput.HandRaised)
                    Succeed(De ? "Gesehen! Im Meeting winkt Reachy jetzt drei Sekunden." : "Seen! In the meeting Reachy now waves for three seconds.");
                break;
        }
    }

    void Redraw()
    {
        var c = cards[index];
        title.text = CaptionView.Escape(c.Title);
        body.text = "<color=#cbd5e1>" + Wrap(c.Body) + "</color>";
        var good = done ? "#4ade80" : "#facc15";
        hint.text = hintText == null ? "" : $"<color={good}>{Wrap(hintText)}</color>";
        var line = c.Task == Task.Finish && control.IsFollowing ? (De ? "«Fertig»: weiter mit Reachy" : "\"Done\": back to Reachy") : c.Footer;
        var col = c.Hand == Hand.Right ? "#ff9500" : "#38bdf8";
        footer.text = done ? "" : $"<color={col}><b>{CaptionView.Escape(line)}</b></color>";

        var tb = Ui.Size(title);
        var bb = Ui.Size(body);
        var hb = hintText == null ? Vector3.zero : Ui.Size(hint);
        var fb = done ? Vector3.zero : Ui.Size(footer);
        float illus = c.Hand == Hand.None ? 0 : Illus;
        width = Mathf.Max(0.8f, Mathf.Max(tb.x + illus, Mathf.Max(bb.x, Mathf.Max(hb.x, fb.x))) + 2 * Pad);
        float gap = 0.03f, dotsH = Dot + gap;
        height = Pad + dotsH + tb.y + gap + bb.y + (hintText == null ? 0 : gap + hb.y) + (done ? 0 : gap * 1.5f + fb.y)
                 + (hintText == null ? 0 : 0.04f) + gap * 2 + BtnH + Pad;
        skipAt = new Vector3(-width / 2 + Pad + BtnW / 2, -height / 2 + Pad + BtnH / 2, -0.001f);
        nextAt = new Vector3(width / 2 - Pad - BtnW / 2, -height / 2 + Pad + BtnH / 2, -0.001f);
        bool pick = c.Task == Task.Language;
        skipText.text = $"<color=#cbd5e1>{(pick ? "Deutsch" : De ? "Überspringen" : "Skip")}</color>";
        nextText.text = pick ? "<color=#cbd5e1>English</color>"
            : $"<color={Ui.ButtonInkHex}>{(c.Task == Task.Finish ? (De ? "Fertig" : "Done") : (De ? "Weiter" : "Next"))}</color>";
        skipText.transform.localPosition = skipAt + new Vector3(0, 0, -0.002f);
        nextText.transform.localPosition = nextAt + new Vector3(0, 0, -0.002f);

        float left = -width / 2 + Pad, y = height / 2 - Pad;
        panel.Set(width, height, 0.07f, Vector3.zero, Panel);
        panel.Border(Ui.Edge);
        strip.Show(false);   // the look of 2026-11-11 has no bar at the top: the dots say where you are
        stepText.text = $"<color={Ui.SoftHex}>{index + 1} {(De ? "von" : "of")} {cards.Length}</color>";
        stepText.transform.localPosition = new Vector3(width / 2 - Pad, y - Dot / 2 - 0.012f, -0.002f);
        // the hint on a tinted box: amber while it guides, green once the step is done
        var tint = done ? Good : new Color(0.98f, 0.8f, 0.08f);
        hintBox.Show(hintText != null);
        fingerBack.Show(c.Hand != Hand.None);
        if (c.Hand != Hand.None)
        {
            fingerBack.Set(0.16f, 0.16f, 0.08f, new Vector3(width / 2 - Pad - 0.05f, height / 2 - Pad - 0.1f, -0.001f), new Color(1, 1, 1, 0.05f));
            fingerBack.Border(new Color(1, 1, 1, 0.12f), 0.003f);
        }
        float x = left;
        for (int i = 0; i < dots.Length; i++)   // progress: the current card is a wider pill
        {
            float w = i == index ? Dot * 2.4f : Dot;
            dots[i].Set(w, Dot, Dot / 2, new Vector3(x + w / 2, y - Dot / 2 - 0.012f, -0.001f),
                i < index || i == index && done ? Good : i == index ? Color.white : DotOff);
            x += w + Dot * 0.8f;
        }
        y -= dotsH + 0.012f;
        title.transform.localPosition = new Vector3(left, y, -0.002f);
        y -= tb.y + gap;
        body.transform.localPosition = new Vector3(left, y, -0.002f);
        y -= bb.y + gap;
        if (hintText != null)
        {
            y -= 0.02f;
            hintBox.Set(width - 2 * Pad, hb.y + 0.045f, 0.03f, new Vector3(0, y - hb.y / 2, -0.001f), new Color(tint.r, tint.g, tint.b, 0.14f));
            hintBox.Border(new Color(tint.r, tint.g, tint.b, 0.5f), 0.003f);
        }
        hint.transform.localPosition = new Vector3(left + 0.02f, y, -0.002f);
        if (hintText != null) y -= hb.y + 0.02f + gap * 1.5f;
        footer.transform.localPosition = new Vector3(left, y, -0.002f);

        thumb.Show(c.Hand != Hand.None);
        finger.Show(c.Hand != Hand.None);
    }

    static string Wrap(string s) => string.Join("\n", System.Linq.Enumerable.Select(s.Split('\n'),
        line => string.Join("\n", CaptionView.Wrap(CaptionView.Escape(line), BodyChars, int.MaxValue))));

    /// <summary>Thumb and index finger, top right: their gap is your real pinch, they light up once it counts.</summary>
    void DrawFingers(Card c)
    {
        if (c.Hand == Hand.None) return;
        float level = c.Hand == Hand.Right ? control.RightLevel : control.LeftLevel;
        var col = c.Hand == Hand.Right ? Right : Left;
        if (level > 0.8f) col = Color.Lerp(col, Color.white, 0.35f);
        float gap = 0.004f + 0.05f * (1 - Mathf.Clamp01(level)), r = 0.024f;
        var centre = new Vector3(width / 2 - Pad - 0.05f, height / 2 - Pad - 0.1f, -0.002f);
        thumb.Set(r * 1.15f, r * 1.15f, r * 0.575f, centre + new Vector3(-0.012f, -(gap + r) / 2, 0), col);
        finger.Set(r, r, r / 2, centre + new Vector3(0.012f, (gap + r) / 2, 0), new Color(col.r, col.g, col.b, 0.6f + 0.4f * level));
    }
}
