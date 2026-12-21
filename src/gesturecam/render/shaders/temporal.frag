// Temporal noise reduction for the camera image (camera resolution, BGR in/out).
// Static pixels are averaged over a few frames, which removes sensor grain; where the image changes (you
// move) the new frame wins at once, so moving parts do not smear.
uniform sampler2D cur;    // new camera frame
uniform sampler2D prev;   // previous output
uniform float strength;   // 0 = off, 1 = strongest
uniform bool reset;       // first frame or size change
in vec2 uv;
out vec4 f;

void main() {
    vec3 c = texture(cur, uv).rgb;
    if (reset || strength <= 0.0) { f = vec4(c, 1.0); return; }
    vec3 p = texture(prev, uv).rgb;
    // judge motion on a small neighbourhood so single noisy pixels do not count as movement
    vec2 px = 1.0 / vec2(textureSize(cur, 0));
    vec3 cs = c * 0.4 + (texture(cur, uv + vec2(px.x, 0)).rgb + texture(cur, uv - vec2(px.x, 0)).rgb
                       + texture(cur, uv + vec2(0, px.y)).rgb + texture(cur, uv - vec2(0, px.y)).rgb) * 0.15;
    vec3 ps = p * 0.4 + (texture(prev, uv + vec2(px.x, 0)).rgb + texture(prev, uv - vec2(px.x, 0)).rgb
                       + texture(prev, uv + vec2(0, px.y)).rgb + texture(prev, uv - vec2(0, px.y)).rgb) * 0.15;
    vec3 d3 = abs(cs - ps);
    float d = max(d3.r, max(d3.g, d3.b));
    float keep = mix(0.0, 0.8, strength);                  // share of history kept where nothing moves
    float alpha = mix(1.0 - keep, 1.0, smoothstep(0.025, 0.09, d));
    f = vec4(mix(p, c, alpha), 1.0);
}
