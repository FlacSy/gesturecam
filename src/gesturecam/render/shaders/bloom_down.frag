// Dual-filter (Kawase) downsample.
uniform sampler2D src;
uniform vec2 texel;
in vec2 uv;
out vec4 f;

void main() {
    vec3 s = texture(src, uv).rgb * 4.0;
    s += texture(src, uv - texel).rgb + texture(src, uv + texel).rgb;
    s += texture(src, uv + vec2(texel.x, -texel.y)).rgb + texture(src, uv - vec2(texel.x, -texel.y)).rgb;
    f = vec4(s / 8.0, 1.0);
}
