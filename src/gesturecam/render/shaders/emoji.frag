// "Puffy" emoji: a height field from the blurred alpha gives normals for embossed lighting.
uniform sampler2DArray tex;  // premultiplied RGBA, with mipmaps
uniform bool shadow;
in vec2 uv;
flat in float layer;
in float alpha;
flat in mat3 R;
out vec4 f;

float height(vec2 u) {
    return textureLod(tex, vec3(u, layer), 3.0).a * 0.5 + textureLod(tex, vec3(u, layer), 4.0).a * 0.35
         + textureLod(tex, vec3(u, layer), 5.0).a * 0.15;
}

void main() {
    if (shadow) {
        f = vec4(0.0, 0.0, 0.0, textureLod(tex, vec3(uv, layer), 4.5).a * 0.38 * alpha);
        return;
    }
    vec4 s = texture(tex, vec3(uv, layer));
    if (s.a < 0.003) discard;
    vec2 e = vec2(1.0 / 64.0, 0.0);
    vec3 n = R * normalize(vec3(-(height(uv + e.xy) - height(uv - e.xy)) * 3.0,
                                -(height(uv + e.yx) - height(uv - e.yx)) * 3.0, 1.0));
    vec3 L = normalize(vec3(-0.5, -0.7, 0.6));
    float spec = pow(max(dot(n, normalize(L + vec3(0, 0, 1))), 0.0), 40.0);
    float rim = pow(1.0 - max(n.z, 0.0), 2.0);
    vec3 c = s.rgb * (0.82 + 0.38 * dot(n, L)) + (spec * 0.55 + rim * 0.12) * s.a;
    f = vec4(c * alpha, s.a * alpha);
}
