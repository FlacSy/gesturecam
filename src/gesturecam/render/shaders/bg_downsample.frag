// Camera -> quarter-res background with the person weighted out, so the blur has no halo.
uniform sampler2D src;   // camera, BGR
uniform sampler2D mask;  // person probability
uniform vec4 crop;       // uv rect of the camera shown in the output
uniform vec2 camLevels;  // gain, gamma (same as composite)
in vec2 uv;
out vec4 f;

void main() {
    vec2 u = crop.xy + uv * crop.zw;
    float w = 1.0 - smoothstep(0.08, 0.35, texture(mask, u).r);
    vec3 c = pow(clamp(texture(src, u).bgr * camLevels.x, 0.0, 1.0), vec3(1.0 / camLevels.y));
    f = vec4(c * w, w);
}
