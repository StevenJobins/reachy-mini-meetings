// The app without a robot (built with ProjectBuild.AndroidNoReachy, define NO_REACHY): while Reachy is broken.
// Instead of Reachy's video the headset's own cameras show the room (passthrough); captions, translation, notes,
// "Translate me", the menu and the tutorial work as usual through the laptop (the backend there hears the room with
// the laptop's own microphone). Reachy's head, antennas and video are left out. The normal app is built without
// this define and is not changed by it.

#if NO_REACHY
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.XR.ARSubsystems;

public class NoReachy : MonoBehaviour
{
    /// <summary>The headset's passthrough needs a background with alpha 0: Curtain goes back to this one.</summary>
    public static readonly Color Clear = new Color(0, 0, 0, 0);

    readonly List<XRCameraSubsystem> found = new List<XRCameraSubsystem>();
    XRCameraSubsystem cam;
    float loggedAt;

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Create() => new GameObject("NoReachy").AddComponent<NoReachy>();

    void Start()
    {
        var eye = Camera.main;
        if (eye != null)
        {
            eye.clearFlags = CameraClearFlags.SolidColor;
            eye.backgroundColor = Clear;
        }
    }

    void Update()
    {
        // Android XR: passthrough is on while the camera subsystem of "Android XR: AR Camera" runs (alpha blending)
        if (cam == null)
        {
            SubsystemManager.GetSubsystems(found);
            cam = found.Count > 0 ? found[0] : null;
        }
        if (cam != null && !cam.running) cam.Start();
        if (Time.unscaledTime - loggedAt >= 10f)
        {
            loggedAt = Time.unscaledTime;
            Debug.Log($"[noreachy] passthrough {(cam == null ? "no camera subsystem (AR Camera feature off?)" : cam.running ? "on" : "not running")}");
        }
    }
}
#endif
