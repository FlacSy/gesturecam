// A quad around the segment p0 -> p1, wide enough for the glow of the given mode.
#include "common/space.glsl"
#include "common/streak_modes.glsl"

in vec2 in_corner;
in vec2 i_p0;
in vec2 i_p1;
in float i_width;
in vec3 i_color;
in float i_alpha;
in float i_mode;
out vec2 pp;
flat out vec2 a;
flat out vec2 b;
flat out float w;
out vec3 col;
out float alpha;
flat out int mode;

void main() {
    mode = int(i_mode + 0.5);
    vec2 d = i_p1 - i_p0;
    float len = length(d);
    vec2 dir = len > 1e-3 ? d / len : vec2(1, 0);
    vec2 side = vec2(-dir.y, dir.x);
    float reach = mode == MODE_EYE ? 10.0 : (mode == MODE_BEAM ? 5.0 : 2.5);
    vec2 px = mix(i_p0, i_p1, in_corner.x * 0.5 + 0.5) + (dir * in_corner.x + side * in_corner.y) * i_width * reach;
    gl_Position = toClip(px);
    pp = px;
    a = i_p0;
    b = i_p1;
    w = i_width;
    col = i_color;
    alpha = i_alpha;
}
