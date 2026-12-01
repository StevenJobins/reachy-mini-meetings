// Command-line Android build (see xr-client/unity/README.md):
//   Unity -batchmode -projectPath xr-client/unity -buildTarget Android -executeMethod ProjectBuild.Android -quit
// The app without a robot (Reachy broken: the headset's own cameras instead of its video, NoReachy.cs):
//   Unity -batchmode -projectPath xr-client/unity -buildTarget Android -executeMethod ProjectBuild.AndroidNoReachy -quit

using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEngine;
using UnityEngine.XR.OpenXR;
using UnityEngine.XR.OpenXR.Features.Android;

public static class ProjectBuild
{
    public const string ApkPath = "Builds/ReachyMeetings.apk";
    public const string NoReachyApkPath = "Builds/ReachyMeetings-ohne-Reachy.apk";

    public static void Android() { if (!Build(ApkPath, new string[0])) EditorApplication.Exit(1); }

    /// <summary>
    /// Its own app next to the normal one (own name and package id, so both can be installed), with the define
    /// NO_REACHY and passthrough ("Android XR: AR Camera" on). The project's settings are put back afterwards, so the
    /// normal build stays as it was.
    /// </summary>
    public static void AndroidNoReachy()
    {
        var target = NamedBuildTarget.Android;
        string id = PlayerSettings.GetApplicationIdentifier(target), name = PlayerSettings.productName;
        var camera = OpenXRSettings.GetSettingsForBuildTargetGroup(BuildTargetGroup.Android).GetFeature<ARCameraFeature>();
        bool cameraWas = camera != null && camera.enabled, ok = false;
        try
        {
            PlayerSettings.SetApplicationIdentifier(target, id + ".noreachy");
            PlayerSettings.productName = name + " (ohne Reachy)";
            if (camera != null) camera.enabled = true;
            else Debug.LogWarning("[build] no ARCameraFeature in the OpenXR settings: no passthrough");
            ok = Build(NoReachyApkPath, new[] { "NO_REACHY" });
        }
        finally
        {
            PlayerSettings.SetApplicationIdentifier(target, id);
            PlayerSettings.productName = name;
            if (camera != null) camera.enabled = cameraWas;
            AssetDatabase.SaveAssets();
        }
        if (!ok) EditorApplication.Exit(1);   // only after the settings are back
    }

    static bool Build(string path, string[] defines)
    {
        var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
        {
            scenes = new[] { "Assets/Scenes/Main.unity" },
            locationPathName = path,
            target = BuildTarget.Android,
            options = BuildOptions.Development,
            extraScriptingDefines = defines,
        });
        var s = report.summary;
        Debug.Log($"[build] {s.result} {s.totalSize / 1e6:0.0} MB in {s.totalTime.TotalSeconds:0} s, {s.totalErrors} errors -> {path}");
        return s.result == BuildResult.Succeeded;
    }
}
