// 9-tap separable Gaussian using linear-sampling offsets.
uniform sampler2D src;
uniform vec2 dir;  // texel size * direction
in vec2 uv;
out vec4 f;

void main() {
    vec4 c = texture(src, uv) * 0.2270270270;
    c += (texture(src, uv + dir * 1.3846153846) + texture(src, uv - dir * 1.3846153846)) * 0.3162162162;
    c += (texture(src, uv + dir * 3.2307692308) + texture(src, uv - dir * 3.2307692308)) * 0.0702702703;
    f = c;
}
