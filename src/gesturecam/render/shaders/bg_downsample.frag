// Camera -> quarter-res background with the person weighted out, so the blur has no halo.
uniform sampler2D src;   // camera, BGR
uniform sampler2D mask;  // person probability
uniform vec4 crop;       // uv rect of the camera shown in the output
in vec2 uv;
out vec4 f;

void main() {
    vec2 u = crop.xy + uv * crop.zw;
    float w = 1.0 - smoothstep(0.08, 0.35, texture(mask, u).r);
    f = vec4(texture(src, u).bgr * w, w);
}
