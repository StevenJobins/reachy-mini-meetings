// Study.cs: the pointing game's rules (docs/study.md), the layout, the delay line and the record sent to the laptop.

using System;
using System.Linq;
using NUnit.Framework;

public class StudyTests
{
    static StudyRules Rules => new StudyRules { ZoneDeg = 6, DwellS = 0.4, TimeoutS = 15 };
    static readonly StudyTarget Start = new StudyTarget("nutcracker", 0, 0);

    [Test]
    public void AnglesBetweenDirections()
    {
        Assert.That(StudyMath.Between(0, 0, 30, 0), Is.EqualTo(30).Within(1e-9));
        Assert.That(StudyMath.Between(0, 0, 0, -20), Is.EqualTo(20).Within(1e-9));
        Assert.That(StudyMath.Between(10, 5, -20, -7), Is.EqualTo(StudyMath.Between(-20, -7, 10, 5)).Within(1e-12));
        // looking up 60°, a yaw difference counts less: cos(60°) of it
        Assert.That(StudyMath.Between(0, -60, 2, -60), Is.EqualTo(1).Within(0.001));
        Assert.That(StudyMath.Between(0, 0, 0.001, 0), Is.EqualTo(0.001).Within(1e-9));
    }

    [Test]
    public void LayoutRoundTripsAndReverses()
    {
        var layout = new StudyLayout();
        Assert.That(layout.Complete, Is.False);
        int i = 0;
        foreach (var name in StudyLayout.All)
        {
            layout.Set(name, i * 10.5, -i * 1.25);
            i++;
        }
        Assert.That(layout.Complete, Is.True);
        var back = StudyLayout.Parse(layout.Serialize());
        Assert.That(back.Complete, Is.True);
        Assert.That(back.Get("silver").Yaw, Is.EqualTo(layout.Get("silver").Yaw).Within(0.01));
        Assert.That(back.Get("silver").Pitch, Is.EqualTo(layout.Get("silver").Pitch).Within(0.01));
        Assert.That(layout.Sequence(new System.Random(1)).Select(t => t.Name), Is.EquivalentTo(StudyLayout.Colours));
        Assert.That(StudyLayout.Parse("nonsense;red:1:x;blue:2:3;clear:2:3").Targets.Select(t => t.Name), Is.EqualTo(new[] { "clear" }));
    }

    /// <summary>Drives a round: the measured head moves from `from` to `to` (yaw only) at `degPerS`, poses every 10 ms.</summary>
    static double Sweep(PointingRound round, ref double t, double from, double to, double degPerS, double holdS)
    {
        double dir = Math.Sign(to - from), yaw = from;
        while (true)
        {
            t += 0.01;
            yaw = Math.Abs(to - yaw) <= degPerS * 0.01 ? to : yaw + dir * degPerS * 0.01;
            var a = new RobotAngles(0, 0, yaw);
            var e = round.Step(t, t, a, a);
            if (e != PointingRound.Event.None) return t;
            if (yaw == to && (holdS -= 0.01) <= 0) return double.NaN;
        }
    }

    [Test]
    public void HoldingOnTheBallFindsItAfterTheDwell()
    {
        var round = new PointingRound(new[] { new StudyTarget("red", 30, 0) }, Start, Rules);
        double t = 0;
        round.Begin(t, new RobotAngles(0, 0, 0));
        double hit = Sweep(round, ref t, 0, 30, 100, 5);
        var r = round.Results.Single();
        Assert.That(round.Done, Is.True);
        Assert.That(r.Entries, Is.EqualTo(1));
        Assert.That(r.FirstInS, Is.EqualTo(0.24).Within(0.011));           // 24° at 100°/s
        Assert.That(r.HitS - r.FirstInS, Is.EqualTo(0.4).Within(0.011));
        Assert.That(r.TimeS, Is.EqualTo(hit).Within(1e-9));
        Assert.That(r.AmplitudeDeg, Is.EqualTo(30).Within(1e-9));
        Assert.That(r.StartErrorDeg, Is.EqualTo(30).Within(1e-9));
        Assert.That(r.RobotPathDeg, Is.EqualTo(30).Within(0.01));
        Assert.That(r.OvershootDeg, Is.LessThanOrEqualTo(6));
    }

    [Test]
    public void PassingThroughDoesNotCountAndOvershootIsMeasured()
    {
        var round = new PointingRound(new[] { new StudyTarget("red", 30, 0) }, Start, Rules);
        double t = 0;
        round.Begin(t, new RobotAngles(0, 0, 0));
        Assert.That(double.IsNaN(Sweep(round, ref t, 0, 45, 200, 0.1)), Is.True, "through the zone in 0.06 s, then 45°");
        Assert.That(round.Done, Is.False);
        Sweep(round, ref t, 45, 30, 50, 5);
        var r = round.Results.Single();
        Assert.That(r.Entries, Is.EqualTo(2));
        Assert.That(r.OvershootDeg, Is.EqualTo(15).Within(0.01));
        Assert.That(r.RobotPathDeg, Is.EqualTo(60).Within(0.01));
    }

    [Test]
    public void ABallNotFoundTimesOutAndTheNextComes()
    {
        var round = new PointingRound(new[] { new StudyTarget("red", 30, 0), new StudyTarget("blue", -30, 0) }, Start, Rules);
        round.Begin(0, new RobotAngles(0, 0, 0));
        var e = PointingRound.Event.None;
        double t = 0;
        while (e == PointingRound.Event.None && t < 20)
        {
            t += 0.1;
            e = round.Step(t, t, new RobotAngles(0, 0, 0), new RobotAngles(0, 0, 0));
        }
        Assert.That(e, Is.EqualTo(PointingRound.Event.Timeout));
        Assert.That(t, Is.EqualTo(15).Within(0.11));
        Assert.That(round.Results.Single().TimedOut, Is.True);
        Assert.That(round.Results.Single().TimeS, Is.EqualTo(15));
        Assert.That(round.Target.Name, Is.EqualTo("blue"));
        Assert.That(round.Current.AmplitudeDeg, Is.EqualTo(60).Within(1e-9));   // from red, where it should have been
        Assert.That(round.TotalS, Is.EqualTo(15));
        Assert.That(round.Timeouts, Is.EqualTo(1));
    }

    [Test]
    public void OldAndRepeatedPosesAreIgnored()
    {
        var round = new PointingRound(new[] { new StudyTarget("red", 30, 0) }, Start, Rules);
        round.Begin(1.0, new RobotAngles(0, 0, 0));
        var on = new RobotAngles(0, 0, 30);
        // a pose from before the cue, on the ball: does not start the dwell
        Assert.That(round.Step(1.0, 0.5, on, on), Is.EqualTo(PointingRound.Event.None));
        Assert.That(round.Current.Entries, Is.EqualTo(0));
        // the same pose arriving again for many frames: the dwell is judged on pose times
        Assert.That(round.Step(1.1, 1.05, on, on), Is.EqualTo(PointingRound.Event.None));
        for (int i = 0; i < 50; i++) Assert.That(round.Step(1.2 + i * 0.01, 1.05, on, on), Is.EqualTo(PointingRound.Event.None));
        Assert.That(round.Step(1.8, 1.46, on, on), Is.EqualTo(PointingRound.Event.Hit));
        Assert.That(round.Results.Single().TimeS, Is.EqualTo(0.46).Within(1e-9));
    }

    [Test]
    public void DelayLineGivesTheLatestDueItem()
    {
        var line = new DelayLine<int> { DelayS = 0.1 };
        line.Push(0.00, 1);
        line.Push(0.01, 2);
        line.Push(0.05, 3);
        Assert.That(line.TryPopLatest(0.09, out _), Is.False);
        Assert.That(line.TryPopLatest(0.111, out var x), Is.True);
        Assert.That(x, Is.EqualTo(2));
        Assert.That(line.Count, Is.EqualTo(1));
        Assert.That(line.TryPopLatest(0.2, out x), Is.True);
        Assert.That(x, Is.EqualTo(3));
    }

    [Test]
    public void OrderAlternates()
    {
        Assert.That(Enumerable.Range(1, 4).Select(Counterbalance.WorldLockedFirst), Is.EqualTo(new[] { true, false, true, false }));
    }

    [Test]
    public void RecordHasTheFieldsTheLaptopReads()
    {
        var s = new StudySession { Id = "20261214-017-a3f2", Number = 17, Date = "2026-12-14", Started = "2026-12-14T15:02:03",
            Device = "SM-I610 \"a\"", WorldLockedFirst = false, LagMs = 100 };
        var round = new PointingRound(new[] { new StudyTarget("red", 30, 0) }, Start, s.Rules);
        double t = 0;
        round.Begin(t, new RobotAngles(0, 0, 0));
        Sweep(round, ref t, 0, 30, 100, 5);
        s.Rounds.Add((false, round, 140, 72));
        s.Fms[0] = 2;
        s.Trace.Add(0, "round", 1, "red", false, new RobotAngles(0, 0, 1), new RobotAngles(0, 0, 0.5), double.NaN, new RobotAngles());
        var json = s.ToJson();
        StringAssert.StartsWith("{\"type\": \"study_result\", \"v\": 2, \"id\": \"20261214-017-a3f2\", \"n\": 17", json);
        StringAssert.Contains("\"device\": \"SM-I610 \\\"a\\\"\"", json);
        StringAssert.Contains("\"order\": \"head-first\"", json);
        StringAssert.Contains("\"view\": \"head\"", json);
        StringAssert.Contains("\"complete\": false", json);   // only one round
        StringAssert.Contains("\"total_s\": null", json);
        StringAssert.Contains("\"fms\": 2", json);
        StringAssert.Contains("\"direct_round\": null", json);
        StringAssert.Contains("\\nround,1,red,head,", json.Replace("0.0000,", ""));
        Assert.That(json.Count(c => c == '{'), Is.EqualTo(json.Count(c => c == '}')));
        Assert.That(StudySession.Num(double.NaN), Is.EqualTo("null"));
        Assert.That(StudySession.Num(0.1), Is.EqualTo("0.1"));
        Assert.That(StudySession.MakeId("2026-12-14", 7, new Random(1)), Does.Match("^20261214-007-[0-9a-f]{4}$"));
    }
}
