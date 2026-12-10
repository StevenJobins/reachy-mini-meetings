// What the headset shows at the stand is chosen on the laptop, while the app runs (docs/demo-2026-12-14.md):
//   ./demo.sh challenge | with | without        ({"type": "demo", "mode": ...}, passed on by the caption backend)
// challenge = the poster study (StudyGame). with / without = the meeting app with reprojection (the world-locked
// view and the room panorama, as always) or without it: the picture fixed in front of the eyes and no panorama, the
// same as the study's head-locked round. Remembered on the headset. Without the laptop:
//   adb shell am start ... -e view head | world      (and -e study on | off)
// A change is named in the view for a few seconds, and the laptop gets an answer ({"type": "demo_state"}), which
// demo.sh prints. A message without a mode only asks.

using UnityEngine;

[DefaultExecutionOrder(1100)]   // after the Curtain (1000), which switches the panorama on when it lifts
public class DemoSwitch : MonoBehaviour
{
    const string ViewKey = "demo_view";
    const float NoteS = 4f;
    static readonly Vector3 NoteAt = new Vector3(0, 0.24f, 1.2f);   // upper middle of the view

    RobotControl control;
    VideoWindow view;
    RoomPanorama panorama;
    RoomSound room;
    Renderer window;
    bool headLocked, panoramaOff, announced;
    TextMesh note;
    Ui.Rect noteBack;
    float noteUntil;

    [System.Serializable] class Msg { public string type, mode; }

    string Mode => StudyGame.On ? "challenge" : headLocked ? "without" : "with";

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Bootstrap()
    {
        var given = RobotVideo.ReadIntentExtra("view");
        if (given == "head" || given == "world") { PlayerPrefs.SetString(ViewKey, given); PlayerPrefs.Save(); }
        var control = FindFirstObjectByType<RobotControl>();
        var curtain = FindFirstObjectByType<Curtain>();
        var view = FindFirstObjectByType<VideoWindow>();
        if (control == null || curtain == null || view == null) { Debug.LogWarning("[demo] no RobotControl / Curtain / VideoWindow in the scene"); return; }
        var d = new GameObject("Demo Switch").AddComponent<DemoSwitch>();
        d.transform.SetParent(control.head.parent, false);
        d.control = control;
        d.view = view;
        d.window = view.GetComponent<Renderer>();
        d.panorama = FindFirstObjectByType<RoomPanorama>();
        d.room = FindFirstObjectByType<RoomSound>();
        d.headLocked = PlayerPrefs.GetString(ViewKey, "world") == "head";

        var holder = new GameObject("Demo Note").transform;
        holder.SetParent(control.head, false);
        holder.localPosition = NoteAt;
        d.noteBack = Ui.Quad(holder, "Back", curtain.panelMaterial, 3059);
        d.note = Ui.Text(holder, "Text", Ui.TextMaterial(curtain.textMaterial, 3060), 40, 1f, TextAnchor.MiddleCenter, FontStyle.Bold);
        d.note.transform.localPosition = new Vector3(0, 0, -0.001f);
        d.noteBack.Show(false);
        d.note.gameObject.SetActive(false);
        CaptionView.Other += d.FromLaptop;
        Debug.Log($"[demo] {d.Mode}");
    }

    void OnDestroy() => CaptionView.Other -= FromLaptop;

    void FromLaptop(string type, string json)
    {
        if (type != "demo") return;
        var mode = JsonUtility.FromJson<Msg>(json).mode;
        if (mode == "challenge" || mode == "with" || mode == "without")
        {
            headLocked = mode == "without";
            PlayerPrefs.SetString(ViewKey, headLocked ? "head" : "world");
            PlayerPrefs.Save();
            if (mode == "challenge") view.HeadLocked = false;   // the study sets the view itself from here on
            StudyGame.Switch(mode == "challenge");
            if (mode != "challenge") Say();
            Debug.Log($"[demo] {Mode} (from the laptop)");
        }
        var backend = room != null ? room.Backend : null;
        if (backend != null) backend.Send(JsonUtility.ToJson(new Msg { type = "demo_state", mode = Mode }));
    }

    void Say()
    {
        note.gameObject.SetActive(true);   // its size is only known while it is on
        note.text = headLocked ? (Ui.German ? "Ohne Reprojektion" : "Without reprojection")
                               : (Ui.German ? "Mit Reprojektion" : "With reprojection");
        var size = Ui.Size(note);
        noteBack.Set(size.x + 0.08f, size.y + 0.05f, 0.03f, Vector3.zero, Ui.Glass);
        noteUntil = Time.unscaledTime + NoteS;
    }

    void LateUpdate()
    {
        bool study = control.study != null;
        if (!study) view.HeadLocked = headLocked;
        // without reprojection there is no panorama either: it is latency hiding too (as in StudyGame)
        if (headLocked && !study)
        {
            if (panorama != null) foreach (var r in panorama.GetComponentsInChildren<Renderer>(true)) r.enabled = false;
            panoramaOff = true;
        }
        else if (panoramaOff && window.enabled)
        {
            if (panorama != null) foreach (var r in panorama.GetComponentsInChildren<Renderer>(true)) r.enabled = true;
            panoramaOff = false;
        }
        // a headset that starts without reprojection says so once the picture is there
        if (!announced && window.enabled)
        {
            announced = true;
            if (headLocked && !study) Say();
        }
        bool show = window.enabled && Time.unscaledTime < noteUntil;
        if (noteBack.T.gameObject.activeSelf != show) noteBack.Show(show);
        if (note.gameObject.activeSelf != show) note.gameObject.SetActive(show);
    }
}
