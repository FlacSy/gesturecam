#include "common/noise.glsl"
#include "common/streak_modes.glsl"

uniform float time;
in vec2 pp;
flat in vec2 a;
flat in vec2 b;
flat in float w;
in vec3 col;
in float alpha;
flat in int mode;
out vec4 f;

void main() {
    vec2 ba = b - a, pa = pp - a;
    float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-6), 0.0, 1.0);  // 0 at p0, 1 at p1
    float d = length(pa - ba * h);
    float x = d / max(w, 0.5);

    if (mode == MODE_LINE) {  // solid, premultiplied (balloon strings)
        float A = (1.0 - smoothstep(0.5, 1.0, x)) * alpha;
        f = vec4(col * A, A);
        return;
    }
    vec3 e;  // everything else is additive light
    if (mode == MODE_SPARK) {  // hot head at p1, fading tail
        e = col * exp(-x * x * 2.2) * mix(0.25, 1.0, h * h);
    } else if (mode == MODE_BEAM) {  // laser: core + glow + drifting haze, fades out far away
        float haze = 0.55 + 0.9 * fbm(pp * 0.012 + vec2(time * 0.3, 0.0));
        e = col * (exp(-x * x * 6.0) * 2.5 + exp(-x * x * 0.12) * 0.35 * haze) * (1.0 - smoothstep(0.55, 1.0, h));
    } else if (mode == MODE_RAIN) {
        e = col * exp(-x * x * 3.0) * smoothstep(0.0, 0.4, h);
    } else if (mode == MODE_EYE) {  // widening cone with a white-hot, flickering core
        float xx = d / max(w * (0.35 + 1.65 * h), 0.5);
        float energy = 0.75 + 0.5 * vnoise(vec2(h * 40.0 - time * 25.0, 0.5));
        e = col * (exp(-xx * xx * 7.0) * (3.2 - 1.2 * h) * energy + exp(-xx * xx * 0.5) * 0.55)
          + vec3(1.0, 0.85, 0.8) * exp(-xx * xx * 30.0) * 1.6 * (1.0 - h);
        e *= smoothstep(0.0, 0.03, h);
    } else {  // MODE_TUBE: neon
        e = col * (exp(-x * x * 3.5) * 1.5 + exp(-x * x * 0.25) * 0.35) + exp(-x * x * 14.0) * 0.25 * length(col);
    }
    f = vec4(e * alpha, 0.0);
}
