// The app's few settings, as a column of tiles at the lower left, always visible. It stays still in the room
// (relative to straight ahead, like the notes), not on the video window, which moves whenever Reachy turns. Point at a
// tile with either hand (a dot shows where it points, its ring closes as you pinch, like the headset's own menus) and
// pinch with that hand (RobotControl); only hands pick, never the eyes. The tile pointed at gets a little lighter:
//   Mic           on / muted: on at every start; on, they hear you whenever you speak (MicSender's voice gate),
//                 and the tile lights up while you do. Replaced push to talk on 2026-11-16
//   Translate me  on / off: your voice goes to the backend, Reachy says it in the room's language (MicSender)
//   Language      "Language Deutsch": opens a short list next to it: the language the room is translated into (bubbles and notes);
//                 starts as the headset's system language
//   I want to talk  Reachy slowly waves its right antenna for 3 s, so the room sees you want the word
//   Notes         the meeting notes right in front of you, above the row, and away again (NotesPanel)
//   Help          the guided tour again (Tutorial)
//   Leave         far right and red, as in a video meeting: Reachy lies down and its motors go off, so the remote
//                 user needs nobody at the robot for it; the Curtain then offers to join again (RobotControl.Sleep /
//                 WakeUp). Until 2026-11-18 the tile was called "Reachy awake / asleep"
// Wherever a hand points and no panel shows its own cursor, a free cursor shows at the menu's distance, so the dot
// never disappears between the panels (2026-11-18: it was gone over the subtitles).
// Under the column, for a few seconds: what Reachy said for you (the backend's "me" message) or a short note
// (new meeting notes). Settings are remembered on the headset and sent again on every reconnect.

using UnityEngine;

public class QuickMenu : MonoBehaviour
{
    [System.Serializable] public class MeMsg { public string text, lang, translation, target; }

    const string TranslateKey = "translate", TargetKey = "target";
    public static readonly string[] Langs = { "de", "en", "fr", "it", "es" };
    public static readonly string[] LangNames = { "Deutsch", "English", "Français", "Italiano", "Español" };

    // A row at the foot of the picture, in the middle, below the subtitles, 1.5 m away, three quarters size.
    // It stays put while you look around and glides after you once you look clearly elsewhere, like the subtitles.
    // At the lower left it was too far out (headset test 2026-11-11); fixed in the room it covered things.
    // On the video window at 49°, 37° and 26° it was too far out or moved away when Reachy turned.
    const float DownDeg = 41f, BelowGazeDeg = 30f, Distance = 1.5f, Scale = 0.75f;
    const float GlideAwayDeg = 10f, GlidePitchDeg = 12f, GlideAfterS = 0.5f, GlideS = 0.25f, HoldS = 1f;
    const float HitPad = 0.04f, StickyS = 0.3f;   // larger hit area, and the gaze stays on a tile briefly after leaving
    const float TileW = 0.27f, TileH = 0.19f, Gap = 0.022f, Pad = 0.026f, Frame = 0.008f;
    const float RowW = 0.3f, RowH = 0.085f;
    const float ListCloseS = 3f, MeS = 6f, FlashS = 4f;
    const int MeChars = 30, MeLines = 4;
    static readonly Color Back = Ui.Glass;
    static readonly Color Tile = new Color(1, 1, 1, 0.06f);
    static readonly string[] IconNames = { "mic-off", "translate", "globe", "hand", "notes", "help", "power" };
    readonly Renderer[] icons = new Renderer[Tiles];
    static readonly Color On = new Color(0.22f, 0.74f, 0.97f, 0.9f);       // #38bdf8
    // What you point at or look at only gets a little lighter, as in the headsets' own menus (a soft highlight, no
    // colour of its own). A yellow frame, and yellow rows with dark text, jumped around with the eyes and made the
    // languages hard to read (headset test 2026-11-13).
    static readonly Color Leave = new Color(0.90f, 0.28f, 0.30f);   // #e5484d, as "end" in the Mac app
    static readonly Color HoverFill = new Color(1, 1, 1, 0.16f), HoverEdge = new Color(1, 1, 1, 0.45f);

    public RoomSound room;
    public RobotControl control;
    public Transform head;
    public Material textMaterial, panelMaterial;
    public Tutorial tutorial;
    /// <summary>Not there at all (Curtain: while Reachy gets ready there is nothing to work yet).</summary>
    public bool Hidden;

    enum Item { None = -1, Mic, Translate, Language, Talk, Notes, Help, Robot }
    /// <summary>The laptop answers, but the robot behind it does not run (e.g. a motor fault).</summary>
    bool RobotFault => control.DaemonState != null && control.DaemonState != "running" && control.DaemonState != "unreachable";
    const int Tiles = 7;

    Material text;
    Ui.Rect back, listBack;
    readonly Ui.Rect[] tiles = new Ui.Rect[Tiles], frames = new Ui.Rect[Tiles];
    readonly TextMesh[] labels = new TextMesh[Tiles], values = new TextMesh[Tiles];
    readonly Ui.Rect[] rows = new Ui.Rect[5];
    readonly TextMesh[] rowText = new TextMesh[5];
    TextMesh me;
    Vector3[] tileAt, rowAt;
    class Hover { public Item Item = Item.None; public int Row = -1; public float ItemAt, RowAt; }
    readonly Hover[] hover = { new Hover(), new Hover() };   // left, right hand
    readonly Ui.Cursor[] cursors = new Ui.Cursor[2], free = new Ui.Cursor[2];
    readonly Transform[] freeAt = new Transform[2];
    float w, h, viewYaw, viewPitch, awaySince = -1f, pitchAwaySince = -1f, pointedAt = -10f;
    bool listOpen, haveYaw, glide, glidePitch;
    float listLookedAt;
    int sentConnects = -1;
    float meUntil;
    Texture2D micOn, micOff;
    string meetingLang;   // what Reachy speaks for you, known from the first "me" message

    public bool Translate { get; private set; }
    public string Target { get; private set; }
    /// <summary>That hand points at a tile or a language: its pinch goes here (RobotControl).</summary>
    public bool Hovered(bool right) => hover[right ? 1 : 0].Item != Item.None || hover[right ? 1 : 0].Row >= 0;
    /// <summary>For the tutorial: what is pointed at and what happened.</summary>
    public bool LanguageGazed => hover[0].Item == Item.Language || hover[1].Item == Item.Language;
    public bool ListOpen => listOpen;
    public int LanguagePicks { get; private set; }
    public int MicToggles { get; private set; }
    public bool MicGazed => hover[0].Item == Item.Mic || hover[1].Item == Item.Mic;
    /// <summary>Where the row is, degrees around you: the notes and the tutorial stand above it.</summary>
    public float Heading => viewYaw;
    public float Pitch => Mathf.Max(DownDeg, viewPitch + BelowGazeDeg);
    public event System.Action NotesPressed;
    /// <summary>The notes are open (NotesPanel): the tile is lit.</summary>
    public bool NotesOpen;

    void Awake()
    {
        transform.localScale = Vector3.one * Scale;
        Place();
        text = Ui.TextMaterial(textMaterial, 3033);

        Translate = PlayerPrefs.GetInt(TranslateKey, 1) == 1;
        Target = PlayerPrefs.GetString(TargetKey, SystemLang());

        w = Tiles * TileW + (Tiles - 1) * Gap + 2 * Pad;
        h = TileH + 2 * Pad;
        back = Ui.Quad(transform, "Back", panelMaterial, 3030);
        back.Set(w, h, 0.07f, Vector3.zero, Back);
        back.Border(Ui.Edge);
        tileAt = new Vector3[Tiles];
        for (int i = 0; i < Tiles; i++)
        {
            tileAt[i] = new Vector3(-w / 2 + Pad + TileW / 2 + i * (TileW + Gap), 0, -0.001f);
            frames[i] = Ui.Quad(transform, $"Frame{i}", panelMaterial, 3031);
            frames[i].Set(TileW + 2 * Frame, TileH + 2 * Frame, 0.03f, tileAt[i], Color.clear);
            frames[i].Show(false);   // no frame any more: the tile itself gets lighter (Redraw)
            tiles[i] = Ui.Quad(transform, $"Tile{i}", panelMaterial, 3032);
            icons[i] = Ui.Icon(transform, IconNames[i], textMaterial, 0.075f, 3033, Color.white);
            icons[i].transform.localPosition = tileAt[i] + new Vector3(0, 0.032f, -0.002f);
            labels[i] = Ui.Text(transform, $"Label{i}", text, 30, 1f, TextAnchor.MiddleCenter, FontStyle.Bold);
            labels[i].transform.localPosition = tileAt[i] + new Vector3(0, -0.055f, -0.002f);
            values[i] = Ui.Text(transform, $"Value{i}", text, 64, 1f, TextAnchor.MiddleCenter, FontStyle.Bold);
            values[i].transform.localPosition = tileAt[i] + new Vector3(0, -0.025f, -0.002f);
        }

        // the language list, above the Language tile
        float listH = rows.Length * RowH + 2 * Pad * 0.6f;
        var listCentre = new Vector3(tileAt[(int)Item.Language].x, h / 2 + 0.03f + listH / 2, -0.003f);
        listBack = Ui.Quad(transform, "ListBack", panelMaterial, 3034);
        listBack.Set(RowW + 1.2f * Pad, listH, 0.04f, listCentre, Back);
        listBack.Border(Ui.Edge);
        // drawn after the list's panel (3034) and rows (3035): with the menu's text material (3033) the names lay
        // under the dark glass and came out grey
        var listText = Ui.TextMaterial(textMaterial, 3036);
        rowAt = new Vector3[rows.Length];
        for (int i = 0; i < rows.Length; i++)
        {
            rowAt[i] = listCentre + new Vector3(0, listH / 2 - Pad * 0.6f - RowH / 2 - i * RowH, -0.001f);
            rows[i] = Ui.Quad(transform, $"Row{i}", panelMaterial, 3035);
            rowText[i] = Ui.Text(transform, $"RowText{i}", listText, 44, 1f);
            rowText[i].transform.localPosition = rowAt[i] + new Vector3(0, 0, -0.002f);
        }

        me = Ui.Text(transform, "Me", text, 36, 1f, TextAnchor.LowerCenter);
        me.transform.localPosition = new Vector3(tileAt[(int)Item.Robot].x, h / 2 + 0.03f, -0.002f);   // above the right part
        me.gameObject.SetActive(false);
        for (int i = 0; i < 2; i++)
        {
            cursors[i] = new Ui.Cursor(transform, panelMaterial);
            freeAt[i] = new GameObject("Free cursor").transform;
            freeAt[i].SetParent(transform.parent, false);
            freeAt[i].localScale = Vector3.one * Scale;
            free[i] = new Ui.Cursor(freeAt[i], panelMaterial);
        }
        micOn = Resources.Load<Texture2D>("Icons/mic");
        micOff = Resources.Load<Texture2D>("Icons/mic-off");
        ShowList(false);
        Redraw();
    }


    /// <summary>Below where you look, facing the eye.</summary>
    void Place()
    {
        float yaw = head.localEulerAngles.y, pitch = Mathf.DeltaAngle(0, head.localEulerAngles.x);
        if (!haveYaw) { viewYaw = yaw; viewPitch = pitch; haveYaw = true; }
        bool hold = Time.unscaledTime - pointedAt < HoldS;
        float k = 1 - Mathf.Exp(-Time.unscaledDeltaTime / GlideS);
        float diff = Mathf.DeltaAngle(viewYaw, yaw);
        glide = Follow(diff, GlideAwayDeg, glide, ref awaySince) && !hold;
        if (glide) viewYaw += diff * k;
        float pdiff = pitch - viewPitch;
        glidePitch = Follow(pdiff, GlidePitchDeg, glidePitch, ref pitchAwaySince) && !hold;
        if (glidePitch) viewPitch += pdiff * k;
        var rot = Quaternion.Euler(Pitch, viewYaw, 0);
        transform.localPosition = head.localPosition + rot * Vector3.forward * Distance;
        transform.localRotation = rot;
    }

    static bool Follow(float diff, float awayDeg, bool gliding, ref float since)
    {
        if (Mathf.Abs(diff) > awayDeg)
        {
            if (since < 0) since = Time.unscaledTime;
            return gliding || Time.unscaledTime - since > GlideAfterS;
        }
        since = -1f;
        return gliding && Mathf.Abs(diff) >= 2f;
    }

    /// <summary>Headset language if the backend can translate into it, else English.</summary>
    static string SystemLang() => Application.systemLanguage switch
    {
        SystemLanguage.German => "de",
        SystemLanguage.French => "fr",
        SystemLanguage.Italian => "it",
        SystemLanguage.Spanish => "es",
        _ => "en",
    };

    void Update()
    {
        var backend = room.Backend;
        if (backend != null && backend.Connected && backend.Connects != sentConnects)
        {
            sentConnects = backend.Connects;
            SendLang();
            SendMeMode();
        }

        Place();
        for (int hand = 0; hand < 2; hand++)
        {
            if (XrInput.Aim(hand == 1, head) is Ray ray && !free[hand].OtherNear(ray, 4f))
            {
                freeAt[hand].SetPositionAndRotation(ray.GetPoint(Distance), Quaternion.LookRotation(ray.direction, Vector3.up));
                free[hand].Show(Vector3.zero, hand == 1 ? control.RightLevel : control.LeftLevel);
            }
            else free[hand].Hide();
        }
        transform.localScale = Hidden ? Vector3.zero : Vector3.one * Scale;
        if (Hidden)
        {
            foreach (var hv in hover) { hv.Item = Item.None; hv.Row = -1; }
            foreach (var c in cursors) c.Hide();
            return;
        }
        bool onList = false;
        for (int hand = 0; hand < 2; hand++)
        {
            bool right = hand == 1;
            var aim = XrInput.Aim(right, head);
            var p = Ui.Pick(transform, aim, head, OnSomething, out var byHand);
            var hv = hover[hand];
            var now = Item.None;
            for (int i = 0; i < Tiles; i++)
                if (Ui.Inside(p, tileAt[i], TileW + 2 * HitPad, TileH + Gap + HitPad)) now = (Item)i;
            if (now != Item.None || Time.unscaledTime - hv.ItemAt > StickyS) hv.Item = now;
            if (now != Item.None) hv.ItemAt = Time.unscaledTime;
            int row = -1;
            if (listOpen)
                for (int i = 0; i < rows.Length; i++)
                    if (Ui.Inside(p, rowAt[i], RowW + 2 * HitPad, RowH)) row = i;
            if (row >= 0 || Time.unscaledTime - hv.RowAt > StickyS) hv.Row = listOpen ? row : -1;
            if (row >= 0) hv.RowAt = Time.unscaledTime;
            onList |= hv.Row >= 0 || hv.Item == Item.Language;

            // the cursor, only for a real hand ray and only on the menu
            bool onMenu = byHand is Vector3 q && (Ui.Inside(q, Vector3.zero, w + 0.1f, h + 0.1f)
                                             || listOpen && Ui.Inside(q, rowAt[2], RowW + 0.15f, rows.Length * RowH + 0.1f));
            if (aim != null && onMenu) pointedAt = Time.unscaledTime;
            if (aim != null && onMenu) cursors[hand].Show(byHand.Value, right ? control.RightLevel : control.LeftLevel);
            else cursors[hand].Hide();
        }
        if (listOpen)
        {
            if (onList) listLookedAt = Time.unscaledTime;
            else if (Time.unscaledTime - listLookedAt > ListCloseS) ShowList(false);
        }
        if (me.gameObject.activeSelf && Time.unscaledTime > meUntil) me.gameObject.SetActive(false);
        Redraw();
    }

    /// <summary>Is that point on a tile, or on a language while the list is open?</summary>
    bool OnSomething(Vector3? p)
    {
        for (int i = 0; i < Tiles; i++)
            if (Ui.Inside(p, tileAt[i], TileW + 2 * HitPad, TileH + Gap + HitPad)) return true;
        if (listOpen)
            for (int i = 0; i < rows.Length; i++)
                if (Ui.Inside(p, rowAt[i], RowW + 2 * HitPad, RowH)) return true;
        return false;
    }

    /// <summary>A pinch of the hand that points at a tile or a language.</summary>
    public void Select(bool right)
    {
        var hv = hover[right ? 1 : 0];
        if (hv.Row >= 0)
        {
            Target = Langs[hv.Row];
            PlayerPrefs.SetString(TargetKey, Target);
            PlayerPrefs.Save();
            SendLang();
            ShowList(false);
            LanguagePicks++;
            Debug.Log($"[menu] language {Target}");
            return;
        }
        switch (hv.Item)
        {
            case Item.Mic:
                control.ToggleMute();
                MicToggles++;
                break;
            case Item.Translate:
                Translate = !Translate;
                PlayerPrefs.SetInt(TranslateKey, Translate ? 1 : 0);
                PlayerPrefs.Save();
                SendMeMode();
                Debug.Log($"[menu] translate {(Translate ? "on" : "off")}");
                break;
            case Item.Language:
                ShowList(!listOpen);
                break;
            case Item.Talk:
                if (control.Waving) control.StopWaving();
                else control.WantToTalk();
                break;
            case Item.Notes:
                if (tutorial == null || !tutorial.Open) NotesPressed?.Invoke();
                break;
            case Item.Robot:
                if (RobotFault) control.RestartDaemon();
                else if (control.Asleep) control.WakeUp();
                else control.Sleep();
                Debug.Log($"[menu] reachy {(RobotFault ? "restart" : control.Asleep ? "leave: to sleep" : "join: wake up")}");
                break;
            case Item.Help:
                if (tutorial != null && !tutorial.Open) tutorial.Show();
                break;
        }
    }

    void ShowList(bool on)
    {
        listOpen = on;
        listLookedAt = Time.unscaledTime;
        listBack.Show(on);
        foreach (var r in rows) r.Show(on);
        foreach (var t in rowText) t.gameObject.SetActive(on);
    }

    void SendLang()
    {
        if (room.Backend == null) return;
        // what Reachy speaks stays "auto": the language most spoken in the room (backend/README.md)
        room.Backend.Send($"{{\"type\": \"lang\", \"meeting\": \"auto\", \"target\": \"{Target}\"}}");
    }

    /// <summary>Translate me: Reachy says your words; else it plays your voice and the backend only transcribes it.</summary>
    void SendMeMode()
    {
        if (room.Backend == null) return;
        room.Backend.Send($"{{\"type\": \"me_mode\", \"speak\": {(Translate ? "true" : "false")}}}");
    }

    /// <summary>What Reachy just said for you (from CaptionView).</summary>
    public void ShowMe(MeMsg m)
    {
        bool translated = !string.IsNullOrEmpty(m.translation);
        meetingLang = m.target;
        if (!translated) return;   // Reachy said your words as they are: the "You" subtitle already shows them
        var said = translated ? m.translation : m.text;
        var arrow = translated ? $"{m.lang}→{m.target}" : m.lang;
        me.text = $"<color=#9ca3af>Reachy ({arrow}):</color>\n"
                  + string.Join("\n", CaptionView.Wrap(CaptionView.Escape(said), MeChars, MeLines));
        me.gameObject.SetActive(true);
        meUntil = Time.unscaledTime + MeS;
    }

    /// <summary>A short note in the same place, e.g. new meeting notes (NotesPanel).</summary>
    public void Flash(string message)
    {
        me.text = $"<color=#ff9500>{message}</color>";
        me.gameObject.SetActive(true);
        meUntil = Time.unscaledTime + FlashS;
    }

    void Redraw()
    {
        bool de = Ui.German;
        int lang = System.Array.IndexOf(Langs, Target);
        // one line under each icon; the value arrays stay empty (the look of 2026-11-11: icon + line, glass, fine edge)
        string soft = Ui.SoftHex;
        labels[0].text = control.Muted ? $"Mic <color={soft}>{(de ? "stumm" : "muted")}</color>"
            : $"Mic <color={Ui.AccentHex}>{(de ? "an" : "on")}</color>";
        icons[0].sharedMaterial.mainTexture = control.Muted ? micOff : micOn;
        labels[1].text = "Translate me" + (Translate   // the tutorial's name for it, in both languages
            ? $" <color={Ui.AccentHex}>{(de ? "an" : "on")}{(meetingLang != null ? " → " + meetingLang.ToUpper() : "")}</color>"
            : $" <color={soft}>{(de ? "aus" : "off")}</color>");
        labels[2].text = $"<color={soft}>{(de ? "Sprache" : "Language")}</color> " + (lang >= 0 ? LangNames[lang] : Target.ToUpper());
        labels[3].text = control.Waving ? (de ? "Stopp" : "Stop") : de ? "Wortmeldung" : "Raise hand";
        labels[(int)Item.Notes].text = de ? "Notizen" : "Notes";
        labels[(int)Item.Robot].text = control.Restarting ? (de ? "startet neu …" : "restarting …")
            : RobotFault ? $"<color=#ff9500>{(de ? "Fehler: neu starten" : "error: restart")}</color>"
            : control.GoingToSleep || control.Waking ? "Reachy …"
            : control.Asleep ? (de ? "Beitreten" : "Join")
            : control.IsFollowing ? (de ? "Verlassen" : "Leave")
            : $"Reachy <color={soft}>{(de ? "nicht da" : "not there")}</color>";
        labels[(int)Item.Help].text = de ? "Hilfe" : "Help";
        for (int i = 0; i < Tiles; i++)
        {
            var item = (Item)i;
            bool on = item == Item.Mic && !control.Muted || item == Item.Translate && Translate || item == Item.Talk && control.Waving
                      || item == Item.Notes && NotesOpen;
            bool look = hover[0].Item == item || hover[1].Item == item;
            bool lit = look || item == Item.Mic && control.Speaking;   // the mic tile also lights up while you speak
            tiles[i].Set(TileW, TileH, 0.04f, tileAt[i],
                on ? new Color(Ui.Accent.r, Ui.Accent.g, Ui.Accent.b, lit ? 0.32f : 0.2f) : look ? HoverFill : Tile);
            tiles[i].Border(on ? Ui.Accent : look ? HoverEdge : new Color(1, 1, 1, 0.12f), 0.003f);
            icons[i].sharedMaterial.color = on ? Ui.Accent : Color.white;
            if (item == Item.Robot && control.IsFollowing && !RobotFault)   // leaving is red, as in a video meeting
            {
                tiles[i].Set(TileW, TileH, 0.04f, tileAt[i], new Color(Leave.r, Leave.g, Leave.b, look ? 0.75f : 0.5f));
                tiles[i].Border(Leave, 0.003f);
            }
        }
        if (!listOpen) return;
        for (int i = 0; i < rows.Length; i++)
        {
            bool current = i == lang, look = hover[0].Row == i || hover[1].Row == i;
            // white text on every row; the current language has the same blue tint and edge as a tile that is on
            // (white on the full blue could not be read)
            rows[i].Set(RowW, RowH - 0.01f, 0.02f, rowAt[i],
                current ? new Color(Ui.Accent.r, Ui.Accent.g, Ui.Accent.b, look ? 0.32f : 0.2f) : look ? HoverFill : Tile);
            rows[i].Border(current ? Ui.Accent : look ? HoverEdge : Color.clear, 0.003f);
            rowText[i].text = current ? $"<b>{LangNames[i]}</b>" : LangNames[i];
        }
    }
}
