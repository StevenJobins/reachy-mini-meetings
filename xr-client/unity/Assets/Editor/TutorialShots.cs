// Pictures of the tutorial's cards, drawn in the editor without a headset, to check the drawings: one PNG per card
// and language, the card at a few moments of its moving picture and, where the card has a task, once more when it
// worked (green edge, its line). The eye is 1.5 m from the card, as in the headset.
//   Unity -batchmode -projectPath xr-client/unity -executeMethod TutorialShots.Run -quit [-shotsDir <folder>]
// Without -shotsDir the pictures go to Builds/tutorial-shots. The log has "Destroy may not be called from edit mode"
// for every shape (Ui.Quad removes the quad's collider with Destroy, which only works in play mode); harmless here.

using System.IO;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

public static class TutorialShots
{
    const int W = 640, H = 520;
    static readonly float[] Times = { 0.25f, 0.75f, 1.25f, 1.9f, 3f };
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;

    public static void Run()
    {
        var args = System.Environment.GetCommandLineArgs();
        int a = System.Array.IndexOf(args, "-shotsDir");
        var dir = a >= 0 && a + 1 < args.Length ? args[a + 1] : "Builds/tutorial-shots";
        Directory.CreateDirectory(dir);
        EditorSceneManager.NewScene(NewSceneSetup.EmptyScene);

        var origin = new GameObject("Origin").transform;
        var eye = new GameObject("Eye").AddComponent<Camera>();
        eye.transform.SetParent(origin, false);
        eye.clearFlags = CameraClearFlags.SolidColor;
        eye.backgroundColor = new Color(0.05f, 0.08f, 0.14f);   // Curtain's calm blue, behind the tutorial
        eye.fieldOfView = 40;
        eye.nearClipPlane = 0.05f;
        var rt = new RenderTexture(W, H, 24) { antiAliasing = 4 };
        eye.targetTexture = rt;

        var control = new GameObject("Control").AddComponent<RobotControl>();
        control.head = eye.transform;
        var menu = new GameObject("Menu").AddComponent<QuickMenu>();
        var tour = new GameObject("Tutorial");
        tour.transform.SetParent(origin, false);
        var t = tour.AddComponent<Tutorial>();
        t.control = control;
        t.menu = menu;
        t.head = eye.transform;
        t.textMaterial = AssetDatabase.LoadAssetAtPath<Material>("Assets/Materials/WorldText.mat");
        t.panelMaterial = AssetDatabase.LoadAssetAtPath<Material>("Assets/Materials/Bubble.mat");
        Call(t, "Awake");
        t.Show();

        foreach (var lang in new[] { "de", "en" })
        {
            typeof(Ui).GetField("german", Any).SetValue(null, lang == "de" ? 1 : 0);   // not saved, unlike Ui.German
            Set(t, "cards", Call(t, "Cards"));
            int n = ((System.Array)Get(t, "cards")).Length;
            for (int i = 0; i < n; i++)
            {
                var strip = new Texture2D(W * (Times.Length + 1), H, TextureFormat.RGBA32, false);
                strip.SetPixels32(new Color32[strip.width * strip.height]);
                int frames = 0;
                if (Get(t, "pic") is Transform old) Object.DestroyImmediate(old.gameObject);
                Set(t, "pic", null);
                Call(t, "Go", i);
                foreach (var time in Times)
                {
                    Set(t, "cardAt", Time.unscaledTime - time);
                    Shoot(t, eye, rt, strip, frames++);
                }
                if (Succeed(t, control, menu))
                {
                    Shoot(t, eye, rt, strip, frames++);
                    typeof(XrInput).GetProperty("HandRaised").SetValue(null, false);
                }
                strip.Apply();
                File.WriteAllBytes(Path.Combine(dir, $"card{i + 1}-{lang}.png"), strip.EncodeToPNG());
                Object.DestroyImmediate(strip);
            }
        }
        RenderTexture.active = null;
        eye.targetTexture = null;
        Object.DestroyImmediate(rt);
        Debug.Log($"[shots] tutorial cards -> {dir}");
    }

    /// <summary>Makes the card's task work as if done by hand; false for a card without a task.</summary>
    static bool Succeed(Tutorial t, RobotControl control, QuickMenu menu)
    {
        var task = Get(((System.Array)Get(t, "cards")).GetValue((int)Get(t, "index")), "Task").ToString();
        switch (task)
        {
            case "Recenter": Call(t, "LeftPinch"); return true;
            case "RaiseHand": typeof(XrInput).GetProperty("HandRaised").SetValue(null, true); return true;
            case "Mic": typeof(QuickMenu).GetProperty("MicToggles").SetValue(menu, menu.MicToggles + 1); return true;
            case "PickLanguage":
                typeof(QuickMenu).GetProperty("Target").SetValue(menu, "fr");
                typeof(QuickMenu).GetProperty("LanguagePicks").SetValue(menu, menu.LanguagePicks + 1);
                return true;
        }
        return false;
    }

    static void Shoot(Tutorial t, Camera eye, RenderTexture rt, Texture2D strip, int frame)
    {
        Call(t, "Update");
        var card = t.transform.Find("Card");
        eye.transform.rotation = Quaternion.LookRotation(card.position - eye.transform.position, Vector3.up);
        eye.Render();
        RenderTexture.active = rt;
        strip.ReadPixels(new Rect(0, 0, W, H), frame * W, 0);
    }

    static object Call(object o, string name, params object[] args) => o.GetType().GetMethod(name, Any).Invoke(o, args);
    static object Get(object o, string name) => o.GetType().GetField(name, Any).GetValue(o);
    static void Set(object o, string name, object v) => o.GetType().GetField(name, Any).SetValue(o, v);
}
