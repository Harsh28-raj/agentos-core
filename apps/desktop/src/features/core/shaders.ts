/** GLSL for the AI core (SPEC-P1.10). `snoise` is Ashima Arts / Stefan Gustavson's 3D simplex noise
 *  (webgl-noise, MIT license, https://github.com/ashima/webgl-noise). */

const SIMPLEX_NOISE = /* glsl */ `
vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec4 mod289(vec4 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec4 permute(vec4 x) { return mod289(((x * 34.0) + 10.0) * x); }
vec4 taylorInvSqrt(vec4 r) { return 1.79284291400159 - 0.85373472095314 * r; }
float snoise(vec3 v) {
  const vec2 C = vec2(1.0 / 6.0, 1.0 / 3.0);
  const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);
  vec3 i = floor(v + dot(v, C.yyy));
  vec3 x0 = v - i + dot(i, C.xxx);
  vec3 g = step(x0.yzx, x0.xyz);
  vec3 l = 1.0 - g;
  vec3 i1 = min(g.xyz, l.zxy);
  vec3 i2 = max(g.xyz, l.zxy);
  vec3 x1 = x0 - i1 + C.xxx;
  vec3 x2 = x0 - i2 + C.yyy;
  vec3 x3 = x0 - D.yyy;
  i = mod289(i);
  vec4 p = permute(permute(permute(i.z + vec4(0.0, i1.z, i2.z, 1.0)) + i.y + vec4(0.0, i1.y, i2.y, 1.0))
    + i.x + vec4(0.0, i1.x, i2.x, 1.0));
  float n_ = 0.142857142857;
  vec3 ns = n_ * D.wyz - D.xzx;
  vec4 j = p - 49.0 * floor(p * ns.z * ns.z);
  vec4 x_ = floor(j * ns.z);
  vec4 y_ = floor(j - 7.0 * x_);
  vec4 x = x_ * ns.x + ns.yyyy;
  vec4 y = y_ * ns.x + ns.yyyy;
  vec4 h = 1.0 - abs(x) - abs(y);
  vec4 b0 = vec4(x.xy, y.xy);
  vec4 b1 = vec4(x.zw, y.zw);
  vec4 s0 = floor(b0) * 2.0 + 1.0;
  vec4 s1 = floor(b1) * 2.0 + 1.0;
  vec4 sh = -step(h, vec4(0.0));
  vec4 a0 = b0.xzyw + s0.xzyw * sh.xxyy;
  vec4 a1 = b1.xzyw + s1.xzyw * sh.zzww;
  vec3 p0 = vec3(a0.xy, h.x);
  vec3 p1 = vec3(a0.zw, h.y);
  vec3 p2 = vec3(a1.xy, h.z);
  vec3 p3 = vec3(a1.zw, h.w);
  vec4 norm = taylorInvSqrt(vec4(dot(p0, p0), dot(p1, p1), dot(p2, p2), dot(p3, p3)));
  p0 *= norm.x; p1 *= norm.y; p2 *= norm.z; p3 *= norm.w;
  vec4 m = max(0.5 - vec4(dot(x0, x0), dot(x1, x1), dot(x2, x2), dot(x3, x3)), 0.0);
  m = m * m;
  return 105.0 * dot(m * m, vec4(dot(p0, x0), dot(p1, x1), dot(p2, x2), dot(p3, x3)));
}
`

export const CORE_VERTEX = /* glsl */ `
uniform float uTime;
uniform float uEnergy;
varying vec3 vNormal;
varying vec3 vView;
varying vec3 vSurface;
varying float vNoise;
${SIMPLEX_NOISE}
void main() {
  // two octaves: a slow large swell (kept small so the silhouette stays round) + fine surface energy
  float swell = snoise(normal * 1.2 + vec3(uTime * 0.25));
  float detail = snoise(normal * 4.0 + vec3(uTime * 0.6));
  float n = swell * 0.6 + detail * 0.4;
  vNoise = n;
  vec3 displaced = position + normal * (swell * (0.003 + 0.007 * uEnergy) + detail * (0.002 + 0.004 * uEnergy));
  vec4 mv = modelViewMatrix * vec4(displaced, 1.0);
  vView = normalize(-mv.xyz);
  vNormal = normalize(normalMatrix * normal);
  vSurface = normal;
  gl_Position = projectionMatrix * mv;
}
`

export const CORE_FRAGMENT = /* glsl */ `
uniform vec3 uPrimary;
uniform vec3 uSecondary;
uniform float uEnergy;
uniform float uTime;
varying vec3 vNormal;
varying vec3 vView;
varying vec3 vSurface;
varying float vNoise;

// A tilted latitude/longitude lattice follows the mesh when the core rotates.
// Fade dense dots near each pole and soften their edges using the screen-space footprint.
float surfaceLattice(vec2 angles, float poleDistance) {
  const vec2 GRID_DENSITY = vec2(56.0, 27.0);
  vec2 tile = angles * GRID_DENSITY;
  vec2 cell = fract(tile) - 0.5;
  float footprint = clamp(max(fwidth(tile.x), fwidth(tile.y)), 0.035, 0.22);
  float dotIntensity = 1.0 - smoothstep(0.08, 0.12 + footprint, length(cell));
  float latitudeLine = 1.0 - smoothstep(0.008, 0.035 + footprint, abs(cell.y));
  return (dotIntensity + latitudeLine * 0.09) * smoothstep(0.16, 0.52, poleDistance);
}

void main() {
  const float PI = 3.14159265;
  const mat2 AXIS_TILT = mat2(0.94, 0.342, -0.342, 0.94);
  vec3 axis = normalize(vSurface);
  axis.xy = AXIS_TILT * axis.xy;
  float safeX = axis.x < 0.0 ? min(axis.x, -0.0001) : max(axis.x, 0.0001);
  float longitude = atan(axis.z, safeX);
  float latitude = asin(clamp(axis.y, -1.0, 1.0));
  vec2 angles = vec2(longitude / (2.0 * PI), latitude / PI) + 0.5;

  float fresnel = pow(1.0 - clamp(dot(normalize(vNormal), normalize(vView)), 0.0, 1.0), 2.4);
  float tint = smoothstep(-0.58, 0.64, axis.x * 0.65 + axis.y * 0.55 + vNoise * 0.5);
  vec3 body = mix(uSecondary, uPrimary, tint);
  vec3 light = mix(body, uPrimary, 0.28);
  // The rim is lit in the primary colour from the upper left and in the secondary one from the lower right.
  vec3 facing = normalize(vNormal);
  vec3 rim = mix(uPrimary, uSecondary, smoothstep(-0.55, 0.75, facing.x * 0.75 - facing.y * 0.65));
  // The two broad waves use integer longitude frequencies so they join at the seam.
  float wave = sin(latitude * 7.0 + longitude * 2.0 + sin(longitude * 2.0 + uTime) * 0.55);
  float ribbon = smoothstep(0.76, 0.98, wave);
  float ribbonEdge = smoothstep(0.94, 0.999, wave);
  float lattice = surfaceLattice(angles, length(axis.xz));
  float edgeLight = min(1.0, fresnel * 1.35);
  vec3 color = body * (0.045 + 0.09 * uEnergy) + light * lattice * (0.42 + 0.26 * uEnergy)
    + body * ribbon * (0.15 + 0.22 * uEnergy) + light * ribbonEdge * 0.23
    + mix(rim, vec3(0.72, 0.88, 1.0), 0.22) * edgeLight * (0.95 + 0.6 * uEnergy);
  gl_FragColor = vec4(color, 0.93);
  #include <colorspace_fragment>
}
`

export const GLOW_VERTEX = /* glsl */ `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`

export const GLOW_FRAGMENT = /* glsl */ `
uniform vec3 uPrimary;
uniform float uEnergy;
varying vec2 vUv;
void main() {
  float d = distance(vUv, vec2(0.5));
  float a = pow(smoothstep(0.5, 0.0, d), 2.0) * (0.35 + 0.55 * uEnergy);
  gl_FragColor = vec4(uPrimary * a, a);
}
`
