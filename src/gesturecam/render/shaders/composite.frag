// background | back effects | person | front effects, with grading and light from the effects.
#include "common/noise.glsl"

uniform sampler2D cam;       // BGR, full camera frame
uniform sampler2D camBlur;   // premultiplied by background weight, alpha = weight
uniform sampler2D bgImage;   // RGB replacement image, output space
uniform sampler2D mask;      // person probability, camera space
uniform sampler2D backSolid, backEmit, frontSolid, frontEmit;
uniform vec4 crop;
uniform vec2 maskTexel;
uniform int bgMode;          // 0 camera, 1 blur, 2 image
uniform bool behind;         // back layer goes behind the person
uniform float darken, desat, haze, time;
uniform vec3 tint;
uniform vec3 light;          // coloured light emitted by effects
uniform vec2 aspect;
uniform vec2 camLevels;      // x: gain, y: gamma (low-light boost applied to the camera image)
in vec2 uv;
out vec4 f;

float maskAt(vec2 m) {
    float s = texture(mask, m).r * 0.36;
    s += (texture(mask, m + vec2(maskTexel.x, 0)).r + texture(mask, m - vec2(maskTexel.x, 0)).r
        + texture(mask, m + vec2(0, maskTexel.y)).r + texture(mask, m - vec2(0, maskTexel.y)).r) * 0.16;
    return smoothstep(0.32, 0.72, s);
}

vec3 grade(vec3 c, float k) {
    float l = dot(c, vec3(0.299, 0.587, 0.114));
    c = mix(c, vec3(l), desat * k);
    c *= mix(vec3(1.0), tint, k);
    return c * (1.0 - darken * k);
}

vec3 blurredBackground() {
    vec4 b = texture(camBlur, uv);
    if (b.a > 0.02) return b.rgb / b.a;
    vec4 wide = texture(camBlur, uv, 3.0);  // fully covered by the person: borrow from farther away
    return wide.rgb / max(wide.a, 1e-3);
}

void main() {
    vec2 cu = crop.xy + uv * crop.zw;
    vec3 c = pow(clamp(texture(cam, cu).bgr * camLevels.x, 0.0, 1.0), vec3(1.0 / camLevels.y));
    float m = maskAt(cu);

    // thin rim where the silhouette ends, lit by the effects
    vec2 mt = maskTexel * 1.8;
    float inner = (maskAt(cu + vec2(mt.x, 0)) + maskAt(cu - vec2(mt.x, 0))
                 + maskAt(cu + vec2(0, mt.y)) + maskAt(cu - vec2(0, mt.y))) * 0.25;
    float rim = pow(clamp((1.0 - inner) * 1.8, 0.0, 1.0), 1.5) * m;

    vec3 bg = bgMode == 1 ? blurredBackground() : (bgMode == 2 ? texture(bgImage, uv).rgb : c);
    vec3 person = grade(c, 0.55);
    bg = grade(bg, 1.0);

    if (haze > 0.001) {
        vec2 p = uv * aspect * 2.5;
        float n = fbm(p + vec2(time * 0.07, -time * 0.05)) * fbm(p * 0.6 - vec2(time * 0.04, 0.0));
        bg += (light * 0.18 + vec3(0.02)) * n * haze * 2.0;
    }
    person += light * (0.08 + rim * 0.18);
    bg += light * 0.12;

    vec4 bs = texture(backSolid, uv);
    vec3 be = texture(backEmit, uv).rgb;
    vec4 fs = texture(frontSolid, uv);
    vec3 fe = texture(frontEmit, uv).rgb;

    vec3 col;
    if (behind) {
        col = mix((bg + be) * (1.0 - bs.a) + bs.rgb, person, m);
    } else {
        col = (mix(bg, person, m) + be) * (1.0 - bs.a) + bs.rgb;
    }
    f = vec4(col * (1.0 - fs.a) + fs.rgb + fe, 1.0);
}
