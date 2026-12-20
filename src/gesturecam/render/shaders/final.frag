// Bloom, highlight compression and post-processing (zoom punch, shake, RGB split, grade, grain).
// Output is BGR so the readback goes straight to OpenCV / pyvirtualcam.
#include "common/noise.glsl"

uniform sampler2D scene, bloom;
uniform float bloomStrength, flash;
uniform float pZoom, pSplit, pMono, pContrast, pVignette, pGrain, pInvert, pTime;
uniform vec2 pShift, pCenter, res;
uniform vec3 pTint;
in vec2 uv;
out vec4 f;

// Leaves camera colours alone and only compresses what goes above 0.82.
vec3 softClip(vec3 x) {
    vec3 k = vec3(0.82);
    return mix(x, k + (1.0 - k) * (1.0 - exp(-(x - k) / (1.0 - k))), step(k, x));
}

vec3 sampleScene(vec2 u) {
    u = clamp(u, vec2(0.001), vec2(0.999));
    return texture(scene, u).rgb + texture(bloom, u).rgb * bloomStrength;
}

void main() {
    vec2 u = (uv - pCenter) / pZoom + pCenter + pShift;
    vec3 c;
    if (pSplit > 0.01) {
        vec2 d = vec2(pSplit / res.x, pSplit * 0.35 / res.y);
        c = vec3(sampleScene(u + d).r, sampleScene(u).g, sampleScene(u - d).b);
    } else {
        c = sampleScene(u);
    }
    c = softClip(max(c + vec3(flash), 0.0));
    c = mix(c, vec3(dot(c, vec3(0.299, 0.587, 0.114))), pMono);
    c = clamp((c - 0.5) * pContrast + 0.5, 0.0, 1.0) * pTint;
    c *= 1.0 - pVignette * smoothstep(0.25, 0.8, length((uv - 0.5) * vec2(1.0, 0.8)));
    c += (hash(uv * res + fract(pTime * 7.13) * 100.0) - 0.5) * pGrain;
    c = mix(c, 1.0 - c, pInvert);
    f = vec4(clamp(c.bgr, 0.0, 1.0), 1.0);
}
