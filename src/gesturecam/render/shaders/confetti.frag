#define SHAPE_RECT  0
#define SHAPE_ROUND 1
#define SHAPE_FOIL  2

in vec2 lc;
in vec3 col;
in vec3 n;
flat in int shape;
in float alpha;
out vec4 f;

void main() {
    float a = alpha;
    if (shape == SHAPE_ROUND) {
        float d = length(lc);
        a *= 1.0 - smoothstep(1.0 - fwidth(d) * 1.5, 1.0, d);
        if (a <= 0.0) discard;
    }
    vec3 N = normalize(n);
    vec3 L = normalize(vec3(-0.5, -0.7, 0.6));  // image space is y-down: light from the top-left
    float lambert = abs(dot(N, L));             // paper is lit from both sides
    float glint = pow(max(dot(reflect(-L, N * sign(N.z + 1e-4)), vec3(0, 0, 1)), 0.0), 24.0);
    vec3 c = col * (0.32 + 0.68 * lambert) + glint * (shape == SHAPE_FOIL ? 1.2 : 0.35);
    f = vec4(c * a, a);
}
