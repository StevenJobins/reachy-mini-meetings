// The robot video on its piece of sphere. ZTest Always: the sphere is further away than the floor below it.
// Reachy 2 (_Stereo = 1): its left camera to the left eye, its right camera to the right eye. The sphere is then
// centred on each eye instead of between them: what is far away in the two pictures (the same place in both) is then
// seen far away, and what is near gets its depth from the two cameras alone, not from the sphere's 3 m.
Shader "Reachy/VideoSphere"
{
    Properties
    {
        _MainTex ("Video", 2D) = "white" {}
        _RightTex ("Video, right eye (Reachy 2)", 2D) = "white" {}
        _Stereo ("Two pictures, one per eye", Float) = 0
        _RightUShift ("Right picture shifted by (picture widths)", Float) = 0
        _Color ("Color", Color) = (1, 1, 1, 1)
        _Sharpen ("Sharpen", Range(0, 2)) = 0.8
        _Coring ("Sharpen only details stronger than", Range(0, 0.1)) = 0.012
        _Overshoot ("Sharpened edges may go past their neighbours by", Range(0, 0.2)) = 0.03
    }
    SubShader
    {
        Tags { "RenderType" = "Transparent" "Queue" = "Geometry+100" "RenderPipeline" = "UniversalPipeline" }
        Pass
        {
            Blend SrcAlpha OneMinusSrcAlpha   // soft edges: the live picture blends into the room panorama
            ZWrite Off
            ZTest Always
            Cull Off

            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile_instancing
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"

            #if defined(USING_STEREO_MATRICES)
                #define EYE_INDEX unity_StereoEyeIndex
            #else
                #define EYE_INDEX 0
            #endif

            struct Attributes
            {
                float4 positionOS : POSITION;
                float2 uv : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float2 uv : TEXCOORD0;      // in this eye's picture
                float2 uvMesh : TEXCOORD1;  // on the sphere piece, for its soft edge
                UNITY_VERTEX_OUTPUT_STEREO
            };

            TEXTURE2D(_MainTex);
            TEXTURE2D(_RightTex);
            SAMPLER(sampler_MainTex);

            CBUFFER_START(UnityPerMaterial)
                float4 _MainTex_ST;
                half4 _Color;
                float4 _MainTex_TexelSize;
                half _Sharpen;
                half _Coring;
                half _Overshoot;
                float _Stereo;
                float _RightUShift;
            CBUFFER_END

            Varyings vert(Attributes v)
            {
                Varyings o;
                UNITY_SETUP_INSTANCE_ID(v);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(o);
                float3 positionWS = TransformObjectToWorld(v.positionOS.xyz);
                float3 centreWS = TransformObjectToWorld(float3(0, 0, 0));
                positionWS += _Stereo * (GetCameraPositionWS() - centreWS);   // this eye's own sphere
                o.positionCS = TransformWorldToHClip(positionWS);
                o.uvMesh = v.uv;
                o.uv = TRANSFORM_TEX(v.uv, _MainTex);
                o.uv.x += _Stereo * EYE_INDEX * _RightUShift;
                return o;
            }

            half3 Video(float2 uv, bool right)
            {
                if (right) return SAMPLE_TEXTURE2D(_RightTex, sampler_MainTex, uv).rgb;
                return SAMPLE_TEXTURE2D(_MainTex, sampler_MainTex, uv).rgb;
            }

            half4 frag(Varyings i) : SV_Target
            {
                UNITY_SETUP_STEREO_EYE_INDEX_POST_VERTEX(i);
                bool right = _Stereo > 0.5 && EYE_INDEX == 1;
                float2 e = min(min(i.uvMesh, 1 - i.uvMesh), min(i.uv, 1 - i.uv));
                float edge = smoothstep(0, 0.03, e.x) * smoothstep(0, 0.04, e.y);
                // Sharpening: the picture is spread over a wide angle and softened by the video coding; adding back
                // the difference to the four neighbours makes edges (faces, text on a screen) crisper. A plain
                // unsharp mask also lifts the coding's faint blocks and the camera's noise, which then shimmer
                // (the picture was called "pixelated" on 2026-12-10), so: brightness only (no coloured fringes),
                // differences below _Coring left alone (noise, block edges of a few levels), and no edge brighter or
                // darker than its neighbours by more than _Overshoot (no halos). Same five samples as before.
                float2 d = _MainTex_TexelSize.xy;
                half3 c = Video(i.uv, right);
                half3 up = Video(i.uv + float2(0, d.y), right), down = Video(i.uv - float2(0, d.y), right);
                half3 east = Video(i.uv + float2(d.x, 0), right), west = Video(i.uv - float2(d.x, 0), right);
                half3 lo = min(c, min(min(up, down), min(east, west))), hi = max(c, max(max(up, down), max(east, west)));
                half detail = dot(c - (up + down + east + west) * 0.25, half3(0.299, 0.587, 0.114));
                detail = sign(detail) * max(abs(detail) - _Coring, 0);
                c = clamp(c + _Sharpen * detail, lo - _Overshoot, hi + _Overshoot);
                c = saturate(c);
                return half4(c * _Color.rgb, edge);
            }
            ENDHLSL
        }
    }
}
