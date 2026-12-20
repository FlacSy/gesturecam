// Glossy balloon / puffy heart / sphere: SDF raymarch + studio-like lighting.
#define KIND_BALLOON 0
#define KIND_HEART   1
#define KIND_SPHERE  2

uniform int maxSteps;  // quality preset

in vec2 lc;
in vec3 col;
flat in int kind;
in float alpha;
flat in mat3 R;
in float pixel;
out vec4 f;

float dot2(vec2 v) { return dot(v, v); }

float sdHeart2(vec2 p) {  // Inigo Quilez, exact 2D heart
    p.x = abs(p.x);
    if (p.y + p.x > 1.0) return sqrt(dot2(p - vec2(0.25, 0.75))) - sqrt(2.0) / 4.0;
    return sqrt(min(dot2(p - vec2(0.0, 1.0)), dot2(p - 0.5 * max(p.x + p.y, 0.0)))) * sign(p.x - p.y);
}

float smin(float a, float b, float k) {
    float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
    return mix(b, a, h) - k * h * (1.0 - h);
}

float sdf(vec3 p) {
    if (kind == KIND_BALLOON) {  // tapered ellipsoid + knot
        float t = smoothstep(0.35, -1.0, p.y);
        vec3 q = p;
        q.xz /= (1.0 - 0.38 * t);
        float body = (length(q / vec3(0.78, 0.92, 0.78)) - 1.0) * 0.74 * (1.0 - 0.38 * t);
        float knot = length(p - vec3(0.0, -0.97, 0.0)) - 0.075;
        return smin(body, knot, 0.06);
    }
    if (kind == KIND_HEART) {  // 2D heart inflated into a pillow
        vec3 q = p * 0.62;
        q.y += 0.56;
        float d2 = sdHeart2(q.xy);
        float thickness = 0.07 + 0.34 * sqrt(max(-d2, 0.0));
        return (max(d2, abs(q.z) - thickness) - 0.035) / 0.62 * 0.6;
    }
    return length(p) - 0.9;
}

vec3 normalAt(vec3 p) {
    const vec2 k = vec2(1, -1) * 0.0025;
    return normalize(k.xyy * sdf(p + k.xyy) + k.yyx * sdf(p + k.yyx) + k.yxy * sdf(p + k.yxy) + k.xxx * sdf(p + k.xxx));
}

void main() {
    mat3 Rt = transpose(R);
    vec3 ro = Rt * vec3(lc, 2.0);
    vec3 rd = Rt * vec3(0.0, 0.0, -1.0);
    float t = 0.0, dmin = 1e9;
    bool hit = false;
    vec3 p = ro;
    for (int i = 0; i < maxSteps; i++) {
        p = ro + rd * t;
        float d = sdf(p);
        dmin = min(dmin, d);
        if (d < 0.0015) { hit = true; break; }
        t += d;
        if (t > 4.0) break;
    }
    float coverage = hit ? 1.0 : 1.0 - smoothstep(0.0, pixel * 1.5, dmin);
    if (coverage <= 0.0) discard;

    vec3 n = R * normalAt(p);  // view space: z towards the camera, y up
    vec3 V = vec3(0, 0, 1);
    vec3 key = normalize(vec3(-0.55, 0.75, 0.65));
    vec3 fill = normalize(vec3(0.7, -0.25, 0.45));
    float dif = max(dot(n, key), 0.0);
    float fil = max(dot(n, fill), 0.0);
    float edge = 1.0 - max(n.z, 0.0);
    float fres = pow(edge, 3.0);
    vec3 r = reflect(-V, n);
    // a soft "studio window" in the reflection is what sells the gloss
    float window = smoothstep(0.10, 0.0, abs(r.x + 0.42) - 0.16) * smoothstep(0.10, 0.0, abs(r.y - 0.55) - 0.20);
    float nh = max(dot(n, normalize(key + V)), 0.0);
    float spec = pow(nh, 90.0), broad = pow(nh, 10.0);

    vec3 c;
    if (kind == KIND_BALLOON) {  // thin latex lets light through at the edges
        c = col * (0.22 + 0.70 * dif + 0.22 * fil) + col * 0.45 * pow(edge, 1.6);
        c += window * 0.55 + spec * 0.9 + broad * 0.10 + fres * 0.25 * (col + 0.3);
    } else if (kind == KIND_HEART) {
        c = col * (0.25 + 0.68 * dif + 0.25 * fil) + col * 0.25 * pow(edge, 2.0);
        c += window * 0.45 + spec + broad * 0.12 + fres * 0.3 * (col * 0.6 + 0.4);
    } else {
        c = col * (0.3 + 0.6 * dif) + window * 0.6 + spec + fres * 0.4;
    }
    float a = alpha * coverage;
    f = vec4(c * a, a);
}
