// The poster-session study (docs/study.md): a pointing game with Reachy's head. The visitor looks at one Christmas
// ball after the other; a ball counts once Reachy's *measured* head pose has stayed on it for a moment, so the time
// is how long the robot took to really look there, which is what the room sees. Two rounds, one with the world-locked
// view (latency hiding) and one with the picture fixed in front of the eyes, in alternating order.
// Pure logic, no Unity: tested in EditMode (Assets/Tests/StudyTests.cs). StudyGame.cs draws it.
//
// Angles as in Pose.cs: robot frame, degrees, yaw + = look left, pitch + = look down.

using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;

public static class StudyMath
{
    /// <summary>Angle between two view directions, degrees (great circle, haversine: exact also for small angles).</summary>
    public static double Between(double yaw1, double pitch1, double yaw2, double pitch2)
    {
        double p1 = pitch1 / PoseMath.Deg, p2 = pitch2 / PoseMath.Deg;
        double dp = p2 - p1, dy = (yaw2 - yaw1) / PoseMath.Deg;
        double h = Math.Sin(dp / 2) * Math.Sin(dp / 2) + Math.Cos(p1) * Math.Cos(p2) * Math.Sin(dy / 2) * Math.Sin(dy / 2);
        return 2 * Math.Asin(Math.Min(1, Math.Sqrt(h))) * PoseMath.Deg;
    }

    public static double Between(RobotAngles a, StudyTarget t) => Between(a.Yaw, a.Pitch, t.Yaw, t.Pitch);
    public static double Between(RobotAngles a, RobotAngles b) => Between(a.Yaw, a.Pitch, b.Yaw, b.Pitch);
    public static double Between(StudyTarget a, StudyTarget b) => Between(a.Yaw, a.Pitch, b.Yaw, b.Pitch);

    /// <summary>Median, NaN for none.</summary>
    public static double Median(IEnumerable<double> values)
    {
        var v = values.Where(x => !double.IsNaN(x)).OrderBy(x => x).ToList();
        if (v.Count == 0) return double.NaN;
        return v.Count % 2 == 1 ? v[v.Count / 2] : (v[v.Count / 2 - 1] + v[v.Count / 2]) / 2;
    }
}

/// <summary>A ball in the room: where Reachy's head points when the ball is in the middle of its camera picture.</summary>
public struct StudyTarget
{
    public string Name;
    public double Yaw, Pitch;

    public StudyTarget(string name, double yaw, double pitch) { Name = name; Yaw = yaw; Pitch = pitch; }
}

/// <summary>How a ball counts as found, and how long one may take.</summary>
public class StudyRules
{
    /// <summary>The measured head within this of the ball. Wider than the head's mechanical play (±3° yaw, ±2°
    /// pitch, ViewLogic.cs HeadModel): small head movements do not reach the robot, so a tighter zone could not be
    /// hit on purpose. To be tuned in the pilot.</summary>
    public double ZoneDeg = 6;
    /// <summary>...and stayed there this long (passing through does not count).</summary>
    public double DwellS = 0.4;
    /// <summary>A ball not found within this is skipped and counts with this time.</summary>
    public double TimeoutS = 15;
}

/// <summary>
/// The six targets of the setup, taught once in the headset (StudyGame's setup screen): the nutcracker (a plush toy)
/// where every round starts, and five Christmas balls. Kept on the headset as text.
/// </summary>
public class StudyLayout
{
    public const string Home = "nutcracker";
    /// <summary>"decorated" = the red ball with decoration, "red" = the plain red one, "clear" = the see-through one.</summary>
    public static readonly string[] Colours = { "white", "red", "clear", "silver", "decorated" };
    /// <summary>The practice before the first round: two balls, not counted.</summary>
    public static readonly string[] Practice = { "clear", "silver" };

    readonly Dictionary<string, StudyTarget> targets = new Dictionary<string, StudyTarget>();

    public static IEnumerable<string> All => new[] { Home }.Concat(Colours);

    public bool Has(string name) => targets.ContainsKey(name);
    public StudyTarget Get(string name) => targets[name];
    public void Set(string name, double yaw, double pitch) => targets[name] = new StudyTarget(name, yaw, pitch);
    public bool Complete => All.All(Has);
    public IEnumerable<StudyTarget> Targets => All.Where(Has).Select(Get);

    /// <summary>The five balls of a round in a random order.</summary>
    public List<StudyTarget> Sequence(Random random)
    {
        var names = Colours.ToArray();
        for (int i = names.Length - 1; i > 0; i--)
        {
            int k = random.Next(i + 1);
            (names[i], names[k]) = (names[k], names[i]);
        }
        return names.Select(Get).ToList();
    }

    public List<StudyTarget> PracticeTargets() => Practice.Select(Get).ToList();

    /// <summary>"nutcracker:0.0:-1.5;red:24.8:0.3;..." (invariant culture).</summary>
    public string Serialize() => string.Join(";", Targets.Select(t =>
        $"{t.Name}:{t.Yaw.ToString("0.##", CultureInfo.InvariantCulture)}:{t.Pitch.ToString("0.##", CultureInfo.InvariantCulture)}"));

    public static StudyLayout Parse(string s)
    {
        var layout = new StudyLayout();
        foreach (var part in (s ?? "").Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
        {
            var f = part.Split(':');
            if (f.Length == 3 && All.Contains(f[0])
                && double.TryParse(f[1], NumberStyles.Float, CultureInfo.InvariantCulture, out var yaw)
                && double.TryParse(f[2], NumberStyles.Float, CultureInfo.InvariantCulture, out var pitch))
                layout.Set(f[0], yaw, pitch);
        }
        return layout;
    }
}

/// <summary>How one ball went.</summary>
public class TargetResult
{
    public StudyTarget Target;
    /// <summary>From the ball before (or the nutcracker) to this one: how far the head had to turn.</summary>
    public double AmplitudeDeg;
    /// <summary>Measured head from this ball when it was shown.</summary>
    public double StartErrorDeg;
    public double CueS;
    /// <summary>First measured pose inside the zone (local clock); NaN = never.</summary>
    public double FirstInS = double.NaN;
    /// <summary>The measured pose that completed the dwell; NaN = timed out.</summary>
    public double HitS = double.NaN;
    public bool TimedOut;
    /// <summary>How often the head came into the zone; more than 1 = it left it again (overshoot, correction).</summary>
    public int Entries;
    /// <summary>Largest distance from the ball after it was first reached (beyond ZoneDeg = it overshot).</summary>
    public double OvershootDeg;
    /// <summary>Measured head path and the user's own head path from the cue to the hit, degrees.</summary>
    public double RobotPathDeg, HeadPathDeg;
    public double TimeS;
}

/// <summary>
/// One round: the balls one after the other. Call Step every frame with the newest measured head pose (and its
/// time on the local clock) and the user's head in robot angles. A ball is found when the measured head has stayed
/// within ZoneDeg of it for DwellS, judged on the poses' own times, not on when they arrived.
/// </summary>
public class PointingRound
{
    public enum Event { None, Hit, Timeout }

    readonly List<StudyTarget> sequence;
    readonly StudyRules rules;
    StudyTarget previous;
    int index = -1;
    TargetResult current;
    bool inside, haveRobot, haveHead;
    double enteredS, lastPoseS = double.NegativeInfinity;
    RobotAngles lastRobot, lastHead;

    public List<TargetResult> Results { get; } = new List<TargetResult>();
    public int Index => index;
    public int Count => sequence.Count;
    public IEnumerable<string> Names => sequence.Select(t => t.Name);
    public bool Done => index >= sequence.Count;
    public StudyTarget Target => sequence[Math.Max(0, Math.Min(index, sequence.Count - 1))];
    public TargetResult Current => current;
    public double CueS => current?.CueS ?? double.NaN;

    /// <summary>`start`: where the head is expected to come from (the nutcracker).</summary>
    public PointingRound(IEnumerable<StudyTarget> sequence, StudyTarget start, StudyRules rules)
    {
        this.sequence = sequence.ToList();
        this.rules = rules;
        previous = start;
    }

    /// <summary>Show the first ball.</summary>
    public void Begin(double nowS, RobotAngles robot) => Next(nowS, robot);

    void Next(double nowS, RobotAngles robot)
    {
        if (current != null)
        {
            current.TimeS = current.TimedOut ? rules.TimeoutS : current.HitS - current.CueS;
            Results.Add(current);
            previous = current.Target;
        }
        index++;
        current = null;
        if (Done) return;
        var target = sequence[index];
        current = new TargetResult
        {
            Target = target,
            CueS = nowS,
            AmplitudeDeg = StudyMath.Between(previous, target),
            StartErrorDeg = StudyMath.Between(robot, target),
        };
        inside = false;
        lastRobot = robot;
        haveRobot = true;
    }

    /// <param name="nowS">Local clock now (DaemonClient.NowS).</param>
    /// <param name="poseS">Time of the newest measured pose on the same clock (PoseHistory.LastTime).</param>
    /// <param name="robot">That measured head pose.</param>
    /// <param name="head">The user's head in robot angles now (for the head path).</param>
    public Event Step(double nowS, double poseS, RobotAngles robot, RobotAngles head)
    {
        if (Done || current == null) return Event.None;
        if (haveHead) current.HeadPathDeg += StudyMath.Between(lastHead, head);
        lastHead = head;
        haveHead = true;

        if (poseS > lastPoseS)
        {
            lastPoseS = poseS;
            if (poseS >= current.CueS)
            {
                if (haveRobot) current.RobotPathDeg += StudyMath.Between(lastRobot, robot);
                lastRobot = robot;
                haveRobot = true;
                double d = StudyMath.Between(robot, current.Target);
                bool now = d <= rules.ZoneDeg;
                if (now && !inside)
                {
                    current.Entries++;
                    enteredS = poseS;
                    if (double.IsNaN(current.FirstInS)) current.FirstInS = poseS;
                }
                inside = now;
                if (!double.IsNaN(current.FirstInS)) current.OvershootDeg = Math.Max(current.OvershootDeg, d);
                if (inside && poseS - enteredS >= rules.DwellS - 1e-9)
                {
                    current.HitS = poseS;
                    Next(nowS, robot);
                    return Event.Hit;
                }
            }
        }
        if (nowS - current.CueS >= rules.TimeoutS)
        {
            current.TimedOut = true;
            Next(nowS, robot);
            return Event.Timeout;
        }
        return Event.None;
    }

    public double TotalS => Results.Sum(r => r.TimeS);
    public int Timeouts => Results.Count(r => r.TimedOut);
}

/// <summary>Which view comes first: alternating per session, so learning and fatigue fall on both views equally.</summary>
public static class Counterbalance
{
    /// <summary>Session 1, 3, 5, ...: world-locked first; 2, 4, ...: head-locked first.</summary>
    public static bool WorldLockedFirst(int sessionNumber) => sessionNumber % 2 == 1;
}

/// <summary>
/// A fixed extra delay for the targets Reachy gets: the study's stand-in for the network of a real remote meeting
/// (docs/study.md). Items come out in order, each DelayS after it went in.
/// </summary>
public class DelayLine<T>
{
    readonly Queue<(double due, T item)> queue = new Queue<(double, T)>();

    public double DelayS { get; set; }
    public int Count => queue.Count;

    public void Push(double nowS, T item) => queue.Enqueue((nowS + DelayS, item));

    /// <summary>The newest item that is due, dropping older due ones (only the latest target matters); false if none is due.</summary>
    public bool TryPopLatest(double nowS, out T item)
    {
        item = default;
        bool any = false;
        while (queue.Count > 0 && queue.Peek().due <= nowS)
        {
            item = queue.Dequeue().item;
            any = true;
        }
        return any;
    }

    public void Clear() => queue.Clear();
}

/// <summary>Per frame (at most 30 a second): where the user looks, what was commanded, where the head was measured.</summary>
public class StudyTrace
{
    const double MinStepS = 1.0 / 30;
    readonly StringBuilder csv = new StringBuilder("t,phase,round,target,view,head_yaw,head_pitch,cmd_yaw,cmd_pitch,robot_t,robot_yaw,robot_pitch\n");
    double lastS = double.NegativeInfinity;

    public int Rows { get; private set; }

    public void Add(double nowS, string phase, int round, string target, bool worldLocked, RobotAngles head,
        RobotAngles commanded, double robotS, RobotAngles robot)
    {
        if (nowS - lastS < MinStepS) return;
        lastS = nowS;
        Rows++;
        csv.Append(F(nowS, 4)).Append(',').Append(phase).Append(',').Append(round).Append(',').Append(target ?? "")
            .Append(',').Append(worldLocked ? "world" : "head").Append(',')
            .Append(F(head.Yaw, 2)).Append(',').Append(F(head.Pitch, 2)).Append(',')
            .Append(F(commanded.Yaw, 2)).Append(',').Append(F(commanded.Pitch, 2)).Append(',')
            .Append(F(robotS, 4)).Append(',').Append(F(robot.Yaw, 2)).Append(',').Append(F(robot.Pitch, 2)).Append('\n');
    }

    static string F(double v, int digits) => double.IsNaN(v) || double.IsInfinity(v) ? "" : v.ToString("F" + digits, CultureInfo.InvariantCulture);

    public string Csv => csv.ToString();
}

/// <summary>The answers in the headset after round 2 (null = not given).</summary>
public class StudyAnswers
{
    /// <summary>Which round felt more direct: 1 or 2.</summary>
    public int? DirectRound;
    /// <summary>"never", "sometimes", "often".</summary>
    public string VrExperience;
}

/// <summary>One visitor: everything that goes to the laptop as {"type": "study_result", ...} (backend/.../study.py).</summary>
public class StudySession
{
    public const int Version = 2;   // 2: the sickness rating is asked after each round (rounds[].fms)

    public string Id;            // unique: date, number, random
    public int Number;           // shown to the visitor: #17
    public string Date;          // local yyyy-MM-dd
    public string Started;       // local ISO time
    public string Device;
    public bool WorldLockedFirst;
    public double LagMs;
    public StudyRules Rules = new StudyRules();
    public List<StudyTarget> Targets = new List<StudyTarget>();
    public PointingRound Practice;
    public readonly List<(bool worldLocked, PointingRound round, double videoDelayMs, double vrFps)> Rounds =
        new List<(bool, PointingRound, double, double)>();
    /// <summary>Fast Motion Sickness Scale right after round 1 and round 2: 0 (none at all) .. 20 (frank sickness),
    /// Keshavarz &amp; Hecht 2011 (null = not given).</summary>
    public readonly int?[] Fms = new int?[2];
    public StudyAnswers Answers = new StudyAnswers();
    public StudyTrace Trace = new StudyTrace();

    public static string MakeId(string date, int number, Random random) =>
        $"{date.Replace("-", "")}-{number:000}-{random.Next(0x10000):x4}";

    public bool Complete => Rounds.Count == 2 && Rounds.All(r => r.round.Done);
    public double TotalS => Rounds.Sum(r => r.round.TotalS);

    public string ToJson(bool withTrace = true)
    {
        var j = new StringBuilder();
        j.Append("{\"type\": \"study_result\", \"v\": ").Append(Version)
            .Append(", \"id\": ").Append(Str(Id)).Append(", \"n\": ").Append(Number)
            .Append(", \"date\": ").Append(Str(Date)).Append(", \"started\": ").Append(Str(Started))
            .Append(", \"device\": ").Append(Str(Device))
            .Append(", \"order\": ").Append(Str(WorldLockedFirst ? "world-first" : "head-first"))
            .Append(", \"lag_ms\": ").Append(Num(LagMs))
            .Append(", \"zone_deg\": ").Append(Num(Rules.ZoneDeg)).Append(", \"dwell_s\": ").Append(Num(Rules.DwellS))
            .Append(", \"timeout_s\": ").Append(Num(Rules.TimeoutS))
            .Append(", \"complete\": ").Append(Complete ? "true" : "false")
            .Append(", \"total_s\": ").Append(Complete ? Num(TotalS) : "null");
        j.Append(", \"targets\": [").Append(string.Join(", ", Targets.Select(t =>
            $"{{\"name\": {Str(t.Name)}, \"yaw\": {Num(t.Yaw)}, \"pitch\": {Num(t.Pitch)}}}"))).Append(']');
        j.Append(", \"practice\": ").Append(Practice == null ? "null" : "{\"items\": " + Items(Practice) + "}");
        j.Append(", \"rounds\": [");
        for (int i = 0; i < Rounds.Count; i++)
        {
            var r = Rounds[i];
            if (i > 0) j.Append(", ");
            j.Append("{\"n\": ").Append(i + 1)
                .Append(", \"view\": ").Append(Str(r.worldLocked ? "world" : "head"))
                .Append(", \"sequence\": ").Append(Str(string.Join(",", r.round.Names)))
                .Append(", \"complete\": ").Append(r.round.Done ? "true" : "false")
                .Append(", \"total_s\": ").Append(Num(r.round.TotalS))
                .Append(", \"timeouts\": ").Append(r.round.Timeouts)
                .Append(", \"video_delay_ms\": ").Append(Num(r.videoDelayMs))
                .Append(", \"vr_fps\": ").Append(Num(r.vrFps))
                .Append(", \"fms\": ").Append(i < Fms.Length ? Fms[i]?.ToString(CultureInfo.InvariantCulture) ?? "null" : "null")
                .Append(", \"items\": ").Append(Items(r.round)).Append('}');
        }
        j.Append(']');
        j.Append(", \"answers\": {\"direct_round\": ").Append(Answers.DirectRound?.ToString(CultureInfo.InvariantCulture) ?? "null")
            .Append(", \"vr_experience\": ").Append(Answers.VrExperience == null ? "null" : Str(Answers.VrExperience)).Append('}');
        if (withTrace) j.Append(", \"trace\": ").Append(Str(Trace.Csv));
        return j.Append('}').ToString();
    }

    static string Items(PointingRound round) => "[" + string.Join(", ", round.Results.Select(r =>
        $"{{\"target\": {Str(r.Target.Name)}, \"yaw\": {Num(r.Target.Yaw)}, \"pitch\": {Num(r.Target.Pitch)}, " +
        $"\"amplitude_deg\": {Num(r.AmplitudeDeg)}, \"start_error_deg\": {Num(r.StartErrorDeg)}, " +
        $"\"time_s\": {Num(r.TimeS)}, \"first_in_s\": {Num(r.FirstInS - r.CueS)}, \"timed_out\": {(r.TimedOut ? "true" : "false")}, " +
        $"\"entries\": {r.Entries}, \"overshoot_deg\": {Num(r.OvershootDeg)}, " +
        $"\"robot_path_deg\": {Num(r.RobotPathDeg)}, \"head_path_deg\": {Num(r.HeadPathDeg)}}}")) + "]";

    public static string Num(double v) =>
        double.IsNaN(v) || double.IsInfinity(v) ? "null" : Math.Round(v, 4).ToString("R", CultureInfo.InvariantCulture);

    public static string Str(string s)
    {
        if (s == null) return "null";
        var b = new StringBuilder("\"");
        foreach (char c in s)
        {
            switch (c)
            {
                case '"': b.Append("\\\""); break;
                case '\\': b.Append("\\\\"); break;
                case '\n': b.Append("\\n"); break;
                case '\r': b.Append("\\r"); break;
                case '\t': b.Append("\\t"); break;
                default:
                    if (c < 0x20) b.Append("\\u").Append(((int)c).ToString("x4"));
                    else b.Append(c);
                    break;
            }
        }
        return b.Append('"').ToString();
    }
}
