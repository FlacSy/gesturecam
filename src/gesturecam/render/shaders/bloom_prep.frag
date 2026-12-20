// Emission that should glow: back layer only where not hidden by the person or by solids.
uniform sampler2D backEmit, frontEmit, backSolid, mask;
uniform vec4 crop;
uniform bool behind;
in vec2 uv;
out vec4 f;

void main() {
    float m = behind ? smoothstep(0.32, 0.72, texture(mask, crop.xy + uv * crop.zw).r) : 0.0;
    vec3 back = texture(backEmit, uv).rgb * (1.0 - m) * (1.0 - texture(backSolid, uv).a);
    f = vec4(back + texture(frontEmit, uv).rgb, 1.0);
}
