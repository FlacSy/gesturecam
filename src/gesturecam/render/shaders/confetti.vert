// Tumbling confetti: real 3D quads with perspective.
#include "common/space.glsl"

in vec2 in_corner;
in vec3 i_pos;
in vec2 i_size;
in vec3 i_rot;
in vec3 i_color;
in float i_shape;
in float i_alpha;
out vec2 lc;
out vec3 col;
out vec3 n;
flat out int shape;
out float alpha;

void main() {
    mat3 R = rotXYZ(i_rot);
    vec3 p = i_pos + R * vec3(in_corner * i_size, 0.0);
    p.z = max(p.z, -focal * 0.8);
    gl_Position = toClip(project(p));
    lc = in_corner;
    col = i_color;
    n = R * vec3(0, 0, 1);
    shape = int(i_shape + 0.5);
    alpha = i_alpha;
}
