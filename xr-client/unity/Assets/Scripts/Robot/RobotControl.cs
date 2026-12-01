// Reachy follows the user's head. Starts by itself once the app has the robot: wake if needed, take the current head
// direction as "straight ahead", follow. The mic is open unless muted (the mic tile in the QuickMenu, muted at every
// start; MicSender sends only while you speak). Hands: a right pinch works a menu tile or the notes; a left pinch held for 0.7 s recenters, or skips the room scan while it runs; a short one, while you look
// at an entry of the QuickMenu, switches that; on the notes card's handle, drags it; while the Tutorial is open, it
// goes to the tutorial, and Reachy neither follows nor hears you (practice): it wakes up and scans the room meanwhile
// (RoomPanorama, behind the Curtain), then waits looking straight ahead; closing the tutorial recenters. Reachy only turns
// across its front half (YawRange): a user turning all the way round does not drag it round its cables.

using System.Collections;
using System.Globalization;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.Networking;

public class RobotControl : MonoBehaviour
{
    enum Mode { Idle, Waking, Following }

    const float PressLevel = 0.8f, ReleaseLevel = 0.5f;
    // Recentering and skipping the scan need the left pinch held this long: a short left pinch happens by accident
    // (headset test 2026-11-11: nine recenters in eleven seconds, and the scan skipped, while aiming at the menu)
    const float RecenterHoldS = 0.7f;
    const double SleepPitchDeg = 18;   // measured pitch above this = still in the sleep pose (see robot.js wake())
    const float MoveTimeoutS = 8f;
    // adb ... -e sweep 1: bench test without a person: slow yaw sweep, see VideoWindow's recording
    const float SweepS = 24f, SweepPeriodS = 4f, SweepYawDeg = 30f;

    public RobotVideo video;
    public Transform head;
    public QuickMenu menu;
    public Tutorial tutorial;
    public NotesPanel notes;
    public SharePanel share;
    public Curtain curtain;
    public Pairing pairing;
    /// <summary>The poster study (StudyGame.cs), only when it is switched on; null otherwise.</summary>
    public StudyGame study;

    readonly Recenter recenter = new Recenter();
    InputAction rightPress, recenterPress;
    DaemonClient daemon;
    HeadMirror mirror = new HeadMirror();
    readonly HeadModel headModel = new HeadModel();
    readonly WantToTalk wantToTalk = new WantToTalk();
    readonly Reaction reaction = new Reaction();
    /// <summary>How much the user smiles, 0..1 (FaceInput, when the headset gives it).</summary>
    public float Smile { get; set; }
    NodShake nodShake = new NodShake();
    HeadTarget lastSent;
    Mode mode = Mode.Idle;
    bool recenterDown, started, skip, wasPaused;
    bool rightDown;
    bool leftUsed;             // this left pinch already did something
    float leftSince;
    float restartUntil;
    int misses;
    [System.Serializable] class DaemonStatus { public string state, error; }
    int sent, sentAtMark;
    float markAt;
    float sendHz;
    string note = "";
    bool sweep;
    float sweepAt = -1f;

    public string Summary { get; private set; } = "";
    public bool IsFollowing => mode == Mode.Following;
    public bool Waking => mode == Mode.Waking;
    /// <summary>"I want to talk": Reachy slowly waves its right antenna for 3 s (menu tile).</summary>
    public bool Waving => wantToTalk.Active(Time.unscaledTimeAsDouble);

    public void WantToTalk()
    {
        if (mode != Mode.Following) return;
        wantToTalk.Trigger(Time.unscaledTimeAsDouble);
        Debug.Log("[control] I want to talk");
    }

    /// <summary>The menu tile again while Reachy waves: it stops.</summary>
    public void StopWaving()
    {
        wantToTalk.Stop(Time.unscaledTimeAsDouble);
        Debug.Log("[control] wave stopped");
    }
    /// <summary>Sent to sleep from the menu: stays asleep until WakeUp().</summary>
    public bool Asleep { get; private set; }
    public bool GoingToSleep { get; private set; }
    /// <summary>The daemon's own word on the robot, asked every 2 s: "running", "error", ..., "unreachable" (no
    /// answer from the laptop), null before the first answer. DaemonError: its message, e.g. a motor fault.</summary>
    public string DaemonState { get; private set; }
    public string DaemonError { get; private set; }
    /// <summary>While unreachable, what the laptop's gateway answered: 401 = it does not know this headset's token,
    /// 502 = it is there but the daemon behind it is not, 0 = no answer at all.</summary>
    public long LaptopAnswer { get; private set; }
    public bool Restarting => Time.unscaledTime < restartUntil;
    /// <summary>Mic open: not muted, and not in the tutorial (practice). MicSender still sends only while you speak.</summary>
    public bool MicOn => !Muted && !Paused;
    /// <summary>The mic tile. On (not muted) at every start. Muting only stops your voice going out: room sound,
    /// captions and translation in the headset go on as they are.</summary>
    public bool Muted { get; private set; }
    /// <summary>You are speaking into the open mic (MicSender's voice gate): the "You ●" line, the tile lights up.</summary>
    public bool Speaking { get; set; }

    public void ToggleMute()
    {
        Muted = !Muted;
        Debug.Log($"[control] mic {(Muted ? "muted" : "open")}");
    }
    /// <summary>Pinch strength 0..1, for the tutorial's live view of the fingers.</summary>
    public float RightLevel { get; private set; }
    public float LeftLevel { get; private set; }
    /// <summary>Left pinch held, for dragging the notes card.</summary>
    public bool LeftHeld => recenterDown;
    public bool RightHeld => rightDown;
    bool Paused => tutorial != null && tutorial.Open;   // the tutorial is practice: Reachy stays still meanwhile
    /// <summary>Set by the room scan: where to look instead of following the head.</summary>
    public RobotAngles? Override { get; set; }
    public bool Sweeping => sweep && sweepAt >= 0;
    public Recenter Frame => recenter;
    /// <summary>The poster study runs (StudyGame): no nod / head shake and no raised hand or thumbs, they hold the head
    /// still or wave the antennas mid-task.</summary>
    public bool StudyMode { get; set; }
    /// <summary>Every target waits this long before it goes to the daemon: the study's fixed stand-in for the network of
    /// a real remote meeting (docs/study.md). 0 = as always. Commanded / Modelled record a target when it is sent, so the
    /// world-locked window (VideoWindow) stays right.</summary>
    public double ExtraLagS { get; set; }
    readonly DelayLine<HeadTarget> delayed = new DelayLine<HeadTarget>();
    public Quat HeadRotation => HeadNow();
    public DaemonClient Daemon => daemon;
    /// <summary>What we commanded, for comparing with the measured pose (VideoWindow).</summary>
    public PoseHistory Commanded { get; } = new PoseHistory();
    /// <summary>The command through the head's mechanical play: where the head should end up, for the video window.</summary>
    public PoseHistory Modelled { get; } = new PoseHistory();

    void Awake()
    {
        rightPress = Press("Pick", "RightHand");
        recenterPress = Press("Recenter", "LeftHand");
        sweep = RobotVideo.ReadIntentExtra("sweep") == "1";
    }

    static InputAction Press(string name, string hand)
    {
        var action = new InputAction(name, InputActionType.Value, expectedControlType: "Axis");
        action.AddBinding($"<HandInteraction>{{{hand}}}/pinchValue");
        action.AddBinding($"<XRController>{{{hand}}}/trigger");
        action.Enable();
        return action;
    }

    void OnDestroy()
    {
        rightPress.Dispose();
        recenterPress.Dispose();
        daemon?.Dispose();
    }

    /// <summary>True once after a left pinch during the scan.</summary>
    public bool ConsumeSkip()
    {
        bool s = skip;
        skip = false;
        return s;
    }

    Quat HeadNow()
    {
        var q = head.localRotation;
        return Quat.FromUnity(q.x, q.y, q.z, q.w);
    }

    void Update()
    {
        if (daemon == null)
        {
            if (video.Laptop == null) { HandlePress(); return; }   // no laptop yet: the tutorial and the pairing pad still take pinches
            daemon = new DaemonClient(() => video.Laptop);
            video.LaptopChanged += daemon.Restart;
            StartCoroutine(Health());
        }
        HandlePress();
        if (sweep && sweepAt < 0 && daemon.TargetConnected && daemon.Latest != null)
        {
            sweepAt = Time.unscaledTime;
            mirror = new HeadMirror();
            mode = Mode.Following;
        }
        if (wasPaused && !Paused && mode == Mode.Following) Recenter();   // the tutorial closed: where you look is straight ahead
        wasPaused = Paused;
        if (!sweep && !started && !Asleep && Application.isFocused && daemon.TargetConnected && daemon.Latest?.head_pose != null
            && video.VideoTexture != null)
        {
            started = true;
            StartCoroutine(Wake());
        }
        if (Sweeping && Time.unscaledTime - sweepAt >= SweepS) { sweep = false; sweepAt = -1f; mode = Mode.Idle; }
        if (mode == Mode.Following && (Application.isFocused || Sweeping))
        {
            var raw = Sweeping
                ? new RobotAngles(0, 0, SweepYawDeg * Mathf.Sin(2 * Mathf.PI * (Time.unscaledTime - sweepAt) / SweepPeriodS))
                : Override ?? (Paused ? new RobotAngles(0, 0, 0)
                    : Folded(PoseMath.HeadsetToRobot(recenter.ToRelative(HeadNow()))));
            // the user's own head: a nod or a head shake goes to the antennas, the camera holds still meanwhile
            bool own = !Sweeping && Override == null && !Paused;
            double gestureT = Time.unscaledTimeAsDouble;
            if (own && !StudyMode) raw = nodShake.Step(raw, gestureT, Time.unscaledDeltaTime);
            else nodShake = new NodShake();
            lastSent = mirror.Step(raw, Time.unscaledDeltaTime);
            // hands: a raised hand asks for the word, thumbs up / down are shown by the antennas
            if (own && !StudyMode && XrInput.HandRaised) wantToTalk.Trigger(gestureT);
            if (own && !StudyMode && XrInput.Thumb != 0) reaction.Trigger(XrInput.Thumb > 0 ? Reaction.Kind.ThumbsUp : Reaction.Kind.ThumbsDown, gestureT);
            wantToTalk.Step(gestureT, out var antennaRight, out var antennaLeft, out var swing);
            if (!wantToTalk.Active(gestureT))
            {
                reaction.Step(gestureT, Time.unscaledDeltaTime, own ? Smile : 0, out antennaRight, out antennaLeft);
                if (!reaction.Active(gestureT) && own)
                {
                    nodShake.Antennas(out var nodRight, out var nodLeft);
                    antennaRight += nodRight;
                    antennaLeft += nodLeft;
                }
            }
            lastSent.AntennaRight = antennaRight;
            lastSent.AntennaLeft = antennaLeft;
            lastSent.BodyYaw = System.Math.Max(lastSent.Yaw - 60, System.Math.Min(lastSent.Yaw + 60, lastSent.BodyYaw + swing));
            double nowS = DaemonClient.NowS();
            if (ExtraLagS > 0 || delayed.Count > 0)
            {
                delayed.DelayS = ExtraLagS;
                delayed.Push(nowS, lastSent);
                if (delayed.TryPopLatest(nowS, out var due)) Send(due, nowS);
            }
            else Send(lastSent, nowS);
        }
        else delayed.Clear();
        UpdateSummary();
    }

    void Send(HeadTarget target, double nowS)
    {
        daemon.SendTarget(target);
        var commanded = new RobotAngles(target.Roll, target.Pitch, target.Yaw);
        Commanded.Add(nowS, commanded);
        Modelled.Add(nowS, headModel.Step(commanded));
        sent++;
    }

    void HandlePress()
    {
        float level = Mathf.Max(rightPress.ReadValue<float>(), XrInput.PinchRight);   // profile or hand joints
        RightLevel = level;
        bool rightNow = level > PressLevel || rightDown && level > ReleaseLevel;
        if (rightNow && !rightDown)
        {
            // a right pinch on the notes or a menu tile works them, like the left one
            if (pairing != null && pairing.Hovered(true)) pairing.Press(true);
            else if (curtain != null && curtain.Hovered(true)) curtain.Press(true);
            else if (tutorial != null && tutorial.Hovered(true)) tutorial.Press(true);
            else if (study != null && study.Hovered(true)) study.Press(true);
            else if (notes != null && notes.Hovered(true)) notes.Press(true);
            else if (share != null && share.Hovered(true)) share.Press(true);
            else if (menu != null && menu.Hovered(true)) menu.Select(true);
        }
        rightDown = rightNow;

        float left = Mathf.Max(recenterPress.ReadValue<float>(), XrInput.PinchLeft);
        LeftLevel = left;
        bool down = left > PressLevel || recenterDown && left > ReleaseLevel;
        bool pressed = down && !recenterDown;
        if (pressed)
        {
            leftSince = Time.unscaledTime;
            leftUsed = true;
            if (pairing != null && pairing.Hovered(false)) pairing.Press(false);
            else if (curtain != null && curtain.Hovered(false)) curtain.Press(false);
            else if (tutorial != null && tutorial.Hovered(false)) tutorial.Press(false);
            else if (study != null && study.Hovered(false)) study.Press(false);
            else if (notes != null && notes.Hovered(false)) notes.Press(false);
            else if (share != null && share.Hovered(false)) share.Press(false);
            else if (menu != null && menu.Hovered(false)) menu.Select(false);
            else if (Paused && !tutorial.WantsHold) tutorial.LeftPinch();
            else leftUsed = false;   // nothing under it: held long enough, it recenters
        }
        if (down && !leftUsed && Time.unscaledTime - leftSince >= RecenterHoldS)
        {
            leftUsed = true;
            if (Paused) tutorial.LeftPinch();
            else if (mode == Mode.Following)
            {
                if (Override != null) skip = true;
                else Recenter();
            }
        }
        recenterDown = down;
    }

    double foldedYaw;

    RobotAngles Folded(RobotAngles a)
    {
        foldedYaw = YawRange.Fold(a.Yaw, foldedYaw);
        return new RobotAngles(a.Roll, a.Pitch, foldedYaw);
    }

    /// <summary>Where you look, in Reachy's angles, while it follows your head; null otherwise (ViewOverlay: past its limits).</summary>
    public RobotAngles? Looking => mode == Mode.Following && !Paused && !Sweeping && Override == null
        ? PoseMath.HeadsetToRobot(recenter.ToRelative(HeadNow())) : (RobotAngles?)null;

    /// <summary>Your current head direction becomes straight ahead.</summary>
    public void Recenter()
    {
        recenter.Set(HeadNow());
        Debug.Log("[control] recentered");
    }

    /// <summary>A request to the daemon's HTTP API, with this headset's token for the gateway.</summary>
    UnityWebRequest Ask(string method, string path)
    {
        var r = new UnityWebRequest(daemon.HttpBase + path, method) { downloadHandler = new DownloadHandlerBuffer() };
        r.SetRequestHeader("Authorization", video.Laptop.Authorization);
        return r;
    }

    IEnumerator Post(string path)
    {
        using var r = Ask("POST", path);
        yield return r.SendWebRequest();
        if (r.result != UnityWebRequest.Result.Success) { note = $"{path}: {r.error}"; Debug.LogWarning($"[control] {path}: {r.error}"); }
    }

    /// <summary>Wait until no daemon move is running: it ignores targets during a move.</summary>
    IEnumerator WaitForMoves()
    {
        float deadline = Time.unscaledTime + MoveTimeoutS;
        while (Time.unscaledTime < deadline)
        {
            yield return new WaitForSecondsRealtime(0.2f);
            using var r = Ask("GET", "/api/move/running");
            yield return r.SendWebRequest();
            if (r.result == UnityWebRequest.Result.Success && r.downloadHandler.text.Trim() == "[]") yield break;
        }
    }

    /// <summary>Is the robot there and well? A robot that fell out (motor fault, daemon restarted) starts again from
    /// the beginning once it is back: wake-up if needed, straight ahead = where the user looks.</summary>
    IEnumerator Health()
    {
        while (true)
        {
            using (var r = Ask("GET", "/api/daemon/status"))
            {
                r.timeout = 3;
                yield return r.SendWebRequest();
                if (r.result != UnityWebRequest.Result.Success)
                {
                    if (++misses < 2) { yield return new WaitForSecondsRealtime(2f); continue; }   // one lost request is Wi-Fi
                    DaemonState = "unreachable";
                    DaemonError = r.error;
                    LaptopAnswer = r.responseCode;
                }
                else
                {
                    misses = 0;
                    var s = JsonUtility.FromJson<DaemonStatus>(r.downloadHandler.text);
                    DaemonState = s.state;
                    DaemonError = s.error;
                }
            }
            if (DaemonState != "running" && mode == Mode.Following && !sweep)
            {
                Debug.Log($"[control] robot lost: {DaemonState} {DaemonError}");
                mode = Mode.Idle;
                started = false;
                Override = null;
            }
            yield return new WaitForSecondsRealtime(2f);
        }
    }

    /// <summary>From the menu, when the daemon reports an error: start it again.</summary>
    public void RestartDaemon()
    {
        if (daemon == null || Restarting) return;
        restartUntil = Time.unscaledTime + 20f;
        Debug.Log("[control] restarting the daemon");
        StartCoroutine(Post("/api/daemon/restart"));
    }

    /// <summary>From the menu: Reachy lies down and its motors go off, until WakeUp().</summary>
    public void Sleep()
    {
        if (mode == Mode.Following && !Asleep) StartCoroutine(GoToSleep());
    }

    /// <summary>From the menu: the normal start again (wake-up motion, straight ahead = where you look).</summary>
    public void WakeUp()
    {
        if (!Asleep || GoingToSleep) return;
        Asleep = false;
        started = false;
    }

    IEnumerator GoToSleep()
    {
        Asleep = GoingToSleep = true;
        mode = Mode.Waking;   // no targets meanwhile: the daemon ignores them during a move
        note = "going to sleep";
        Override = null;
        Debug.Log("[control] going to sleep");
        yield return Post("/api/move/play/goto_sleep");
        yield return WaitForMoves();
        yield return Post("/api/motors/set_mode/disabled");
        note = "";
        mode = Mode.Idle;
        GoingToSleep = false;
    }

    IEnumerator Wake()
    {
        mode = Mode.Waking;
        note = "waking";
        var s = daemon.Latest;
        // Motors on with the head still in the sleep pose happens after a daemon restart: play the motion then too
        bool asleep = s == null || s.control_mode != "enabled" || s.head_pose.pitch * PoseMath.Deg > SleepPitchDeg;
        Debug.Log($"[control] start, control_mode {s?.control_mode}, needs wake-up {asleep}");
        if (asleep)
        {
            yield return Post("/api/motors/set_mode/enabled");
            yield return Post("/api/move/play/wake_up");
            yield return WaitForMoves();
        }
        mirror = new HeadMirror();   // start from neutral, where the wake-up motion ends
        recenter.Set(HeadNow());
        note = "";
        mode = Mode.Following;
    }

    void UpdateSummary()
    {
        if (Time.unscaledTime - markAt >= 1f)
        {
            sendHz = (sent - sentAtMark) / (Time.unscaledTime - markAt);
            sentAtMark = sent;
            markAt = Time.unscaledTime;
            var m = daemon.Latest;
            if (mode == Mode.Following && m?.head_pose != null)
                Debug.Log(string.Format(CultureInfo.InvariantCulture,
                    "[control] {0:0} Hz sent y{1:0.0} p{2:0.0} r{3:0.0} b{4:0.0} measured y{5:0.0} p{6:0.0} r{7:0.0} b{8:0.0}",
                    sendHz, lastSent.Yaw, lastSent.Pitch, lastSent.Roll, lastSent.BodyYaw,
                    m.head_pose.yaw * PoseMath.Deg, m.head_pose.pitch * PoseMath.Deg, m.head_pose.roll * PoseMath.Deg, m.body_yaw * PoseMath.Deg));
        }
        var link = daemon.TargetConnected ? daemon.LastError ?? "" : $"  no daemon link {daemon.LastError}";
        Summary = mode switch
        {
            Mode.Idle => $"{(Asleep ? "asleep (menu: wake up)" : "waiting for the robot")}{link}",
            Mode.Following => $"following {sendHz:0} Hz  yaw {lastSent.Yaw:0} pitch {lastSent.Pitch:0}{(ExtraLagS > 0 ? $"  +{ExtraLagS * 1000:0} ms" : "")}{link}",
            _ => $"{note}{link}",
        };
    }
}
