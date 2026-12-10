// Pairing video frames with robot poses, and when to trust the measured pose. Pure logic, no Unity.
// Same behaviour as xr-client/pages/app.js (poseAt, robotFollows).

using System;
using System.Collections.Generic;

/// <summary>Timestamped robot angles (degrees), interpolated. Frames carry no pose, so they are paired by time.</summary>
public class PoseHistory
{
    const int MaxSamples = 180;

    readonly List<(double t, RobotAngles a)> samples = new List<(double, RobotAngles)>();

    public int Count => samples.Count;
    public double LastTime => samples.Count > 0 ? samples[samples.Count - 1].t : double.NegativeInfinity;

    public void Add(double t, RobotAngles a)
    {
        samples.Add((t, a));
        if (samples.Count > MaxSamples) samples.RemoveAt(0);
    }

    /// <summary>How far the pose moved in this time span: the larger of the yaw and pitch ranges.</summary>
    public double SpanDeg(double from, double to)
    {
        double loY = double.MaxValue, hiY = double.MinValue, loP = double.MaxValue, hiP = double.MinValue;
        int n = 0;
        foreach (var (t, a) in samples)
        {
            if (t < from || t > to) continue;
            n++;
            loY = Math.Min(loY, a.Yaw); hiY = Math.Max(hiY, a.Yaw);
            loP = Math.Min(loP, a.Pitch); hiP = Math.Max(hiP, a.Pitch);
        }
        return n < 5 ? double.PositiveInfinity : Math.Max(hiY - loY, hiP - loP);
    }

    public double FirstTime => samples.Count > 0 ? samples[0].t : double.PositiveInfinity;

    /// <summary>The samples from `from` to `to`, oldest first.</summary>
    public List<(double t, RobotAngles a)> Between(double from, double to)
    {
        var list = new List<(double, RobotAngles)>();
        foreach (var s in samples)
            if (s.t >= from && s.t <= to) list.Add(s);
        return list;
    }

    public bool TryAt(double t, out RobotAngles result)
    {
        result = default;
        if (samples.Count == 0) return false;
        if (t <= samples[0].t) { result = samples[0].a; return true; }
        for (int i = samples.Count - 1; i > 0; i--)
        {
            if (samples[i - 1].t > t) continue;
            var (t0, a) = samples[i - 1];
            var (t1, b) = samples[i];
            double u = t1 > t0 ? Math.Min(1, (t - t0) / (t1 - t0)) : 1;
            result = new RobotAngles(a.Roll + (b.Roll - a.Roll) * u, a.Pitch + (b.Pitch - a.Pitch) * u, a.Yaw + (b.Yaw - a.Yaw) * u);
            return true;
        }
        result = samples[samples.Count - 1].a;
        return true;
    }
}

/// <summary>
/// Sender timestamps to the local clock. Network delay only ever adds to arrival − sender time, so its lower envelope
/// is the clock offset plus the fastest delivery. Arrival times alone are uneven on Wi-Fi: a late burst of poses would
/// shake the window. The envelope rises slowly, so it follows clock drift and a changed network path.
/// </summary>
public class PoseClock
{
    const double RiseRate = 0.002;   // s per s

    bool started;
    double offset, lastArrival;

    public double ToLocal(double senderS, double arrivalS)
    {
        double o = arrivalS - senderS;
        if (!started) { started = true; offset = o; }
        else offset = Math.Min(o, offset + RiseRate * (arrivalS - lastArrival));
        lastArrival = arrivalS;
        return senderS + offset;
    }
}

/// <summary>
/// The head has mechanical play. Measured 2026-10-30 from photos and the pose: a ±3° yaw command moves it 0.2°, ±6° moves
/// it 1.6°, and it stops ~3° short from either side. So small head movements of the user do not reach the robot at all,
/// and a window that followed the command would slide with the head while the picture stands still. This is that play:
/// the output only moves once the input pushes it from one end of the gap.
/// </summary>
public class Backlash
{
    readonly double width;
    bool started;
    double position;

    public Backlash(double width) { this.width = width; }

    public double Step(double input)
    {
        if (!started) { started = true; position = input; }
        else if (input > position + width) position = input - width;
        else if (input < position - width) position = input + width;
        return position;
    }
}

/// <summary>Where the head should be for a command, without the lag: the play on each axis.</summary>
public class HeadModel
{
    // degrees, half the gap. The Mini's, fitted to the recording; SetPlay for another robot
    public const double MiniYawPlay = 3, MiniPitchPlay = 2, MiniRollPlay = 1.5;
    // Reachy 2: Pollen gives 0.5-1 degree of slack for the Orbita neck; not measured by us yet (the head sweep does)
    public const double Reachy2Play = 0.5;
    static double yawPlay = MiniYawPlay, pitchPlay = MiniPitchPlay, rollPlay = MiniRollPlay;
    static int version;

    /// <summary>The play of the robot in use, for every HeadModel from its next step on.</summary>
    public static void SetPlay(double yaw, double pitch, double roll)
    {
        yawPlay = yaw; pitchPlay = pitch; rollPlay = roll;
        version++;
    }

    Backlash roll, pitch, yaw;
    int built = -1;

    public RobotAngles Step(RobotAngles command)
    {
        if (built != version)
        {
            roll = new Backlash(rollPlay); pitch = new Backlash(pitchPlay); yaw = new Backlash(yawPlay);
            built = version;
        }
        return new RobotAngles(roll.Step(command.Roll), pitch.Step(command.Pitch), yaw.Step(command.Yaw));
    }
}

/// <summary>
/// Where the robot head is, for placing the video. The measured pose is accurate (it matches the image motion to ~3 %)
/// but comes in stair-steps and Wi-Fi bursts (bench test 2026-10-30: 0.29° jitter on a 0.37° step per frame), which shakes
/// the window, while a real head cannot move like that. So: the modelled path, smooth and known here (the command through
/// HeadModel), delayed by how long the robot takes, plus a correction towards the measured pose (a complementary filter).
/// </summary>
public class PoseBlend
{
    const double TauS = 0.25;

    double lagS;
    bool started;
    double lastT, roll, pitch, yaw;   // measured − delayed model, degrees

    public PoseBlend(double lagS) { this.lagS = lagS; }

    /// <summary>How long the robot takes to do what it is told; LagEstimator may set it while it runs.</summary>
    public double LagS { get => lagS; set => lagS = value; }

    public void Reset() => started = false;

    /// <summary>Call with every measured pose (at its time on the local clock) while the robot follows.</summary>
    public void AddMeasured(double t, RobotAngles m, PoseHistory modelled)
    {
        if (!modelled.TryAt(t - lagS, out var c)) return;
        double k = started ? 1 - Math.Exp(-Math.Max(0, t - lastT) / TauS) : 1;
        started = true;
        lastT = t;
        roll += k * (m.Roll - c.Roll - roll);
        pitch += k * (m.Pitch - c.Pitch - pitch);
        yaw += k * (m.Yaw - c.Yaw - yaw);
    }

    public bool TryAt(double t, PoseHistory modelled, out RobotAngles a)
    {
        a = default;
        if (!started || !modelled.TryAt(t - lagS, out var c)) return false;
        a = new RobotAngles(c.Roll + roll, c.Pitch + pitch, c.Yaw + yaw);
        return true;
    }
}

/// <summary>
/// World-locked only while the robot head really does what we command: following, fresh poses, measured pose within
/// tolerance of the command. Otherwise (asleep, wake-up motion, stuck, no pose stream) the measured pose says nothing
/// about where the user looks. Hysteresis so it does not flicker on fast head turns.
/// </summary>
public class FollowGuard
{
    const double Tol = 30, TolOk = 15;     // degrees: leave above Tol, enter below TolOk
    const double RobotLagS = 0.25;         // the robot lags the command, so compare with a slightly older command
    const double FreshS = 0.7;
    const double HoldOnS = 0.3, HoldOffS = 0.5;

    double since;

    public bool Following { get; private set; }

    public bool Update(bool active, PoseHistory measured, PoseHistory commanded, double delayS, double nowS)
    {
        double err = double.PositiveInfinity;
        if (measured.TryAt(nowS - delayS, out var p) && commanded.TryAt(nowS - delayS - RobotLagS, out var c))
            err = Math.Max(Math.Max(Math.Abs(p.Roll - c.Roll), Math.Abs(p.Pitch - c.Pitch)), Math.Abs(p.Yaw - c.Yaw));
        bool fresh = nowS - measured.LastTime < FreshS;
        bool ok = active && fresh && (Following ? err < Tol : err < TolOk);
        if (ok == Following) since = nowS;
        else if (nowS - since > (ok ? HoldOnS : HoldOffS)) { Following = ok; since = nowS; }
        return Following;
    }
}

/// <summary>
/// How long the robot head takes to do what it was told, learnt from its own poses while it follows. The Reachy 2's
/// delay was never measured well (130 ms is the Mini's), and it changes with r2_daemon.py's smoothing and its playout,
/// which follows the Wi-Fi. A wrong delay is what shakes the picture: the correction in PoseBlend then has to make up
/// speed x error on every turn, and it only sees the measured poses in Wi-Fi bursts.
/// Every Update: the delay that lines the modelled path up best with the measured poses of the last seconds (least
/// spread of the difference, so a constant offset such as the play does not count), if the head moved enough.
/// </summary>
public class LagEstimator
{
    const double WindowS = 1.5;      // measured poses used
    const double NewestS = 0.25;     // the newest are left out: the ones before them may still be on their way
    const double MinSpanDeg = 4;     // a still head says nothing about the delay
    const double StepS = 0.005;
    const double Rate = 0.3;         // of the way to the new best guess, per update

    readonly double minS, maxS;

    public LagEstimator(double startS, double minS = 0.04, double maxS = 0.5)
    {
        LagS = startS;
        this.minS = minS;
        this.maxS = maxS;
    }

    public double LagS { get; private set; }
    /// <summary>The best delay of the last update that had enough motion (NaN before), and its spread in degrees.</summary>
    public double LastBestS { get; private set; } = double.NaN;
    public double LastSpreadDeg { get; private set; } = double.NaN;

    public bool Update(double nowS, PoseHistory measured, PoseHistory modelled)
    {
        double to = nowS - NewestS, from = to - WindowS;
        var points = measured.Between(from, to);
        if (points.Count < 20 || modelled.SpanDeg(from - maxS, to) < MinSpanDeg) return false;
        double best = double.NaN, bestErr = double.PositiveInfinity;
        for (double lag = minS; lag <= maxS + 1e-9; lag += StepS)
        {
            if (from - lag < modelled.FirstTime) break;      // older than the model remembers
            double sy = 0, sy2 = 0, sp = 0, sp2 = 0;
            foreach (var (t, m) in points)
            {
                modelled.TryAt(t - lag, out var c);
                double dy = m.Yaw - c.Yaw, dp = m.Pitch - c.Pitch;
                sy += dy; sy2 += dy * dy; sp += dp; sp2 += dp * dp;
            }
            int n = points.Count;
            double err = (sy2 - sy * sy / n + sp2 - sp * sp / n) / n;
            if (err < bestErr) { bestErr = err; best = lag; }
        }
        if (double.IsNaN(best)) return false;
        LastBestS = best;
        LastSpreadDeg = Math.Sqrt(Math.Max(0, bestErr));
        LagS += Rate * (best - LagS);
        return true;
    }
}
