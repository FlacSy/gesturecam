// "Image space": pixel (0,0) is the top-left of the image and y grows down. It maps to framebuffer
// row 0, so a plain glReadPixels returns rows top-down, which is what OpenCV expects.
uniform vec2 res;      // output size, px
uniform float focal;   // perspective focal length, px

vec4 toClip(vec2 px) { return vec4(px / res * 2.0 - 1.0, 0.0, 1.0); }

// Perspective around the image centre; z > 0 is farther away.
float depthScale(float z) { return focal / (focal + z); }
vec2 project(vec3 p) { return res * 0.5 + (p.xy - res * 0.5) * depthScale(p.z); }

mat3 rotXYZ(vec3 a) {
    float cx = cos(a.x), sx = sin(a.x), cy = cos(a.y), sy = sin(a.y), cz = cos(a.z), sz = sin(a.z);
    mat3 rx = mat3(1, 0, 0, 0, cx, sx, 0, -sx, cx);
    mat3 ry = mat3(cy, 0, -sy, 0, 1, 0, sy, 0, cy);
    mat3 rz = mat3(cz, sz, 0, -sz, cz, 0, 0, 0, 1);
    return rz * ry * rx;
}
