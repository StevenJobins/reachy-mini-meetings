// Robot camera on the video window: webrtcsink signalling (GstSignalling) -> WebRTC -> texture.
// No HF sign-in / Pollen central: the headset talks to the laptop next to Reachy through its gateway
// (robot/scripts/gateway.py, Endpoints.cs); the video itself goes straight between the two.
//
// Two robots: the Reachy Mini (producer "reachymini", one picture) and the Reachy 2 (producer "robot", streamed by
// the robot itself: two pictures, left and right camera, shown one to each eye; robot/scripts/r2_daemon.py on the
// laptop passes the signalling on and tells us the cameras). Which one it is shows in the producer's name.
// For tests: adb ... -e stereo off (left picture to both eyes), -e eyes swap (if left and right are the wrong way).
//
// The laptop's address and this headset's token are remembered on the headset. They come from the pairing pad
// (Pairing.cs: the six-digit code the laptop shows), or once from intent extras; on the laptop,
// `python3 robot/scripts/gateway.py add <name>` prints the line:
//   adb shell am start -n ch.ethz.reachymeetings/com.unity3d.player.UnityPlayerGameActivity -e gateway ws://<laptop-ip>:8790 -e token <token>

using System.Collections;
using Unity.WebRTC;
using UnityEngine;
using UnityEngine.Networking;

public class RobotVideo : MonoBehaviour
{
    const string GatewayKey = "gateway", TokenKey = "token", LaptopKey = "laptop";
    const float RetryS = 2f;
    // Camera exposure/readout + encoding + network, the part the stats do not show. From the flash test: 141 ms total
    // minus jitter buffer and decode (41 ms) minus ~20 ms for the test screen, minus ~10 ms the pose stream itself is
    // late. Override for tests: adb ... -e capturems 70
    const double CaptureDefaultMs = 70;
    // Reachy 2 through the laptop, 1440x1080 at 36 a second. Its pose stream is itself about 0.1 s late, so the
    // flash test (170 ms to the laptop) says nothing here: measured against the pose stream instead, with the head
    // turning (2026-12-10): the picture decoded on the laptop is 55-65 ms behind it, ~18 ms of that buffer and
    // decoding there. 125 (from the flash test) left the speaker frames a face beside the faces while turning.
    const double CaptureReachy2Ms = 45;

    public Renderer window;
    public FpsLabel hud;
    public VideoLatency latency;
    public FlashLatency flash;
    public RobotControl control;
    public MicSender mic;
    public RoomSound room;
    public CaptionView captions;
    public RoomPanorama panorama;
    public VideoWindow view;

    /// <summary>Where the laptop next to Reachy is reached; null while this headset is not set up for one.</summary>
    public Endpoints Laptop { get; private set; }
    /// <summary>Which laptop that is (its own id, from pairing), to know it again at a new address; "" if unknown.</summary>
    public string LaptopId { get; private set; } = "";

    /// <summary>Where the laptop posts its public address for this headset (RemoteAddress), and what a notice
    /// found there says: an address only if this headset's laptop signed it.</summary>
    public string AddressBoardUrl => RemoteAddress.LookupUrl(PlayerPrefs.GetString(TokenKey, ""));
    public string ReadNotice(string notice) =>
        RemoteAddress.Read(notice, PlayerPrefs.GetString(TokenKey, ""), System.DateTimeOffset.UtcNow.ToUnixTimeSeconds());

    /// <summary>After SetLaptop: whoever holds a line to the laptop drops it and connects again.</summary>
    public event System.Action LaptopChanged;

    /// <summary>Paired with a laptop, or found the known one at a new address (token null: keep the one we have).
    /// Remembered, and every connection starts again there.</summary>
    public void SetLaptop(string gateway, string token, string id)
    {
        var laptop = Endpoints.From(gateway, token ?? PlayerPrefs.GetString(TokenKey, ""));
        if (laptop == null) return;
        PlayerPrefs.SetString(GatewayKey, gateway);
        if (token != null) PlayerPrefs.SetString(TokenKey, token);
        PlayerPrefs.SetString(LaptopKey, id ?? "");
        PlayerPrefs.Save();
        Laptop = laptop;
        LaptopId = id ?? "";
        retryAt = 0;
        Connect();
        LaptopChanged?.Invoke();
    }
    /// <summary>Age of the shown frame relative to the pose stream, live from the WebRTC stats (see CaptureDefaultMs).</summary>
    public double VideoDelayS { get; private set; } = 0.12;
    /// <summary>The received video (a RenderTexture the WebRTC package updates), null until the first frame.
    /// Reachy 2: its left camera.</summary>
    public Texture VideoTexture { get; private set; }
    /// <summary>The robot is a Reachy 2 (known from the first answer of the signalling).</summary>
    public bool Reachy2 { get; private set; }

    [System.Serializable] class Eye { public double fx, fy, cx, cy; }
    [System.Serializable] class R2Camera { public double width, height, baseline_m; public Eye left, right; }

    Texture rightTexture;      // Reachy 2: its right camera
    int videoTracks;           // of this connection, in the order they came
    bool robotKnown, fetchingCamera, swapEyes, mono;
    float rightUShift;         // how far the right picture is shifted against the left one, in picture widths
    string statsId;            // the one video stream the delay is read from (the Reachy 2 has two)

    GstSignalling signalling;
    string logged;
    bool offerIn;   // the remote description is set: candidates can go to the peer connection
    readonly System.Collections.Generic.List<string> mids = new System.Collections.Generic.List<string>();   // the offer's media lines, in order
    readonly System.Collections.Generic.List<RTCIceCandidateInit> early = new System.Collections.Generic.List<RTCIceCandidateInit>();
    RTCPeerConnection pc;
    string sessionId;
    string state = "starting";
    string stats = "";
    float retryAt;
    double captureS = CaptureDefaultMs / 1000;
    bool captureGiven;
    bool keepAudio;      // adb ... -e audio on: accept the robot's audio track (for A/B tests of the video delay)
    int statsLogged;

    // previous GetStats() sample, for rates
    double lastMicT, lastMicBytes;
    double lastStatsT, lastBytes, lastJbDelay, lastJbCount, lastDecodeS, lastDecoded;

    void Start()
    {
        keepAudio = ReadIntentExtra("audio") == "on";
        swapEyes = ReadIntentExtra("eyes") == "swap";
        mono = ReadIntentExtra("stereo") == "off";
        var showHud = ReadIntentExtra("hud");
        if (!string.IsNullOrEmpty(showHud)) { PlayerPrefs.SetString("hud", showHud); PlayerPrefs.Save(); }
        // The status text is for development: off unless asked for once (adb ... -e hud on; -e hud off hides it again)
        if (hud != null) hud.SetVisible(PlayerPrefs.GetString("hud", "off") == "on");
        if (double.TryParse(ReadIntentExtra("capturems"), System.Globalization.NumberStyles.Float,
                System.Globalization.CultureInfo.InvariantCulture, out var ms)) { captureS = ms / 1000; captureGiven = true; }
        // an address given by hand may be another laptop: which one it is, is not known then
        if (!string.IsNullOrEmpty(ReadIntentExtra(GatewayKey))) PlayerPrefs.DeleteKey(LaptopKey);
        Laptop = Endpoints.From(Setting(GatewayKey), Setting(TokenKey));
        LaptopId = PlayerPrefs.GetString(LaptopKey, "");

        StartCoroutine(WebRTC.Update());
        StartCoroutine(PollStats());
        if (Laptop == null) state = "not set up (enter the code the laptop shows)";
        else Connect();
    }

    /// <summary>A setting given once on the `am start` line and remembered from then on.</summary>
    static string Setting(string key)
    {
        var given = ReadIntentExtra(key);
        if (!string.IsNullOrEmpty(given)) { PlayerPrefs.SetString(key, given); PlayerPrefs.Save(); }
        return PlayerPrefs.GetString(key, "");
    }

    void Connect()
    {
        Close();
        state = $"connecting {Laptop.Signalling}";
        signalling = new GstSignalling(Laptop);
    }

    void Close()
    {
        pc?.Close();
        pc?.Dispose();
        pc = null;
        sessionId = null;
        VideoTexture = null;
        rightTexture = null;
        ApplyStereo();
        signalling?.Dispose();
        signalling = null;
    }

    void OnDestroy() => Close();

    void Update()
    {
        if (signalling != null)
        {
            if (signalling.Status == GstSignalling.State.Open && state.StartsWith("connecting"))
            {
                state = "signalling open";
                signalling.List();
            }
            for (var m = signalling.Poll(); m != null; m = signalling.Poll()) Handle(m);
            if (state != logged) Debug.Log($"[video] {logged = state}");   // every step of connecting, also without the status text
            if (signalling.Status == GstSignalling.State.Closed && retryAt == 0)
            {
                state = $"signalling closed {signalling.LastError}";
                retryAt = Time.time + RetryS;
            }
        }
        if (retryAt > 0 && Time.time >= retryAt)
        {
            retryAt = 0;
            Connect();
        }
        if (hud != null) hud.extra = $"{state}\n{stats}\n{latency?.Summary}{flash?.Summary}\n{control?.Summary}  {mic?.Status}\n{view?.Summary}  {panorama?.Status}\n{room?.Status}  {captions?.Status}";
    }

    void Handle(GstSignalling.Message m)
    {
        switch (m.type)
        {
            case "list":
                // The Reachy 2 has more producers than its cameras (its command channel, the operator's microphone)
                var producer = System.Array.Find(m.producers, p => p.meta?.name == "reachymini") ??
                               System.Array.Find(m.producers, p => p.meta?.name == "robot") ??
                               System.Array.Find(m.producers, p => p.meta?.name != "grpc_webrtc_bridge" && p.meta?.name != "UnityClient");
                if (producer == null)
                {
                    state = "no producer yet (daemon running?)";
                    retryAt = Time.time + RetryS;
                    return;
                }
                SetRobot(producer.meta?.name == "robot");
                state = $"producer {producer.id.Substring(0, 8)}";
                signalling.StartSession(producer.id);
                break;
            case "sessionStarted":
                sessionId = m.sessionId;
                CreatePeerConnection();
                break;
            case "peer" when m.HasSdp:
                StartCoroutine(Answer(m.sdp.sdp));
                break;
            case "peer" when m.HasIce:
                var candidate = new RTCIceCandidateInit { candidate = m.ice.candidate, sdpMLineIndex = m.ice.sdpMLineIndex };
                // Before the offer is in, the peer connection throws a candidate away. Through the tunnel the laptop's
                // candidates arrive in one batch with the offer, and without them the headset never tries to reach
                // the laptop: no picture from another network (2026-11-13). On one Wi-Fi nobody noticed, because
                // there the laptop reaches the headset by itself.
                if (offerIn) AddCandidate(candidate);
                else early.Add(candidate);
                break;
            case "endSession":
                state = "session ended by producer";
                retryAt = Time.time + RetryS;
                break;
            case "error":
                state = $"signalling error: {m.details}";
                break;
        }
    }

    void CreatePeerConnection()
    {
        var config = new RTCConfiguration
        {
            iceServers = new[] { new RTCIceServer { urls = new[] { "stun:stun.l.google.com:19302" } } },
        };
        pc = new RTCPeerConnection(ref config);
        videoTracks = 0;
        statsId = null;
        offerIn = false;
        early.Clear();
        pc.OnIceCandidate = c => signalling?.SendIce(sessionId, c.Candidate, c.SdpMLineIndex ?? 0);
        pc.OnIceConnectionChange = s =>
        {
            state = $"ice {s}";
            Debug.Log($"[video] ice {s}");   // here too: "answer sent" may overwrite the state within the same frame
            if (s == RTCIceConnectionState.Failed || s == RTCIceConnectionState.Closed) retryAt = Time.time + RetryS;
        };
        pc.OnTrack = e =>
        {
            if (!(e.Track is VideoStreamTrack video)) return;
            // Reachy 2: the first video line of the offer is the left camera, the second the right one
            int n = videoTracks++;
            if (n > 1) return;
            bool right = Reachy2 && (n == 1) != swapEyes;
            Debug.Log($"[video] video track {n} (mid {e.Transceiver?.Mid}): {(right ? "right eye" : Reachy2 ? "left eye" : "the picture")}");
            if (right) video.OnVideoReceived += tex => { Debug.Log($"[video] right picture {tex.width}x{tex.height}"); rightTexture = tex; ApplyStereo(); };
            else video.OnVideoReceived += tex => { Debug.Log($"[video] picture {tex.width}x{tex.height}"); window.material.mainTexture = VideoTexture = tex; ApplyStereo(); };
        };
    }

    /// <summary>Mini or Reachy 2: camera model, play of the head, one picture or two.</summary>
    void SetRobot(bool reachy2)
    {
        if (robotKnown && reachy2 == Reachy2) return;
        robotKnown = true;
        Reachy2 = reachy2;
        DaemonClient.SendTimes = reachy2;
        if (!captureGiven) captureS = (reachy2 ? CaptureReachy2Ms : CaptureDefaultMs) / 1000;
        Debug.Log($"[video] robot: {(reachy2 ? "Reachy 2" : "Reachy Mini")}, capture {captureS * 1000:0} ms");
        if (reachy2)
        {
            HeadModel.SetPlay(HeadModel.Reachy2Play, HeadModel.Reachy2Play, HeadModel.Reachy2Play);
            if (!fetchingCamera) StartCoroutine(FetchCamera());
        }
        else
        {
            HeadModel.SetPlay(HeadModel.MiniYawPlay, HeadModel.MiniPitchPlay, HeadModel.MiniRollPlay);
            rightUShift = 0;
            if (view != null) view.SetCamera(CameraModel.Calibrated());
        }
        ApplyStereo();
    }

    /// <summary>The Reachy 2's cameras as it streams them, from r2_daemon.py on the laptop (it asks the robot: every
    /// robot has its own calibration). Until it answers the sphere keeps the shape it had.</summary>
    IEnumerator FetchCamera()
    {
        fetchingCamera = true;
        while (Reachy2 && Laptop != null)
        {
            using (var r = UnityWebRequest.Get(Laptop.DaemonHttp + "/api/r2/camera"))
            {
                r.SetRequestHeader("Authorization", Laptop.Authorization);
                r.timeout = 5;
                yield return r.SendWebRequest();
                R2Camera c = null;
                if (r.result == UnityWebRequest.Result.Success)
                {
                    try { c = JsonUtility.FromJson<R2Camera>(r.downloadHandler.text); }
                    catch (System.Exception e) { Debug.LogWarning($"[video] Reachy 2 camera: {e.Message}"); }
                }
                if (c != null && c.left != null && c.left.fx > 0 && c.width > 0 && c.height > 0)
                {
                    if (Reachy2 && view != null)
                        view.SetCamera(CameraModel.Pinhole(c.width, c.height, c.left.fx, c.left.fy, c.left.cx, c.left.cy));
                    rightUShift = c.right != null && c.right.fx > 0 ? (float)((c.right.cx - c.left.cx) / c.width) : 0;
                    double fov = 2 * System.Math.Atan(c.width / (2 * c.left.fx)) * 180 / System.Math.PI;
                    Debug.Log($"[video] Reachy 2 camera {c.width:0}x{c.height:0}, {fov:0} degrees wide, baseline " +
                              $"{c.baseline_m * 1000:0} mm, right picture shifted by {rightUShift * c.width:0.0} px");
                    ApplyStereo();
                    break;
                }
                Debug.LogWarning($"[video] Reachy 2 camera not known yet ({r.error ?? "empty answer"}): is r2_daemon.py running on the laptop?");
            }
            yield return new WaitForSecondsRealtime(3f);
        }
        fetchingCamera = false;
    }

    /// <summary>Two pictures, one to each eye (VideoSphere.shader), once both are there; else one for both.</summary>
    void ApplyStereo()
    {
        if (window == null) return;
        bool on = Reachy2 && !mono && rightTexture != null && VideoTexture != null;
        var m = window.material;
        if (rightTexture != null) m.SetTexture("_RightTex", rightTexture);
        m.SetFloat("_Stereo", on ? 1 : 0);
        m.SetFloat("_RightUShift", on ? rightUShift : 0);
    }

    IEnumerator Answer(string offerSdp)
    {
        // The Reachy 2 calls its H.264 "baseline" (4200..); Android's decoders only answer to "constrained baseline"
        // (42e0..), which is what the stream is. Without this the answer turns both pictures down and the robot hangs up.
        var offered = new System.Collections.Generic.Dictionary<string, string>();   // "a=fmtp:96" -> the robot's own line
        foreach (var line in offerSdp.Split('\n'))
            if (line.StartsWith("a=fmtp:") && line.Contains("profile-level-id=4200")) offered[line.Split(' ')[0]] = line.Trim();
        offerSdp = offerSdp.Replace("profile-level-id=4200", "profile-level-id=42e0");
        var offer = new RTCSessionDescription { type = RTCSdpType.Offer, sdp = offerSdp };
        var setRemote = pc.SetRemoteDescription(ref offer);
        yield return setRemote;
        if (setRemote.IsError) { state = $"setRemote: {setRemote.Error.message}"; yield break; }
        mids.Clear();
        foreach (var line in offerSdp.Split('\n'))
            if (line.StartsWith("a=mid:")) mids.Add(line.Substring(6).Trim());
        offerIn = true;
        if (early.Count > 0) Debug.Log($"[video] {early.Count} candidate(s) had arrived before the offer was in");
        foreach (var candidate in early) AddCandidate(candidate);
        early.Clear();
        // Nothing plays the robot's WebRTC audio here, and libwebrtc holds video back to stay in sync with it
        // The Reachy 2 offers its audio send-only: an answer that sends (or takes nothing) on it ends the session
        int audioAt = offerSdp.IndexOf("m=audio"), audioEnd = audioAt < 0 ? -1 : offerSdp.IndexOf("\nm=", audioAt + 1);
        bool audioOneWay = audioAt >= 0 && (audioEnd < 0 ? offerSdp.Substring(audioAt) : offerSdp.Substring(audioAt, audioEnd - audioAt)).Contains("a=sendonly");
        if (!keepAudio)
            foreach (var t in pc.GetTransceivers())
                if (t.Receiver.Track?.Kind == TrackKind.Audio)
                {
                    if (audioOneWay) t.Direction = RTCRtpTransceiverDirection.RecvOnly;
                    else mic.Attach(t);
                }
        var create = pc.CreateAnswer();
        yield return create;
        if (create.IsError) { state = $"createAnswer: {create.Error.message}"; yield break; }
        var answer = create.Desc;
        var setLocal = pc.SetLocalDescription(ref answer);
        yield return setLocal;
        if (setLocal.IsError) { state = $"setLocal: {setLocal.Error.message}"; yield break; }
        var media = new System.Collections.Generic.List<string>();
        foreach (var line in answer.sdp.Split('\n'))
            if (line.StartsWith("m=") || line.StartsWith("a=recvonly") || line.StartsWith("a=sendonly") || line.StartsWith("a=inactive") || line.StartsWith("a=sendrecv"))
                media.Add(line.Trim());
        Debug.Log($"[video] answer: {string.Join(" | ", media)}");
        // ... and the robot wants its own H.264 line back, word for word
        var sent = new System.Text.StringBuilder();
        foreach (var raw in answer.sdp.Split('\n'))
        {
            var line = raw.TrimEnd('\r');
            if (line.Length == 0) continue;
            if (line.StartsWith("a=fmtp:") && offered.TryGetValue(line.Split(' ')[0], out var theirs))
            {
                if (line != theirs) Debug.Log($"[video] answer {line} -> {theirs}");
                line = theirs;
            }
            sent.Append(line).Append("\r\n");
        }
        signalling.SendAnswer(sessionId, sent.ToString());
        state = "answer sent";
    }

    /// <summary>Incoming video once per second: size, fps, codec + decoder, bitrate, jitter buffer and decode time.</summary>
    IEnumerator PollStats()
    {
        while (true)
        {
            yield return new WaitForSeconds(1f);
            if (pc == null) { stats = ""; continue; }
            var op = pc.GetStats();
            yield return op;
            if (op.IsError) continue;
            if (VideoTexture == null && ++routesLogged % 3 == 0) LogRoutes(op.Value);
            if (VideoTexture != null && routeOf != pc) { routeOf = pc; LogRoutes(op.Value); }   // once per connection: the way it took
            foreach (var s in op.Value.Stats.Values)
            {
                if (s is RTCOutboundRTPStreamStats o && o.kind == "audio")
                {
                    double at = o.Timestamp / 1e6;
                    if (at > lastMicT && lastMicT > 0) mic.Kbps = (o.bytesSent - lastMicBytes) * 8 / (at - lastMicT) / 1000;
                    lastMicT = at; lastMicBytes = o.bytesSent;
                }
                if (!(s is RTCInboundRTPStreamStats v) || v.kind != "video") continue;
                if (statsLogged % 5 == 0 || v.framesDecoded < 3)
                    Debug.Log($"[rtp] mid {v.mid} ssrc {v.ssrc}: packets {v.packetsReceived} lost {v.packetsLost}, frames received {v.framesReceived} " +
                              $"decoded {v.framesDecoded} key {v.keyFramesDecoded} dropped {v.framesDropped}, nack {v.nackCount} pli {v.pliCount} fir {v.firCount}, " +
                              $"{v.frameWidth}x{v.frameHeight} {v.decoderImplementation}, freezes {v.freezeCount}");
                // Reachy 2: two video streams. The numbers below are differences to the last reading of one stream
                if (statsId == null) statsId = v.Id;
                if (v.Id != statsId) continue;
                var codec = op.Value.Stats.TryGetValue(v.codecId ?? "", out var c) ? ((RTCCodecStats)c).mimeType : "?";
                double t = v.Timestamp / 1e6, dt = t - lastStatsT;
                double jbCount = v.jitterBufferEmittedCount - lastJbCount, decoded = v.framesDecoded - lastDecoded;
                var mbps = dt > 0 ? (v.bytesReceived - lastBytes) * 8 / dt / 1e6 : 0;
                var jbMs = jbCount > 0 ? (v.jitterBufferDelay - lastJbDelay) / jbCount * 1000 : 0;
                var decMs = decoded > 0 ? (v.totalDecodeTime - lastDecodeS) / decoded * 1000 : 0;
                if (jbCount > 0 && decoded > 0) VideoDelayS += 0.3 * ((jbMs + decMs) / 1000 + captureS - VideoDelayS);
                stats = $"{v.frameWidth}x{v.frameHeight} {v.framesPerSecond:0}fps {mbps:0.0}Mbps {codec} {v.decoderImplementation}\n" +
                        $"jitter buf {jbMs:0}ms  decode {decMs:0.0}ms  dropped {v.framesDropped}";
                if (++statsLogged % 5 == 0) Debug.Log($"[stats] audio {(keepAudio ? "on" : "off")} {stats.Replace('\n', ' ')}");
                lastStatsT = t; lastBytes = v.bytesReceived; lastJbDelay = v.jitterBufferDelay;
                lastJbCount = v.jitterBufferEmittedCount; lastDecodeS = v.totalDecodeTime; lastDecoded = v.framesDecoded;
            }
        }
    }

    int routesLogged;
    RTCPeerConnection routeOf;

    void AddCandidate(RTCIceCandidateInit init)
    {
        if (pc == null) return;
        // webrtcsink names the media line only by its number; this peer connection wants its name (a=mid) too
        if (init.sdpMLineIndex is int index && index >= 0 && index < mids.Count) init.sdpMid = mids[index];
        string kind = System.Text.RegularExpressions.Regex.Match(init.candidate ?? "", @" (udp|tcp|UDP|TCP) .* typ (\w+)").Value;
        kind = kind.Length > 0 ? kind.Trim().Split(' ')[0] + " " + kind.Substring(kind.LastIndexOf(' ') + 1) : "?";
        try
        {
            bool taken = pc.AddIceCandidate(new RTCIceCandidate(init));
            if (!taken) Debug.LogWarning($"[video] candidate not taken ({kind}, line {init.sdpMLineIndex} {init.sdpMid})");
        }
        catch (System.Exception e) { Debug.LogWarning($"[video] candidate refused ({kind}, line {init.sdpMLineIndex}): {e.Message}"); }
    }

    /// <summary>While there is no picture: which ways between headset and laptop are being tried, by kind (host =
    /// own network, srflx = through the router, relay = over a relay server), and whether the other side answers.</summary>
    void LogRoutes(RTCStatsReport report)
    {
        var ways = new System.Collections.Generic.SortedDictionary<string, int>();
        foreach (var s in report.Stats.Values)
        {
            if (!(s is RTCIceCandidatePairStats pair)) continue;
            string Kind(string id) => report.Stats.TryGetValue(id ?? "", out var c) && c is RTCIceCandidateStats k
                ? $"{k.candidateType}/{k.protocol}" : "?";
            string way = $"{Kind(pair.localCandidateId)}>{Kind(pair.remoteCandidateId)} {pair.state}" +
                         $"{(pair.responsesReceived > 0 ? " answered" : "")}{(pair.nominated ? " IN USE" : "")}";
            ways[way] = ways.TryGetValue(way, out int n) ? n + 1 : 1;
        }
        var line = new System.Text.StringBuilder();
        int own = 0, theirs = 0;
        foreach (var s in report.Stats.Values)
        {
            if (s.Type == RTCStatsType.LocalCandidate) own++;
            if (s.Type == RTCStatsType.RemoteCandidate) theirs++;
        }
        line.Append($"{own} own / {theirs} of the laptop known; ");
        foreach (var w in ways) line.Append($"{w.Value}x {w.Key}; ");
        Debug.Log($"[video] routes (headset>laptop): {line}");
    }

    public static string ReadIntentExtra(string key)
    {
#if UNITY_ANDROID && !UNITY_EDITOR
        try
        {
            using var player = new AndroidJavaClass("com.unity3d.player.UnityPlayer");
            using var activity = player.GetStatic<AndroidJavaObject>("currentActivity");
            using var intent = activity.Call<AndroidJavaObject>("getIntent");
            return intent.Call<string>("getStringExtra", key);
        }
        catch (System.Exception e) { Debug.LogWarning($"intent extra {key}: {e.Message}"); }
#endif
        return null;
    }
}
