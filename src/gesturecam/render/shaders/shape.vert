// 3D shapes drawn as raymarched impostors: one camera-facing quad per instance.
#include "common/space.glsl"

in vec2 in_corner;
in vec3 i_pos;
in float i_size;
in vec3 i_rot;
in vec3 i_color;
in float i_kind;
in float i_alpha;
out vec2 lc;
out vec3 col;
flat out int kind;
out float alpha;
flat out mat3 R;
out float pixel;  // one pixel in local units, for anti-aliasing

void main() {
    float sz = i_size * depthScale(i_pos.z);
    lc = in_corner * 1.3;
    // the local frame is y-up for shading; image space is y-down
    gl_Position = toClip(project(i_pos) + vec2(lc.x, -lc.y) * sz);
    col = i_color;
    kind = int(i_kind + 0.5);
    alpha = i_alpha;
    R = rotXYZ(i_rot);
    pixel = 1.0 / max(sz, 1.0);
}
