// Emoji sprites tilted in 3D; the same pass draws their soft drop shadow when `shadow` is set.
#include "common/space.glsl"

in vec2 in_corner;
in vec2 i_pos;
in float i_size;
in vec3 i_rot;
in float i_alpha;
in float i_layer;
uniform bool shadow;
out vec2 uv;
flat out float layer;
out float alpha;
flat out mat3 R;

void main() {
    R = rotXYZ(i_rot);
    vec3 off = R * vec3(in_corner * i_size * 0.5, 0.0);
    vec2 centre = i_pos + (shadow ? vec2(0.05, 0.07) * i_size : vec2(0.0));
    gl_Position = toClip(centre + off.xy * depthScale(off.z) * (shadow ? 1.04 : 1.0));
    uv = in_corner * 0.5 + 0.5;
    layer = i_layer;
    alpha = i_alpha;
}
