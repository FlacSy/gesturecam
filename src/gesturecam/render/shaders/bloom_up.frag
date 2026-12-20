// Dual-filter (Kawase) upsample, blended additively onto the next level.
uniform sampler2D src;
uniform vec2 texel;
in vec2 uv;
out vec4 f;

void main() {
    vec2 t = texel;
    vec3 s = texture(src, uv + vec2(-t.x * 2.0, 0)).rgb + texture(src, uv + vec2(t.x * 2.0, 0)).rgb
           + texture(src, uv + vec2(0, -t.y * 2.0)).rgb + texture(src, uv + vec2(0, t.y * 2.0)).rgb;
    s += (texture(src, uv + vec2(-t.x, t.y)).rgb + texture(src, uv + vec2(t.x, t.y)).rgb
        + texture(src, uv + vec2(t.x, -t.y)).rgb + texture(src, uv + vec2(-t.x, -t.y)).rgb) * 2.0;
    f = vec4(s / 12.0, 1.0);
}
