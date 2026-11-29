const e=Object.freeze({defaultSupport:`wasm-required`,branchingSupport:`wasm-required`,organicSupport:`unsupported`,manualSupportPoints:`wasm-required`,modifierVolumes:`wasm-required`,pad:`wasm-required`,correction:`wasm-required`,hollowing:`unsupported`,drainHoles:`unsupported`,jsFallback:`single-object-contours-only`});var t=class extends Error{constructor(e,t){super(t),this.name=`SlaRequestError`,this.code=e}};const n=(e,n)=>{throw new t(e,n)},r=e=>typeof e==`object`&&!!e&&!Array.isArray(e)&&!(e instanceof ArrayBuffer)&&!ArrayBuffer.isView(e),i=e=>e instanceof ArrayBuffer||e instanceof Uint8Array,a=(e,t)=>Object.prototype.hasOwnProperty.call(e,t),o=e=>typeof e==`number`&&Number.isFinite(e),s=e=>typeof e==`string`&&e.length>0,c=(e,t)=>{if(e!==void 0)return r(e)||n(`SLA_INVALID_REQUEST`,`${t} must be an object`),e},l=(e,t)=>{if(e!==void 0)return(!Array.isArray(e)||e.length!==16||e.some(e=>!o(e)))&&n(`SLA_INVALID_REQUEST`,`${t} must be 16 finite numbers`),e},u=(e,t)=>{r(e)||n(`SLA_INVALID_REQUEST`,`${t} must be an object`),[`manual`,`automatic`,`island`,`slope`].includes(e.type)||n(`SLA_INVALID_REQUEST`,`${t}.type must be 'manual', 'automatic', 'island', or 'slope'`),(!Array.isArray(e.position)||e.position.length!==3||e.position.some(e=>!o(e)))&&n(`SLA_INVALID_REQUEST`,`${t}.position must be three finite numbers`);for(let r of[`radius`,`elevation`])a(e,r)&&(!o(e[r])||e[r]<0)&&n(`SLA_INVALID_REQUEST`,`${t}.${r} must be a non-negative finite number`);for(let r of[`permanent`,`manual`])a(e,r)&&typeof e[r]!=`boolean`&&n(`SLA_INVALID_REQUEST`,`${t}.${r} must be boolean`);return e},d=(e,t)=>{r(e)||n(`SLA_INVALID_REQUEST`,`${t} must be an object`);for(let r of[`position`,`normal`])(!Array.isArray(e[r])||e[r].length!==3||e[r].some(e=>!o(e)))&&n(`SLA_INVALID_REQUEST`,`${t}.${r} must be three finite numbers`);for(let r of[`radius`,`height`])(!o(e[r])||e[r]<0)&&n(`SLA_INVALID_REQUEST`,`${t}.${r} must be a non-negative finite number`);return e},f=(e,t)=>(r(e)||n(`SLA_INVALID_REQUEST`,`${t} must be an object`),s(e.id)||n(`SLA_INVALID_REQUEST`,`${t}.id must be a non-empty string`),e.kind!==`blocker`&&e.kind!==`enforcer`&&n(`SLA_INVALID_REQUEST`,`${t}.kind must be 'blocker' or 'enforcer'`),i(e.stl)||n(`SLA_INVALID_REQUEST`,`${t}.stl must be an ArrayBuffer or Uint8Array`),l(e.transform,`${t}.transform`),c(e.settings,`${t}.settings`),e),p=(e,t)=>(r(e)||n(`SLA_INVALID_REQUEST`,`${t} must be an object`),s(e.id)||n(`SLA_INVALID_REQUEST`,`${t}.id must be a non-empty string`),l(e.transform,`${t}.transform`),c(e.settings,`${t}.settings`),e),m=(e,t,a)=>{let o=`objects[${t}]`;if(r(e)||n(`SLA_INVALID_REQUEST`,`${o} must be an object`),(!s(e.id)||a.has(e.id))&&n(`SLA_INVALID_REQUEST`,`${o}.id must be a unique non-empty string`),i(e.stl)||n(`SLA_INVALID_REQUEST`,`${o}.stl must be an ArrayBuffer or Uint8Array`),a.add(e.id),l(e.transform,`${o}.transform`),c(e.settings,`${o}.settings`),e.instances!==void 0){Array.isArray(e.instances)&&e.instances.length!==0||n(`SLA_INVALID_REQUEST`,`${o}.instances must be a non-empty array when present`);let t=/* @__PURE__ */ new Set;e.instances.forEach((e,r)=>{p(e,`${o}.instances[${r}]`),t.has(e.id)&&n(`SLA_INVALID_REQUEST`,`${o}.instances ids must be unique`),t.add(e.id)})}return e.supportPoints!==void 0&&(Array.isArray(e.supportPoints)||n(`SLA_INVALID_REQUEST`,`${o}.supportPoints must be an array`),e.supportPoints.forEach((e,t)=>u(e,`${o}.supportPoints[${t}]`))),e.modifierVolumes!==void 0&&(Array.isArray(e.modifierVolumes)||n(`SLA_INVALID_REQUEST`,`${o}.modifierVolumes must be an array`),e.modifierVolumes.forEach((e,t)=>f(e,`${o}.modifierVolumes[${t}]`))),e.drainHoles!==void 0&&(Array.isArray(e.drainHoles)||n(`SLA_INVALID_REQUEST`,`${o}.drainHoles must be an array`),e.drainHoles.forEach((e,t)=>d(e,`${o}.drainHoles[${t}]`))),e},h=e=>{let t=c(e,`support`);if(t)return a(t,`enabled`)&&typeof t.enabled!=`boolean`&&n(`SLA_INVALID_REQUEST`,`support.enabled must be boolean`),a(t,`enforcersOnly`)&&typeof t.enforcersOnly!=`boolean`&&n(`SLA_INVALID_REQUEST`,`support.enforcersOnly must be boolean`),a(t,`strategy`)&&![`default`,`branching`,`organic`].includes(t.strategy)&&n(`SLA_INVALID_REQUEST`,`support.strategy must be 'default', 'branching', or 'organic'`),t.strategy===`organic`&&n(`SLA_UNSUPPORTED_ORGANIC`,`Organic SLA supports are not available`),t},g=e=>{let t=c(e,`hollowing`);if(t)return a(t,`enabled`)&&typeof t.enabled!=`boolean`&&n(`SLA_INVALID_REQUEST`,`hollowing.enabled must be boolean`),t.enabled&&n(`SLA_UNSUPPORTED_HOLLOWING`,`SLA hollowing is not available`),t};function _(t){r(t)||n(`SLA_INVALID_REQUEST`,`SLA job must be an object`),a(t,`version`)&&t.version!==1&&n(`SLA_INVALID_REQUEST`,`SLA job version must be 1`),Array.isArray(t.objects)&&t.objects.length!==0||n(`SLA_INVALID_REQUEST`,`SLA job.objects must be a non-empty array`);let i=/* @__PURE__ */ new Set;t.objects.forEach((e,t)=>m(e,t,i)),t.objects.some(e=>e.drainHoles?.length)&&n(`SLA_UNSUPPORTED_HOLLOWING`,`SLA drain holes were preserved but require unsupported hollowing geometry`),c(t.settings,`settings`);let o=h(t.support),s=c(t.pad,`pad`),l=c(t.correction,`correction`),u=g(t.hollowing);return t.drainHoles!==void 0&&(Array.isArray(t.drainHoles)||n(`SLA_INVALID_REQUEST`,`drainHoles must be an array`),t.drainHoles.length&&n(`SLA_UNSUPPORTED_HOLLOWING`,`SLA drain holes require unsupported hollowing geometry`)),t.requiredCapabilities!==void 0&&((!Array.isArray(t.requiredCapabilities)||t.requiredCapabilities.some(t=>!a(e,t)))&&n(`SLA_INVALID_REQUEST`,`requiredCapabilities must name known SLA capabilities`),t.requiredCapabilities.includes(`organicSupport`)&&n(`SLA_UNSUPPORTED_ORGANIC`,`Organic SLA supports are not available`),(t.requiredCapabilities.includes(`hollowing`)||t.requiredCapabilities.includes(`drainHoles`))&&n(`SLA_UNSUPPORTED_HOLLOWING`,`SLA hollowing is not available`)),{version:1,...t,support:o,pad:s,correction:l,hollowing:u}}function v(e){r(e)||n(`SLA_INVALID_REQUEST`,`legacy SLA params must be an object`),e.support_tree_type===`organic`&&n(`SLA_UNSUPPORTED_ORGANIC`,`Organic SLA supports are not available`),e.hollowing_enable===!0&&n(`SLA_UNSUPPORTED_HOLLOWING`,`SLA hollowing is not available`),e.supports_enable===!0&&n(`SLA_FALLBACK_SUPPORTS`,`The JS SLA fallback cannot generate requested supports`),e.pad_enable===!0&&n(`SLA_FALLBACK_PAD`,`The JS SLA fallback cannot generate a requested pad`)}function y(e){let t=[];return e?.over_bed_model&&t.push(`over_bed_model`),t}function b(e){return e&&!e.error&&(e.warnings=y(e.stats)),e}const x=[`t_pass1_ms`,`t_surface_ms`,`t_support_ms`,`t_emit_ms`],S=[`t_contours_ms`,`t_sample_ms`,`t_tree_ms`,`t_raster_ms`,`t_emit_ms`];function C(e,t){let n=Math.max(0,Number(t)||0),r=Number(e?.layers)||0,i=Number(e?.path_segments)||0,a=(e?.sla?S:x).map(t=>Number(e?.[t])).filter(Number.isFinite);return{ms:n,kernelMs:a.length?a.reduce((e,t)=>e+t,0):null,layersPerSecond:n>0?r*1e3/n:0,msPerMsegment:i>0?n/(i/1e6):null}}function w(e,t){return e&&!e.error&&(e.throughput=C(e.stats,t)),e}const T=4294967295,E=`fn tid(g: vec3<u32>) -> u32 { return g.x + g.y * 16776960u; }`,D=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;                  // triangles, layers, emit
@group(0) @binding(1) var<storage, read> tris: array<f32>;
@group(0) @binding(2) var<storage, read> zs: array<vec2<f32>>;     // each layer's z as hi + lo
@group(0) @binding(3) var<storage, read_write> counts: array<u32>; // count mode: per triangle; emit mode: its first segment
@group(0) @binding(4) var<storage, read_write> segPoints: array<vec4<i32>>;   // x0 y0 x1 y1 (1e-6 mm)
@group(0) @binding(5) var<storage, read_write> segKeys: array<vec4<i32>>;     // the chain keys of both ends (1e-3 mm)
@group(0) @binding(6) var<storage, read_write> segLayer: array<u32>;
@group(0) @binding(7) var<uniform> dfZero: u32;

fn opaque(a: f32) -> f32 { return bitcast<f32>(bitcast<u32>(a) ^ dfZero); }
fn two_sum(a: f32, b: f32) -> vec2<f32> { let s = opaque(a + b); let bb = opaque(s - a); return vec2<f32>(s, opaque(a - opaque(s - bb)) + opaque(b - bb)); }
fn quick_two_sum(a: f32, b: f32) -> vec2<f32> { let s = opaque(a + b); return vec2<f32>(s, b - opaque(s - a)); }
fn df_add(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {
  var s = two_sum(a.x, b.x); let t = two_sum(a.y, b.y);
  s.y = s.y + t.x; s = quick_two_sum(s.x, s.y); s.y = s.y + t.y; return quick_two_sum(s.x, s.y); }
fn df_neg(a: vec2<f32>) -> vec2<f32> { return vec2<f32>(-a.x, -a.y); }
fn df_sub(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> { return df_add(a, df_neg(b)); }
fn two_prod(a: f32, b: f32) -> vec2<f32> { let p = opaque(a * b); return vec2<f32>(p, fma(a, b, -p)); }
fn df_mul(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> { var p = two_prod(a.x, b.x); p.y = p.y + (a.x * b.y + a.y * b.x); return quick_two_sum(p.x, p.y); }
fn df_div(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {
  let q1 = opaque(a.x / b.x); var r = df_sub(a, df_mul(b, vec2<f32>(q1, 0.0)));
  let q2 = opaque(r.x / b.x); r = df_sub(r, df_mul(b, vec2<f32>(q2, 0.0)));
  let q3 = opaque(r.x / b.x); return df_add(quick_two_sum(q1, q2), vec2<f32>(q3, 0.0)); }
// nearest integer of a df value below 2^31 in magnitude, ties away from zero (llround)
fn df_round_i32(a: vec2<f32>) -> i32 {
  let hiInt = round(a.x);
  let rest = two_sum(opaque(a.x - hiInt), a.y);
  let r = rest.x + rest.y;
  var fl = floor(r); let fr = opaque(r - fl);
  if (fr > 0.5 || (fr == 0.5 && r > 0.0)) { fl = fl + 1.0; }
  return i32(hiInt) + i32(fl);
}
${E}
fn vBelow(v: f32, L: u32) -> bool { let z = zs[L]; return v < z.x || (v == z.x && z.y > 0.0); }   // v < z exactly
fn zBelow(L: u32, v: f32) -> bool { let z = zs[L]; return z.x < v || (z.x == v && z.y < 0.0); }   // z < v exactly
fn vtx(t: u32, k: u32) -> vec3<f32> { let b = t * 9u + k * 3u; return vec3<f32>(tris[b], tris[b + 1u], tris[b + 2u]); }
fn df(v: f32) -> vec2<f32> { return vec2<f32>(v, 0.0); }
fn dfSign(a: vec2<f32>) -> f32 { if (a.x != 0.0) { return a.x; } return a.y; }
struct Cut { ok: bool, x0: vec2<f32>, y0: vec2<f32>, x1: vec2<f32>, y1: vec2<f32> }
fn cut(t: u32, L: u32) -> Cut {
  var r: Cut; r.ok = false;
  var cx: array<vec2<f32>, 2>; var cy: array<vec2<f32>, 2>; var n = 0u;
  let z = zs[L];
  for (var e = 0u; e < 3u; e = e + 1u) {
    let s = vtx(t, e); let en = vtx(t, (e + 1u) % 3u);
    let crosses = (vBelow(s.z, L) && !vBelow(en.z, L)) || (vBelow(en.z, L) && !vBelow(s.z, L));
    if (crosses) {
      if (n < 2u) {
        let f = df_div(df_sub(z, df(s.z)), df_sub(df(en.z), df(s.z)));
        cx[n] = df_add(df(s.x), df_mul(f, df_sub(df(en.x), df(s.x))));
        cy[n] = df_add(df(s.y), df_mul(f, df_sub(df(en.y), df(s.y))));
      }
      n = n + 1u;
    }
  }
  if (n != 2u) { return r; }
  let a = vtx(t, 0u); let b = vtx(t, 1u); let c = vtx(t, 2u);
  let e1x = df_sub(df(b.x), df(a.x)); let e1y = df_sub(df(b.y), df(a.y)); let e1z = df_sub(df(b.z), df(a.z));
  let e2x = df_sub(df(c.x), df(a.x)); let e2y = df_sub(df(c.y), df(a.y)); let e2z = df_sub(df(c.z), df(a.z));
  let nx = df_sub(df_mul(e1y, e2z), df_mul(e1z, e2y));
  let ny = df_sub(df_mul(e1z, e2x), df_mul(e1x, e2z));
  let dx = df_sub(cx[1], cx[0]); let dy = df_sub(cy[1], cy[0]);
  let along = df_sub(df_mul(dy, nx), df_mul(dx, ny));
  r.ok = true;
  if (dfSign(along) < 0.0) { r.x0 = cx[1]; r.y0 = cy[1]; r.x1 = cx[0]; r.y1 = cy[0]; }
  else { r.x0 = cx[0]; r.y0 = cy[0]; r.x1 = cx[1]; r.y1 = cy[1]; }
  return r;
}
fn firstLayer(zmin: f32) -> u32 {   // lower_bound: the first layer whose z is not below zmin
  var lo = 0u; var hi = P.y;
  while (lo < hi) { let mid = (lo + hi) / 2u; if (zBelow(mid, zmin)) { lo = mid + 1u; } else { hi = mid; } }
  return lo;
}
@compute @workgroup_size(256) fn main(@builtin(global_invocation_id) g: vec3<u32>) {
  let t = tid(g); if (t >= P.x) { return; }
  let a = vtx(t, 0u); let b = vtx(t, 1u); let c = vtx(t, 2u);
  let zmin = min(a.z, min(b.z, c.z)); let zmax = max(a.z, max(b.z, c.z));
  var L = firstLayer(zmin); var k = 0u;
  var out = 0u; if (P.z == 1u) { out = counts[t]; }
  loop {
    if (L >= P.y || !zBelow(L, zmax)) { break; }
    let r = cut(t, L);
    if (r.ok) {
      if (P.z == 1u) {
        let s = out + k;
        let m = df(1000000.0); let q = df(1000.0);
        segPoints[s] = vec4<i32>(df_round_i32(df_mul(r.x0, m)), df_round_i32(df_mul(r.y0, m)), df_round_i32(df_mul(r.x1, m)), df_round_i32(df_mul(r.y1, m)));
        segKeys[s] = vec4<i32>(df_round_i32(df_mul(r.x0, q)), df_round_i32(df_mul(r.y0, q)), df_round_i32(df_mul(r.x1, q)), df_round_i32(df_mul(r.y1, q)));
        segLayer[s] = L;
      }
      k = k + 1u;
    }
    L = L + 1u;
  }
  if (P.z == 0u) { counts[t] = k; }
}`,O=`
fn mix(h0: u32, v: u32) -> u32 { var h = h0 ^ (v * 0x9E3779B1u); h = (h ^ (h >> 16u)) * 0x85EBCA6Bu; h = (h ^ (h >> 13u)) * 0xC2B2AE35u; return h ^ (h >> 16u); }`,k=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;   // segments, table mask
@group(0) @binding(1) var<storage, read> segPoints: array<vec4<i32>>;
@group(0) @binding(2) var<storage, read> segLayer: array<u32>;
@group(0) @binding(3) var<storage, read_write> owner: array<atomic<u32>>;
@group(0) @binding(4) var<storage, read_write> headForward: array<atomic<u32>>;
@group(0) @binding(5) var<storage, read_write> headBackward: array<atomic<u32>>;
@group(0) @binding(6) var<storage, read_write> next: array<u32>;
@group(0) @binding(7) var<storage, read_write> dead: array<u32>;
${O}
${E}
fn startIsLow(p: vec4<i32>) -> bool { return p.x < p.z || (p.x == p.z && p.y < p.w); }
fn place(s: u32) -> vec4<i32> { let p = segPoints[s]; if (startIsLow(p)) { return p; } return vec4<i32>(p.z, p.w, p.x, p.y); }
fn samePlace(a: u32, b: u32) -> bool { return segLayer[a] == segLayer[b] && all(place(a) == place(b)); }
fn zeroLength(s: u32) -> bool { let p = segPoints[s]; return p.x == p.z && p.y == p.w; }
@compute @workgroup_size(256) fn insert(@builtin(global_invocation_id) g: vec3<u32>) {
  let s = tid(g); if (s >= P.x || zeroLength(s)) { return; }
  let pl = place(s);
  var slot = mix(mix(mix(mix(mix(0u, segLayer[s]), bitcast<u32>(pl.x)), bitcast<u32>(pl.y)), bitcast<u32>(pl.z)), bitcast<u32>(pl.w)) & P.y;
  loop {
    let o = atomicLoad(&owner[slot]);
    if (o == 0u) { let r = atomicCompareExchangeWeak(&owner[slot], 0u, s + 1u); if (r.exchanged) { break; } continue; }
    if (samePlace(o - 1u, s)) { break; }
    slot = (slot + 1u) & P.y;
  }
  if (startIsLow(segPoints[s])) { next[s] = atomicExchange(&headForward[slot], s + 1u); }
  else { next[s] = atomicExchange(&headBackward[slot], s + 1u); }
}
// the first min(forward, backward) of each direction by segment order die (exact duplicates: which ones is immaterial)
fn sortedList(head: u32, out: ptr<function, array<u32, 16>>) -> u32 {
  var n = 0u; var cur = head;
  while (cur != 0u && n < 16u) { (*out)[n] = cur - 1u; n = n + 1u; cur = next[cur - 1u]; }
  for (var i = 1u; i < n; i = i + 1u) { let v = (*out)[i]; var j = i; while (j > 0u && (*out)[j - 1u] > v) { (*out)[j] = (*out)[j - 1u]; j = j - 1u; } (*out)[j] = v; }
  return n;
}
@compute @workgroup_size(256) fn pair(@builtin(global_invocation_id) g: vec3<u32>) {
  let slot = tid(g); if (slot > P.y) { return; }
  if (atomicLoad(&owner[slot]) == 0u) { return; }
  var f: array<u32, 16>; var b: array<u32, 16>;
  let nf = sortedList(atomicLoad(&headForward[slot]), &f); let nb = sortedList(atomicLoad(&headBackward[slot]), &b);
  let pairs = min(nf, nb);
  for (var k = 0u; k < pairs; k = k + 1u) { dead[f[k]] = 1u; dead[b[k]] = 1u; }
}`,A=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;   // segments, table mask
@group(0) @binding(1) var<storage, read> segKeys: array<vec4<i32>>;
@group(0) @binding(2) var<storage, read> segLayer: array<u32>;
@group(0) @binding(3) var<storage, read> dead: array<u32>;
@group(0) @binding(4) var<storage, read_write> owner: array<atomic<u32>>;
@group(0) @binding(5) var<storage, read_write> startHead: array<atomic<u32>>;
@group(0) @binding(6) var<storage, read_write> endHead: array<atomic<u32>>;
@group(0) @binding(7) var<storage, read_write> startNext: array<u32>;
@group(0) @binding(8) var<storage, read_write> endNext: array<u32>;
@group(0) @binding(9) var<storage, read_write> successor: array<u32>;   // also [P.x]: matcher overflow count, [P.x+1]: open ends
${O}
${E}
fn slotOf(L: u32, x: i32, y: i32) -> u32 { return mix(mix(mix(0u, L), bitcast<u32>(x)), bitcast<u32>(y)) & P.y; }
@compute @workgroup_size(256) fn insertStarts(@builtin(global_invocation_id) g: vec3<u32>) {
  let s = tid(g); if (s >= P.x) { return; }
  successor[s] = ${T}u;
  if (dead[s] != 0u) { return; }
  let k = segKeys[s]; let L = segLayer[s];
  var slot = slotOf(L, k.x, k.y);
  loop {
    let o = atomicLoad(&owner[slot]);
    if (o == 0u) { let r = atomicCompareExchangeWeak(&owner[slot], 0u, s + 1u); if (r.exchanged) { break; } continue; }
    let other = o - 1u; let ok = segKeys[other];
    if (segLayer[other] == L && ok.x == k.x && ok.y == k.y) { break; }
    slot = (slot + 1u) & P.y;
  }
  startNext[s] = atomicExchange(&startHead[slot], s + 1u);
}
@compute @workgroup_size(256) fn insertEnds(@builtin(global_invocation_id) g: vec3<u32>) {
  let s = tid(g); if (s >= P.x || dead[s] != 0u) { return; }
  let k = segKeys[s]; let L = segLayer[s];
  var slot = slotOf(L, k.z, k.w);
  loop {
    let o = atomicLoad(&owner[slot]);
    if (o == 0u) { return; }   // no segment starts here: an open end (counted by the matcher's absence)
    let other = o - 1u; let ok = segKeys[other];
    if (segLayer[other] == L && ok.x == k.z && ok.y == k.w) { break; }
    slot = (slot + 1u) & P.y;
  }
  endNext[s] = atomicExchange(&endHead[slot], s + 1u);
}
fn sortedStarts(head: u32, out: ptr<function, array<u32, 16>>) -> u32 {
  var n = 0u; var cur = head;
  while (cur != 0u && n < 16u) { (*out)[n] = cur - 1u; n = n + 1u; cur = startNext[cur - 1u]; }
  if (cur != 0u) { return 17u; }
  for (var i = 1u; i < n; i = i + 1u) { let v = (*out)[i]; var j = i; while (j > 0u && (*out)[j - 1u] > v) { (*out)[j] = (*out)[j - 1u]; j = j - 1u; } (*out)[j] = v; }
  return n;
}
fn sortedEnds(head: u32, out: ptr<function, array<u32, 16>>) -> u32 {
  var n = 0u; var cur = head;
  while (cur != 0u && n < 16u) { (*out)[n] = cur - 1u; n = n + 1u; cur = endNext[cur - 1u]; }
  if (cur != 0u) { return 17u; }
  for (var i = 1u; i < n; i = i + 1u) { let v = (*out)[i]; var j = i; while (j > 0u && (*out)[j - 1u] > v) { (*out)[j] = (*out)[j - 1u]; j = j - 1u; } (*out)[j] = v; }
  return n;
}
// chain_polys' greedy walk at one key: an arriving end takes the smallest unused segment starting there. A segment whose
//  two ends share the key (a sub-micron sliver) is taken only when it comes first, and then its own end takes the next
//  start; one left over closes on itself (a 1-segment loop, which chain_polys drops). Arriving ends are served in
//  segment order — the kernel's order whenever one end arrives at a key, which is the manifold case.
@compute @workgroup_size(256) fn pairEnds(@builtin(global_invocation_id) g: vec3<u32>) {
  let slot = tid(g); if (slot > P.y) { return; }
  if (atomicLoad(&owner[slot]) == 0u) { return; }
  var st: array<u32, 16>; var en: array<u32, 16>;
  let ns = sortedStarts(atomicLoad(&startHead[slot]), &st); let ne = sortedEnds(atomicLoad(&endHead[slot]), &en);
  if (ns > 16u || ne > 16u) { successor[P.x] = 1u; return; }
  var used = 0u; var selfKey = 0u;   // bit masks over st
  for (var i = 0u; i < ns; i = i + 1u) { for (var j = 0u; j < ne; j = j + 1u) { if (en[j] == st[i]) { selfKey = selfKey | (1u << i); } } }
  for (var j = 0u; j < ne; j = j + 1u) {
    var arriving = en[j]; var isSelf = false;
    for (var i = 0u; i < ns; i = i + 1u) { if (st[i] == arriving) { isSelf = true; } }
    if (isSelf) { continue; }
    loop {
      var pick = 16u;
      for (var i = 0u; i < ns; i = i + 1u) { if ((used & (1u << i)) == 0u) { pick = i; break; } }
      if (pick == 16u) { break; }
      used = used | (1u << pick); successor[arriving] = st[pick];
      if ((selfKey & (1u << pick)) == 0u) { break; }
      arriving = st[pick];
    }
  }
  for (var i = 0u; i < ns; i = i + 1u) { if ((selfKey & (1u << i)) != 0u && (used & (1u << i)) == 0u) { successor[st[i]] = st[i]; } }
}`,j=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;   // segments, mode (0 init labels, 1 label round, 2 init ranks, 3 rank round)
@group(0) @binding(1) var<storage, read> successor: array<u32>;
@group(0) @binding(2) var<storage, read> dead: array<u32>;
@group(0) @binding(3) var<storage, read_write> valueIn: array<u32>;
@group(0) @binding(4) var<storage, read_write> nextIn: array<u32>;
@group(0) @binding(5) var<storage, read_write> valueOut: array<u32>;
@group(0) @binding(6) var<storage, read_write> nextOut: array<u32>;
@group(0) @binding(7) var<storage, read> label: array<u32>;
@group(0) @binding(8) var<storage, read> reach: array<u32>;   // NONE: not on a cycle
${E}
@compute @workgroup_size(256) fn main(@builtin(global_invocation_id) g: vec3<u32>) {
  let s = tid(g); if (s >= P.x) { return; }
  if (P.y == 0u) { if (dead[s] != 0u) { valueOut[s] = ${T}u; nextOut[s] = ${T}u; return; } valueOut[s] = s; nextOut[s] = successor[s]; return; }
  if (P.y == 2u) {
    let nx = successor[s];
    if (dead[s] != 0u || nx == ${T}u || reach[s] == ${T}u) { valueOut[s] = 0u; nextOut[s] = ${T}u; return; }
    if (nx == label[s]) { valueOut[s] = 0u; nextOut[s] = s; return; }   // the last segment before the head
    valueOut[s] = 1u; nextOut[s] = nx; return;
  }
  let nx = nextIn[s];
  if (nx == ${T}u) { valueOut[s] = valueIn[s]; nextOut[s] = nx; return; }
  if (P.y == 1u) { valueOut[s] = min(valueIn[s], valueIn[nx]); }
  else { if (nx == s) { valueOut[s] = valueIn[s]; } else { valueOut[s] = valueIn[s] + valueIn[nx]; } }
  nextOut[s] = nextIn[nx];
}`,M=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;   // segments, mode (0 mark, 1 flag)
@group(0) @binding(1) var<storage, read_write> reach: array<u32>;   // in: succ^(2^R), out: 0 on a cycle, NONE otherwise
@group(0) @binding(2) var<storage, read_write> hit: array<u32>;
${E}
@compute @workgroup_size(256) fn main(@builtin(global_invocation_id) g: vec3<u32>) {
  let s = tid(g); if (s >= P.x) { return; }
  if (P.y == 0u) { let r = reach[s]; if (r != ${T}u) { hit[r] = 1u; } return; }
  reach[s] = select(${T}u, 0u, hit[s] == 1u); }`,N=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;   // segments, heads (padded), layers, stage parameter
@group(0) @binding(1) var<storage, read> successor: array<u32>;
@group(0) @binding(2) var<storage, read> label: array<u32>;
@group(0) @binding(3) var<storage, read> rank: array<u32>;          // distance to the loop's last segment
@group(0) @binding(4) var<storage, read> segLayer: array<u32>;
@group(0) @binding(5) var<storage, read_write> headFlag: array<u32>; // flag, then (after the scan) the head's index
@group(0) @binding(6) var<storage, read_write> heads: array<vec2<u32>>; // (layer, head) sorted
@group(0) @binding(7) var<storage, read_write> polyOf: array<u32>;   // head segment -> sorted polygon index
@group(0) @binding(8) var<storage, read_write> loopStart: array<u32>;// per sorted polygon: its length, then (scan) its first slot
@group(0) @binding(9) var<storage, read_write> order: array<u32>;    // slot -> segment
@group(0) @binding(10) var<storage, read> reach: array<u32>;
${E}
fn closed(s: u32) -> bool { return successor[s] != ${T}u && reach[s] != ${T}u; }
fn isHead(s: u32) -> bool { return closed(s) && label[s] == s; }
@compute @workgroup_size(256) fn flagHeads(@builtin(global_invocation_id) g: vec3<u32>) {
  let s = tid(g); if (s >= P.x) { return; } headFlag[s] = select(0u, 1u, isHead(s)); }
@compute @workgroup_size(256) fn gatherHeads(@builtin(global_invocation_id) g: vec3<u32>) {
  let s = tid(g); if (s >= P.x) { return; }
  if (isHead(s)) { heads[headFlag[s]] = vec2<u32>(segLayer[s], s); } }
@compute @workgroup_size(256) fn padHeads(@builtin(global_invocation_id) g: vec3<u32>) {
  let i = tid(g) + P.w; if (i >= P.y) { return; } heads[i] = vec2<u32>(${T}u, ${T}u); }
fn less(a: vec2<u32>, b: vec2<u32>) -> bool { return a.x < b.x || (a.x == b.x && a.y < b.y); }
@compute @workgroup_size(256) fn bitonic(@builtin(global_invocation_id) g: vec3<u32>) {
  let i = tid(g); if (i >= P.y) { return; }
  let j = P.z; let k = P.w; let partner = i ^ j;
  if (partner <= i) { return; }
  let a = heads[i]; let b = heads[partner];
  let ascending = (i & k) == 0u;
  if (less(b, a) == ascending) { heads[i] = b; heads[partner] = a; }
}
@compute @workgroup_size(256) fn lengths(@builtin(global_invocation_id) g: vec3<u32>) {
  let p = tid(g); if (p >= P.w) { return; }
  let h = heads[p].y; polyOf[h] = p; loopStart[p] = rank[h] + 2u; }   // the kernel's n + 1 points: start(s0), end(s0..s(n-1))
@compute @workgroup_size(256) fn place(@builtin(global_invocation_id) g: vec3<u32>) {
  let s = tid(g); if (s >= P.x) { return; }
  if (!closed(s)) { return; }
  let p = polyOf[label[s]];
  let length = loopStart[p + 1u] - loopStart[p];
  order[loopStart[p] + 1u + (length - 2u - rank[s])] = s;
  if (label[s] == s) { order[loopStart[p]] = s | 0x80000000u; } }`,P=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;   // slots, polygons, layers, stage
@group(0) @binding(1) var<storage, read> order: array<u32>;
@group(0) @binding(2) var<storage, read> segPoints: array<vec4<i32>>;
@group(0) @binding(3) var<storage, read> segLayer: array<u32>;
@group(0) @binding(4) var<storage, read> successor: array<u32>;
@group(0) @binding(5) var<storage, read> loopStart: array<u32>;      // per polygon: first slot (P.y + 1 entries)
@group(0) @binding(6) var<storage, read_write> kept: array<u32>;     // per slot, then scanned
@group(0) @binding(7) var<storage, read_write> polyKept: array<u32>; // per polygon: kept count, then valid flag, then scanned
@group(0) @binding(8) var<storage, read_write> layerAcc: array<atomic<i32>>;  // per layer: minx miny maxx maxy count, pad
@group(0) @binding(9) var<storage, read_write> slotPoly: array<u32>; // slot -> polygon
${E}
fn pointOf(i: u32) -> vec2<i32> { let e = order[i]; let p = segPoints[e & 0x7fffffffu]; if ((e & 0x80000000u) != 0u) { return p.xy; } return p.zw; }
fn layerOf(i: u32) -> u32 { return segLayer[order[i] & 0x7fffffffu]; }
@compute @workgroup_size(256) fn slotPolygons(@builtin(global_invocation_id) g: vec3<u32>) {
  let p = tid(g); if (p >= P.y) { return; }
  for (var i = loopStart[p]; i < loopStart[p + 1u]; i = i + 1u) { slotPoly[i] = p; } }
// a point is kept unless it equals the next point of its loop (write_polygon), and the layer box takes every live end
@compute @workgroup_size(256) fn keep(@builtin(global_invocation_id) g: vec3<u32>) {
  let i = tid(g); if (i >= P.x) { return; }
  let p = slotPoly[i]; var nx = i + 1u; if (nx == loopStart[p + 1u]) { nx = loopStart[p]; }
  let a = pointOf(i); let b = pointOf(nx);
  kept[i] = select(0u, 1u, any(a != b));
  if (loopStart[p + 1u] - loopStart[p] < 3u) { return; }   // chain_polys keeps a loop of 3 points or more
  let L = layerOf(i);
  atomicMin(&layerAcc[L * 8u], a.x); atomicMin(&layerAcc[L * 8u + 1u], a.y);
  atomicMax(&layerAcc[L * 8u + 2u], a.x); atomicMax(&layerAcc[L * 8u + 3u], a.y); }
@compute @workgroup_size(256) fn polygonCounts(@builtin(global_invocation_id) g: vec3<u32>) {
  let p = tid(g); if (p >= P.y) { return; }
  var n = 0u; for (var i = loopStart[p]; i < loopStart[p + 1u]; i = i + 1u) { n = n + kept[i]; }
  polyKept[p] = select(0u, 1u, n >= 2u && loopStart[p + 1u] - loopStart[p] >= 3u); }
@compute @workgroup_size(256) fn keepValid(@builtin(global_invocation_id) g: vec3<u32>) {
  let i = tid(g); if (i >= P.x) { return; }
  let p = slotPoly[i];
  if (polyKept[p] == 0u) { kept[i] = 0u; } }`,F=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;   // slots, polygons, layers
@group(0) @binding(1) var<storage, read> order: array<u32>;
@group(0) @binding(2) var<storage, read> segPoints: array<vec4<i32>>;
@group(0) @binding(3) var<storage, read> segLayer: array<u32>;
@group(0) @binding(4) var<storage, read> keptFlag: array<u32>;   // per slot: kept (0/1)
@group(0) @binding(5) var<storage, read> keptAt: array<u32>;     // per slot: exclusive scan of kept
@group(0) @binding(6) var<storage, read> layerBox: array<i32>;   // per layer: minx miny maxx maxy, 8 words
@group(0) @binding(7) var<storage, read_write> points: array<vec2<i32>>;
@group(0) @binding(8) var<storage, read_write> layerCount: array<atomic<u32>>;
${E}
@compute @workgroup_size(256) fn main(@builtin(global_invocation_id) g: vec3<u32>) {
  let i = tid(g); if (i >= P.x || keptFlag[i] == 0u) { return; }
  let e = order[i]; let s = e & 0x7fffffffu; let L = segLayer[s];
  var q = segPoints[s].zw; if ((e & 0x80000000u) != 0u) { q = segPoints[s].xy; }
  points[keptAt[i]] = q - vec2<i32>(layerBox[L * 8u], layerBox[L * 8u + 1u]);
  atomicAdd(&layerCount[L], 1u); }`,I=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;   // slots, polygons, layers, cell size
@group(0) @binding(1) var<storage, read> layerBox: array<i32>;
@group(0) @binding(2) var<storage, read_write> layerStart: array<u32>;   // per layer count, scanned (L + 1)
@group(0) @binding(3) var<storage, read_write> layerInfo: array<u32>;    // gw gh cellOffset 0
@group(0) @binding(4) var<storage, read> polyValidAt: array<u32>;        // scanned valid flags (P.y + 1)
@group(0) @binding(5) var<storage, read> loopStart: array<u32>;
@group(0) @binding(6) var<storage, read> keptAt: array<u32>;
@group(0) @binding(7) var<storage, read> order: array<u32>;
@group(0) @binding(8) var<storage, read> segLayer: array<u32>;
@group(0) @binding(9) var<storage, read_write> polyInfo: array<u32>;     // start count layerStart layerEnd; polyLayer after
${E}
@compute @workgroup_size(1) fn cells() {   // a serial pass over the layers (hundreds)
  var cells = 0u;
  for (var L = 0u; L < P.z; L = L + 1u) {
    var gw = 1u; var gh = 1u;
    if (layerBox[L * 8u + 2u] >= layerBox[L * 8u]) {
      gw = u32(layerBox[L * 8u + 2u] - layerBox[L * 8u]) / P.w + 1u; gh = u32(layerBox[L * 8u + 3u] - layerBox[L * 8u + 1u]) / P.w + 1u; }
    layerInfo[L * 4u] = gw; layerInfo[L * 4u + 1u] = gh; layerInfo[L * 4u + 2u] = cells; layerInfo[L * 4u + 3u] = 0u;
    cells = cells + gw * gh;
  }
  layerInfo[P.z * 4u] = cells; }
@compute @workgroup_size(256) fn polygons(@builtin(global_invocation_id) g: vec3<u32>) {
  let p = tid(g); if (p >= P.y) { return; }
  if (polyValidAt[p + 1u] == polyValidAt[p]) { return; }
  let q = polyValidAt[p];
  let first = keptAt[loopStart[p]]; let count = keptAt[loopStart[p + 1u]] - first;
  let L = segLayer[order[loopStart[p]] & 0x7fffffffu];
  polyInfo[q * 4u] = first; polyInfo[q * 4u + 1u] = count; polyInfo[q * 4u + 2u] = layerStart[L]; polyInfo[q * 4u + 3u] = layerStart[L + 1u];
  polyInfo[polyValidAt[P.y] * 4u + q] = L; }`,L=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;   // polygons, cell size
@group(0) @binding(1) var<storage, read> polyInfo: array<u32>;
@group(0) @binding(2) var<storage, read> points: array<vec2<i32>>;
@group(0) @binding(3) var<storage, read_write> total: array<atomic<u32>>;
${E}
@compute @workgroup_size(256) fn main(@builtin(global_invocation_id) g: vec3<u32>) {
  let p = tid(g); if (p >= P.x) { return; }
  let first = polyInfo[p * 4u]; let n = polyInfo[p * 4u + 1u]; let c = i32(P.y);
  var a = points[first + n - 1u]; var sum = 0u;
  for (var i = 0u; i < n; i = i + 1u) { let b = points[first + i];
    sum = sum + u32(max(a.x, b.x) / c - min(a.x, b.x) / c + 1) * u32(max(a.y, b.y) / c - min(a.y, b.y) / c + 1); a = b; }
  atomicAdd(&total[0], sum); }`,R=`
@group(0) @binding(0) var<uniform> P: vec4<u32>;   // segments
@group(0) @binding(1) var<storage, read> dead: array<u32>;
@group(0) @binding(2) var<storage, read> reach: array<u32>;          // CYCLES_SHADER's output: NONE off every cycle
@group(0) @binding(3) var<storage, read> segLayer: array<u32>;
@group(0) @binding(4) var<storage, read_write> openLayer: array<u32>;
${E}
@compute @workgroup_size(256) fn main(@builtin(global_invocation_id) g: vec3<u32>) {
  let s = tid(g); if (s >= P.x) { return; }
  if (dead[s] == 0u && reach[s] == ${T}u) { openLayer[segLayer[s]] = 1u; } }`,z=`
@group(0) @binding(0) var<uniform> sp: vec4<u32>;
@group(0) @binding(1) var<storage, read_write> data: array<u32>;
@group(0) @binding(2) var<storage, read_write> sums: array<u32>;
var<workgroup> tmp: array<u32, 256>;
@compute @workgroup_size(256) fn scanBlock(@builtin(global_invocation_id) g_raw: vec3<u32>, @builtin(local_invocation_id) l: vec3<u32>, @builtin(workgroup_id) wg_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u); let wg = vec3<u32>(wg_raw.x + wg_raw.y * 65535u, 0u, 0u);
  if (wg.x * 256u >= sp.x + 256u) { return; }   // a workgroup past the last block (the second dispatch row): nothing to scan, and sums[wg] would be out of range
  let i = g.x; var v = 0u; if (i < sp.x) { v = data[i]; } tmp[l.x] = v; workgroupBarrier();
  for (var off = 1u; off < 256u; off = off * 2u) { var t = 0u; if (l.x >= off) { t = tmp[l.x - off]; } workgroupBarrier(); tmp[l.x] = tmp[l.x] + t; workgroupBarrier(); }
  if (i < sp.x) { data[i] = tmp[l.x] - v; }
  if (l.x == 255u) { sums[wg.x] = tmp[255]; }
}
@compute @workgroup_size(256) fn addOff(@builtin(global_invocation_id) g_raw: vec3<u32>, @builtin(workgroup_id) wg_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u); let wg = vec3<u32>(wg_raw.x + wg_raw.y * 65535u, 0u, 0u); if (g.x < sp.x) { data[g.x] = data[g.x] + sums[wg.x]; } }`,B={MAP_READ:1,COPY_SRC:4,COPY_DST:8,UNIFORM:64,STORAGE:128},V=65535,H=2e6,ee=2147483647,te=-2147483648,U=e=>2**Math.ceil(Math.log2(Math.max(2,e)));async function W(e){let t={u:`uniform`,r:`read-only-storage`,w:`storage`},n=/* @__PURE__ */ new Map,r=/* @__PURE__ */ new Map,i=/* @__PURE__ */ new Map,a=/* @__PURE__ */ new Map,o=null,s=[],c=r=>(n.has(r)||n.set(r,e.createBindGroupLayout({entries:[...r].map((e,n)=>({binding:n,visibility:4,buffer:{type:t[e]}}))})),n.get(r)),l=(t,n,a)=>{let o=`${n}\u0000${a}\u0000${t}`;return i.has(o)||(r.has(t)||r.set(t,e.createShaderModule({code:t})),i.set(o,e.createComputePipeline({layout:e.createPipelineLayout({bindGroupLayouts:[c(a)]}),compute:{module:r.get(t),entryPoint:n}}))),i.get(o)};for(let t of[D,k,A,j,M,N,P,F,I,L,R,z]){let n=e.createShaderModule({code:t});r.set(t,n);let i=(await n.getCompilationInfo()).messages.find(e=>e.type===`error`);if(i)throw Error(`contour front shader: line ${i.lineNum}: ${i.message}`)}let u=(t,n)=>{let r=Math.max(16,Math.ceil(n/16)*16),i=a.get(t);if(i&&i.size>=r)return i;i&&s.push(i);let o=e.createBuffer({size:r,usage:B.STORAGE|B.COPY_SRC|B.COPY_DST});return a.set(t,o),o},d=()=>(o||=e.createCommandEncoder(),o),f=t=>{let n=e.createBuffer({size:Math.max(16,t.length*4),usage:B.UNIFORM|B.COPY_DST});return e.queue.writeBuffer(n,0,new Uint32Array(t)),s.push(n),n},p=e.createBuffer({size:16,usage:B.UNIFORM|B.COPY_DST});e.queue.writeBuffer(p,0,/* @__PURE__ */ new Uint32Array(4));let m=(t,n,r,i,a)=>{if(a<=0)return;let o=Math.ceil(a/256),s=1;o>V&&(s=Math.ceil(o/V),o=V);let u=e.createBindGroup({layout:c(r),entries:i.map((e,t)=>({binding:t,resource:{buffer:e}}))}),f=d().beginComputePass();f.setPipeline(l(t,n,r)),f.setBindGroup(0,u),f.dispatchWorkgroups(o,s),f.end()},h=(e,t)=>d().clearBuffer(e,0,Math.ceil(t/4)*4),g=(e,t,n,r,i)=>d().copyBufferToBuffer(e,t,n,r,i),_=async()=>{o&&=(e.queue.submit([o.finish()]),null),await e.queue.onSubmittedWorkDone();for(let e of s)e.destroy();s=[]},v=async(t,n,r=0,i=Uint32Array)=>{let a=Math.max(4,n*4),o=e.createBuffer({size:Math.ceil(a/16)*16,usage:B.MAP_READ|B.COPY_DST});d().copyBufferToBuffer(t,r*4,o,0,Math.ceil(a/4)*4),await _(),await o.mapAsync(1);let s=new i(o.getMappedRange(0,n*4).slice(0));return o.unmap(),o.destroy(),s},y=(e,t,n=0)=>{let r=Math.ceil(t/256),i=u(`scan.${n}`,(r+1)*4),a=f([t,0,0,0]);m(z,`scanBlock`,`uww`,[a,e,i],t),r!==1&&(y(i,r,n+1),m(z,`addOff`,`uww`,[a,e,i],t))};async function b(t,n){let r=t.length/9,i=n.length,a=new Float32Array(i*2);for(let e=0;e<i;e++){let t=Math.fround(n[e]);a[e*2]=t,a[e*2+1]=Math.fround(n[e]-t)}let o=u(`triangles`,t.byteLength),s=u(`planes`,a.byteLength);e.queue.writeBuffer(o,0,t),e.queue.writeBuffer(s,0,a);let c=u(`counts`,(r+1)*4);h(c,(r+1)*4);let l=[1,2,3].map(e=>u(`unused${e}`,16));m(D,`main`,`urrwwwwu`,[f([r,i,0,0]),o,s,c,...l,p],r),y(c,r+1);let[d]=await v(c,1,r),g=u(`segmentPoints`,d*16),_=u(`segmentKeys`,d*16),b=u(`segmentLayer`,d*4);m(D,`main`,`urrwwwwu`,[f([r,i,1,0]),o,s,c,g,_,b,p],r);let x=U(d*2),S=x-1,C=u(`dead`,d*4),w=u(`owner`,x*4),T=u(`headA`,x*4),E=u(`headB`,x*4),O=u(`nextA`,d*4),j=u(`nextB`,d*4);h(C,d*4),h(w,x*4),h(T,x*4),h(E,x*4);let M=[f([d,S,0,0]),g,b,w,T,E,O,C];m(k,`insert`,`urrwwwww`,M,d),m(k,`pair`,`urrwwwww`,M,x),h(w,x*4),h(T,x*4),h(E,x*4);let N=u(`successor`,(d+2)*4);h(N,(d+2)*4);let P=[f([d,S,0,0]),_,b,C,w,T,E,O,j,N];return m(A,`insertStarts`,`urrrwwwwww`,P,d),m(A,`insertEnds`,`urrrwwwwww`,P,d),m(A,`pairEnds`,`urrrwwwwww`,P,x),{layerCount:i,segmentCount:d,segmentPoints:g,segmentLayer:b,successor:N,dead:C}}async function x(t){let{layerCount:n,segmentCount:r,segmentPoints:i,segmentLayer:a,successor:o,dead:s}=t,c=Math.ceil(Math.log2(Math.max(2,r)))+1,l=u(`valueA`,r*4),d=u(`nextOfA`,r*4),p=u(`valueB`,r*4),_=u(`nextOfB`,r*4),b=u(`label`,r*4),x=u(`rank`,r*4),S=u(`reach`,r*4),C=(e,t,n)=>m(j,`main`,`urrwwwwrr`,[f([r,e,0,0]),o,s,t[0],t[1],n[0],n[1],b,S],r),w=(e,t,n)=>{let i=[l,d],a=[p,_];for(let t=0;t<c;t++)C(e,i,a),[i,a]=[a,i];g(i[0],0,t,0,r*4),n&&g(i[1],0,n,0,r*4)};C(0,[p,_],[l,d]),w(1,b,S);let T=u(`hit`,r*4);h(T,r*4),m(M,`main`,`uww`,[f([r,0,0,0]),S,T],r),m(M,`main`,`uww`,[f([r,1,0,0]),S,T],r);let E=u(`openLayer`,n*4);h(E,n*4),m(R,`main`,`urrrw`,[f([r,0,0,0]),s,S,a,E],r),C(2,[p,_],[l,d]),w(3,x);let D=u(`headFlag`,(r+1)*4);h(D,(r+1)*4);let O=(e,t,n,r,i)=>[e,o,b,x,a,D,t,n,r,i,S],k=[4,5,6,7].map(e=>u(`unused${e}`,16));m(N,`flagHeads`,`urrrrwwwwwr`,O(f([r,0,n,0]),...k),r),y(D,r+1);let[A]=await v(D,1,r),z=U(A),B=u(`heads`,z*8),V=u(`polygonOf`,r*4),W=u(`loopStart`,(A+1)*4),G=u(`order`,(r+A)*4),ne=e=>O(e,B,V,W,G);m(N,`gatherHeads`,`urrrrwwwwwr`,ne(f([r,z,n,0])),r),m(N,`padHeads`,`urrrrwwwwwr`,ne(f([r,z,n,A])),z-A);for(let e=2;e<=z;e*=2)for(let t=e/2;t>=1;t/=2)m(N,`bitonic`,`urrrrwwwwwr`,ne(f([r,z,t,e])),z);h(W,(A+1)*4),m(N,`lengths`,`urrrrwwwwwr`,ne(f([r,z,n,A])),A),y(W,A+1);let[K]=await v(W,1,A);m(N,`place`,`urrrrwwwwwr`,ne(f([r,z,n,A])),r);let re=u(`kept`,(K+1)*4),ie=u(`polygonKept`,(A+1)*4),ae=u(`layerBox`,n*32),oe=u(`slotPolygon`,K*4),se=new Int32Array(n*8);for(let e=0;e<n;e++)se.set([ee,ee,te,te],e*8);e.queue.writeBuffer(ae,0,se),h(re,(K+1)*4);let ce=[f([K,A,n,0]),G,i,a,o,W,re,ie,ae,oe];m(P,`slotPolygons`,`urrrrrwwww`,ce,A),m(P,`keep`,`urrrrrwwww`,ce,K),m(P,`polygonCounts`,`urrrrrwwww`,ce,A),m(P,`keepValid`,`urrrrrwwww`,ce,K);let le=u(`polygonValidAt`,(A+1)*4);h(le,(A+1)*4),g(ie,0,le,0,A*4),y(le,A+1);let q=u(`keptAt`,(K+1)*4);h(q,(K+1)*4),g(re,0,q,0,K*4),y(q,K+1);let[ue]=await v(q,1,K),[J]=await v(le,1,A),de=u(`points`,ue*8),Y=u(`layerStart`,(n+1)*4);h(Y,(n+1)*4),m(F,`main`,`urrrrrrww`,[f([K,A,n,0]),G,i,a,re,q,ae,de,Y],K),y(Y,n+1);let X=u(`layerInfo`,(n+1)*16),fe=u(`polygonInfo`,J*20+16),pe=[f([K,A,n,H]),ae,Y,X,le,W,q,G,a,fe];m(I,`cells`,`urwwrrrrrw`,pe,1),m(I,`polygons`,`urwwrrrrrw`,pe,A);let me=u(`entries`,16);h(me,16),m(L,`main`,`urrw`,[f([J,H,0,0]),fe,de,me],J);let[he]=await v(X,1,n*4),[ge]=await v(me,1),_e=await v(ae,n*8,0,Int32Array),ve=await v(E,n),ye=new Int32Array(n*2);for(let e=0;e<n;e++)_e[e*8+2]<_e[e*8]||(ye[e*2]=_e[e*8],ye[e*2+1]=_e[e*8+1]);return{layerCount:n,segmentCount:ue,polygonCount:J,cellCount:he,cellEntryCount:ge,headCount:A,slotCount:K,origins:ye,openLayers:ve,points:de,layerInfo:X,polygonInfo:fe}}return{cut:async(e,t)=>{let n=performance.now(),r=await b(e,t),[i]=await v(r.successor,1,r.segmentCount),a=await v(r.dead,r.segmentCount),o=0;for(let e of a)o+=e;let s=await x(r),c=s.slotCount-s.headCount;return{ms:performance.now()-n,triangleCount:e.length/9,rawSegments:r.segmentCount,cancelled:o,openSegments:r.segmentCount-o-c,matcherOverflow:i,origins:s.origins,openLayers:s.openLayers,input:{layerCount:s.layerCount,segmentCount:s.segmentCount,polygonCount:s.polygonCount,cellCount:s.cellCount,cellEntryCount:s.cellEntryCount,points:{gpuBuffer:s.points},layerInfo:{gpuBuffer:s.layerInfo},polyInfo:{gpuBuffer:s.polygonInfo},polyLayer:{gpuBuffer:s.polygonInfo,offset:s.polygonCount*16}}}},dispose:()=>{for(let e of a.values())e.destroy();a.clear();for(let e of s)e.destroy();s=[],p.destroy()}}}const G={MAP_READ:1,COPY_SRC:4,COPY_DST:8,UNIFORM:64,STORAGE:128,INDIRECT:256},ne=2e6,K=65535,re=4096,ie=[1,3],ae=1<<30,oe={noApi:`no WebGPU: navigator.gpu is missing`,noAdapter:`no WebGPU adapter: the browser offers none (Chrome on Linux: chrome://flags/#enable-unsafe-webgpu and #enable-vulkan)`,fallback:`the WebGPU adapter is a software renderer (Chrome on Linux: chrome://flags/#enable-vulkan)`};async function se(e){if(!e)return{device:null,reason:oe.noApi};let t=await e.requestAdapter({powerPreference:`high-performance`});if(!t)return{device:null,reason:oe.noAdapter};if(t.info?.isFallbackAdapter)return{device:null,reason:oe.fallback};let n=t.limits.maxStorageBuffersPerShaderStage;return n<10?{device:null,reason:`the WebGPU adapter allows ${n} storage buffers per stage, the union needs 10`}:{device:await t.requestDevice({requiredLimits:{maxStorageBufferBindingSize:Math.min(t.limits.maxStorageBufferBindingSize,ae),maxBufferSize:Math.min(t.limits.maxBufferSize,ae),maxStorageBuffersPerShaderStage:10}}),reason:null}}async function ce(e){let t=async(t,n)=>{let r=e.createShaderModule({code:t}),i=(await r.getCompilationInfo()).messages.find(e=>e.type===`error`);if(i)throw Error(`contour GPU shader ${n}: line ${i.lineNum}: ${i.message}`);return r},n={u:`uniform`,r:`read-only-storage`,w:`storage`},r=t=>e.createBindGroupLayout({entries:[...t].map((e,t)=>({binding:t,visibility:4,buffer:{type:n[e]}}))}),i=(t,n,r)=>e.createComputePipeline({layout:e.createPipelineLayout({bindGroupLayouts:[n]}),compute:{module:t,entryPoint:r}}),a={expand:r(`urrrwww`),bin:r(`urrrwrw`),intersect:r(`urrrrrwwrww`),sort:r(`urrrrwr`),link:r(`urrwrwwww`),scan:r(`uww`),check:r(`urw`),glue:r(`urrrurrrww`),pieces:r(`urrrurrrrwww`),ties:r(`urrw`),zip:r(`urrw`),directions:r(`urw`),compact:r(`urrrw`),gate:r(`urrw`),args:r(`urw`),polygonWinding:r(`urrw`)},o={expand:await t(`
@group(0) @binding(0) var<uniform> ep: vec4<u32>;   // segments, polygons
@group(0) @binding(1) var<storage, read> pts: array<vec2<i32>>;
@group(0) @binding(2) var<storage, read> polyIn: array<vec4<u32>>;   // first, count, layer start, layer end
@group(0) @binding(3) var<storage, read> polyLayerIn: array<u32>;
@group(0) @binding(4) var<storage, read_write> segOut: array<vec4<i32>>;
@group(0) @binding(5) var<storage, read_write> infoOut: array<vec4<u32>>;
@group(0) @binding(6) var<storage, read_write> segPolyOut: array<u32>;
@compute @workgroup_size(256) fn expand(@builtin(global_invocation_id) g_raw: vec3<u32>) { let i = g_raw.x + g_raw.y * 16776960u; if (i >= ep.x || ep.y == 0u) { return; }
  var lo = 0u; var hi = ep.y;
  for (var step = 0u; step < 32u; step++) { if (hi - lo <= 1u) { break; } let mid = (lo + hi) / 2u; if (polyIn[mid].x <= i) { lo = mid; } else { hi = mid; } }
  let first = polyIn[lo].x; let count = polyIn[lo].y; let next = first + (i - first + 1u) % count; let prev = first + (i - first + count - 1u) % count;
  let a = pts[i]; let b = pts[next];
  segOut[i] = vec4<i32>(a.x, a.y, b.x, b.y);
  var flag = 0u; if (i == first) { flag = 1u; }
  infoOut[i] = vec4<u32>(polyLayerIn[lo], prev, next, flag);
  segPolyOut[i] = lo; }`,`expand`),bin:await t(`// a range from a corrupt scan must not spin the GPU: a dispatch keeps running after its process is killed (measured). Observed max 107 per cell, 13 per segment.
const RANGE_CAP = 4096u;
fn badRange(lo: u32, hi: u32) -> bool { return hi < lo || hi - lo > RANGE_CAP; }

fn mulu(a: u32, b: u32) -> vec2<u32> {   // unsigned 32x32 -> 64 (lo, hi)
  let al = a & 0xffffu; let ah = a >> 16u; let bl = b & 0xffffu; let bh = b >> 16u;
  let ll = al * bl; let lh = al * bh; let hl = ah * bl; let hh = ah * bh;
  var lo = ll; var hi = hh + (lh >> 16u) + (hl >> 16u);
  let t1 = lh << 16u; lo = lo + t1; if (lo < t1) { hi = hi + 1u; }
  let t2 = hl << 16u; lo = lo + t2; if (lo < t2) { hi = hi + 1u; }
  return vec2<u32>(lo, hi);
}
fn muls(a: i32, b: i32) -> vec2<u32> {   // signed 32x32 -> 64, two's complement
  let neg = (a < 0) != (b < 0);
  var r = mulu(u32(abs(a)), u32(abs(b)));
  if (neg) { r = neg64(r); }
  return r;
}
fn neg64(a: vec2<u32>) -> vec2<u32> { var lo = ~a.x; var hi = ~a.y; lo = lo + 1u; if (lo == 0u) { hi = hi + 1u; } return vec2<u32>(lo, hi); }
fn sub64(a: vec2<u32>, b: vec2<u32>) -> vec2<u32> { var hi = a.y - b.y; if (a.x < b.x) { hi = hi - 1u; } return vec2<u32>(a.x - b.x, hi); }
fn sign64(a: vec2<u32>) -> i32 { if ((a.y & 0x80000000u) != 0u) { return -1; } if (a.x == 0u && a.y == 0u) { return 0; } return 1; }
fn cross(ux: i32, uy: i32, vx: i32, vy: i32) -> vec2<u32> { return sub64(muls(ux, vy), muls(uy, vx)); }
fn orient(ax: i32, ay: i32, bx: i32, by: i32, cx: i32, cy: i32) -> i32 { return sign64(cross(bx - ax, by - ay, cx - ax, cy - ay)); }
fn u64f(a: vec2<u32>) -> f32 { return f32(a.y) * 4294967296.0 + f32(a.x); }   // non-negative values only
// exact rounded quotient round(num * |d| / den) for 0 <= num < den (u64), |d| < 2^31: restoring division in 128-bit arithmetic
fn add128u(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { var r: vec4<u32>; r.x = a.x + b.x; var c = select(0u, 1u, r.x < a.x);
  let y = a.y + b.y; var c1 = select(0u, 1u, y < a.y); r.y = y + c; if (r.y < y) { c1 = 1u; } c = c1;
  let z = a.z + b.z; var c2 = select(0u, 1u, z < a.z); r.z = z + c; if (r.z < z) { c2 = 1u; } c = c2; r.w = a.w + b.w + c; return r; }
fn sub128u(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { return add128u(a, add128u(vec4<u32>(~b.x, ~b.y, ~b.z, ~b.w), vec4<u32>(1u, 0u, 0u, 0u))); }
fn ge128(a: vec4<u32>, b: vec4<u32>) -> bool { if (a.w != b.w) { return a.w > b.w; } if (a.z != b.z) { return a.z > b.z; } if (a.y != b.y) { return a.y > b.y; } return a.x >= b.x; }
fn shl128(a: vec4<u32>, s: u32) -> vec4<u32> { if (s == 0u) { return a; } let t = 32u - s; return vec4<u32>(a.x << s, (a.y << s) | (a.x >> t), (a.z << s) | (a.y >> t), (a.w << s) | (a.z >> t)); }
fn roundedShift(num: vec2<u32>, den: vec2<u32>, d: i32) -> i32 {
  if (d == 0) { return 0; }
  let ad = u32(abs(d)); let lo = mulu(num.x, ad); let hi = mulu(num.y, ad);
  var n = vec4<u32>(lo.x, lo.y, 0u, 0u); n = add128u(n, vec4<u32>(0u, hi.x, hi.y, 0u));
  n = shl128(n, 1u); n = add128u(n, vec4<u32>(den.x, den.y, 0u, 0u));
  let dd = shl128(vec4<u32>(den.x, den.y, 0u, 0u), 1u);
  var q = 0u; var sh = shl128(dd, 31u);
  for (var b = 31; b >= 0; b--) { if (ge128(n, sh)) { n = sub128u(n, sh); q = q | (1u << u32(b)); }
    sh = vec4<u32>((sh.x >> 1u) | (sh.y << 31u), (sh.y >> 1u) | (sh.z << 31u), (sh.z >> 1u) | (sh.w << 31u), sh.w >> 1u); }
  if (d < 0) { return -i32(q); } return i32(q);
}
struct Params { n: u32, cells: u32, cs: i32, mode: u32 }
@group(0) @binding(0) var<uniform> params: Params;
@group(0) @binding(1) var<storage, read> segs: array<vec4<i32>>;
@group(0) @binding(2) var<storage, read> segInfo: array<vec4<u32>>;
@group(0) @binding(3) var<storage, read> layerInfo: array<vec4<i32>>;   // gw, gh, cellBase, 0
fn vtx(v: u32) -> vec2<i32> { return segs[v].xy; }
fn orientSoS(p: u32, q: u32, r: u32) -> i32 {   // Simulation of Simplicity: higher id dominates, x displacement before y
  let P = vtx(p); let Q = vtx(q); let R = vtx(r);
  let d = orient(P.x, P.y, Q.x, Q.y, R.x, R.y); if (d != 0) { return d; }
  var ids = array<u32, 3>(p, q, r);
  var cv = array<vec2<i32>, 3>(R - Q, P - R, Q - P);
  for (var round = 0; round < 3; round++) {
    var top = 0u; var found = false;
    for (var k = 0; k < 3; k++) { if (ids[k] != 0xffffffffu && (!found || ids[k] > top)) { top = ids[k]; found = true; } }
    if (!found) { break; }
    var c = vec2<i32>(0, 0);
    for (var k = 0; k < 3; k++) { if (ids[k] == top) { c = c + cv[k]; ids[k] = 0xffffffffu; } }
    if (c.y != 0) { return -sign(c.y); }
    if (c.x != 0) { return sign(c.x); }
  }
  return 0;
}
fn cellRange(i: u32) -> vec4<i32> { let s = segs[i]; return vec4<i32>(min(s.x, s.z) / params.cs, min(s.y, s.w) / params.cs, max(s.x, s.z) / params.cs, max(s.y, s.w) / params.cs); }

@group(0) @binding(4) var<storage, read_write> cellCount: array<atomic<u32>>;
@group(0) @binding(5) var<storage, read> cellStart: array<u32>;
@group(0) @binding(6) var<storage, read_write> cellList: array<vec2<u32>>;
@compute @workgroup_size(256) fn count(@builtin(global_invocation_id) gid_raw: vec3<u32>) { let gid = vec3<u32>(gid_raw.x + gid_raw.y * 16776960u, 0u, 0u);
  let i = gid.x; if (i >= params.n) { return; }
  let r = cellRange(i); let L = layerInfo[segInfo[i].x];
  for (var cy = r.y; cy <= r.w; cy++) { for (var cx = r.x; cx <= r.z; cx++) { atomicAdd(&cellCount[u32(L.z + cy * L.x + cx)], 1u); } }
}
@compute @workgroup_size(256) fn scatter(@builtin(global_invocation_id) gid_raw: vec3<u32>) { let gid = vec3<u32>(gid_raw.x + gid_raw.y * 16776960u, 0u, 0u);
  let i = gid.x; if (i >= params.n) { return; }
  let r = cellRange(i); let L = layerInfo[segInfo[i].x];
  for (var cy = r.y; cy <= r.w; cy++) { for (var cx = r.x; cx <= r.z; cx++) { let c = u32(L.z + cy * L.x + cx); let k = atomicAdd(&cellCount[c], 1u); if (cellStart[c] + k < arrayLength(&cellList)) { cellList[cellStart[c] + k] = vec2<u32>(i, c); } } }
}`,`bin`),intersect:await t(`// a range from a corrupt scan must not spin the GPU: a dispatch keeps running after its process is killed (measured). Observed max 107 per cell, 13 per segment.
const RANGE_CAP = 4096u;
fn badRange(lo: u32, hi: u32) -> bool { return hi < lo || hi - lo > RANGE_CAP; }

fn mulu(a: u32, b: u32) -> vec2<u32> {   // unsigned 32x32 -> 64 (lo, hi)
  let al = a & 0xffffu; let ah = a >> 16u; let bl = b & 0xffffu; let bh = b >> 16u;
  let ll = al * bl; let lh = al * bh; let hl = ah * bl; let hh = ah * bh;
  var lo = ll; var hi = hh + (lh >> 16u) + (hl >> 16u);
  let t1 = lh << 16u; lo = lo + t1; if (lo < t1) { hi = hi + 1u; }
  let t2 = hl << 16u; lo = lo + t2; if (lo < t2) { hi = hi + 1u; }
  return vec2<u32>(lo, hi);
}
fn muls(a: i32, b: i32) -> vec2<u32> {   // signed 32x32 -> 64, two's complement
  let neg = (a < 0) != (b < 0);
  var r = mulu(u32(abs(a)), u32(abs(b)));
  if (neg) { r = neg64(r); }
  return r;
}
fn neg64(a: vec2<u32>) -> vec2<u32> { var lo = ~a.x; var hi = ~a.y; lo = lo + 1u; if (lo == 0u) { hi = hi + 1u; } return vec2<u32>(lo, hi); }
fn sub64(a: vec2<u32>, b: vec2<u32>) -> vec2<u32> { var hi = a.y - b.y; if (a.x < b.x) { hi = hi - 1u; } return vec2<u32>(a.x - b.x, hi); }
fn sign64(a: vec2<u32>) -> i32 { if ((a.y & 0x80000000u) != 0u) { return -1; } if (a.x == 0u && a.y == 0u) { return 0; } return 1; }
fn cross(ux: i32, uy: i32, vx: i32, vy: i32) -> vec2<u32> { return sub64(muls(ux, vy), muls(uy, vx)); }
fn orient(ax: i32, ay: i32, bx: i32, by: i32, cx: i32, cy: i32) -> i32 { return sign64(cross(bx - ax, by - ay, cx - ax, cy - ay)); }
fn u64f(a: vec2<u32>) -> f32 { return f32(a.y) * 4294967296.0 + f32(a.x); }   // non-negative values only
// exact rounded quotient round(num * |d| / den) for 0 <= num < den (u64), |d| < 2^31: restoring division in 128-bit arithmetic
fn add128u(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { var r: vec4<u32>; r.x = a.x + b.x; var c = select(0u, 1u, r.x < a.x);
  let y = a.y + b.y; var c1 = select(0u, 1u, y < a.y); r.y = y + c; if (r.y < y) { c1 = 1u; } c = c1;
  let z = a.z + b.z; var c2 = select(0u, 1u, z < a.z); r.z = z + c; if (r.z < z) { c2 = 1u; } c = c2; r.w = a.w + b.w + c; return r; }
fn sub128u(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { return add128u(a, add128u(vec4<u32>(~b.x, ~b.y, ~b.z, ~b.w), vec4<u32>(1u, 0u, 0u, 0u))); }
fn ge128(a: vec4<u32>, b: vec4<u32>) -> bool { if (a.w != b.w) { return a.w > b.w; } if (a.z != b.z) { return a.z > b.z; } if (a.y != b.y) { return a.y > b.y; } return a.x >= b.x; }
fn shl128(a: vec4<u32>, s: u32) -> vec4<u32> { if (s == 0u) { return a; } let t = 32u - s; return vec4<u32>(a.x << s, (a.y << s) | (a.x >> t), (a.z << s) | (a.y >> t), (a.w << s) | (a.z >> t)); }
fn roundedShift(num: vec2<u32>, den: vec2<u32>, d: i32) -> i32 {
  if (d == 0) { return 0; }
  let ad = u32(abs(d)); let lo = mulu(num.x, ad); let hi = mulu(num.y, ad);
  var n = vec4<u32>(lo.x, lo.y, 0u, 0u); n = add128u(n, vec4<u32>(0u, hi.x, hi.y, 0u));
  n = shl128(n, 1u); n = add128u(n, vec4<u32>(den.x, den.y, 0u, 0u));
  let dd = shl128(vec4<u32>(den.x, den.y, 0u, 0u), 1u);
  var q = 0u; var sh = shl128(dd, 31u);
  for (var b = 31; b >= 0; b--) { if (ge128(n, sh)) { n = sub128u(n, sh); q = q | (1u << u32(b)); }
    sh = vec4<u32>((sh.x >> 1u) | (sh.y << 31u), (sh.y >> 1u) | (sh.z << 31u), (sh.z >> 1u) | (sh.w << 31u), sh.w >> 1u); }
  if (d < 0) { return -i32(q); } return i32(q);
}
struct Params { n: u32, cells: u32, cs: i32, mode: u32 }
@group(0) @binding(0) var<uniform> params: Params;
@group(0) @binding(1) var<storage, read> segs: array<vec4<i32>>;
@group(0) @binding(2) var<storage, read> segInfo: array<vec4<u32>>;
@group(0) @binding(3) var<storage, read> layerInfo: array<vec4<i32>>;   // gw, gh, cellBase, 0
fn vtx(v: u32) -> vec2<i32> { return segs[v].xy; }
fn orientSoS(p: u32, q: u32, r: u32) -> i32 {   // Simulation of Simplicity: higher id dominates, x displacement before y
  let P = vtx(p); let Q = vtx(q); let R = vtx(r);
  let d = orient(P.x, P.y, Q.x, Q.y, R.x, R.y); if (d != 0) { return d; }
  var ids = array<u32, 3>(p, q, r);
  var cv = array<vec2<i32>, 3>(R - Q, P - R, Q - P);
  for (var round = 0; round < 3; round++) {
    var top = 0u; var found = false;
    for (var k = 0; k < 3; k++) { if (ids[k] != 0xffffffffu && (!found || ids[k] > top)) { top = ids[k]; found = true; } }
    if (!found) { break; }
    var c = vec2<i32>(0, 0);
    for (var k = 0; k < 3; k++) { if (ids[k] == top) { c = c + cv[k]; ids[k] = 0xffffffffu; } }
    if (c.y != 0) { return -sign(c.y); }
    if (c.x != 0) { return sign(c.x); }
  }
  return 0;
}
fn cellRange(i: u32) -> vec4<i32> { let s = segs[i]; return vec4<i32>(min(s.x, s.z) / params.cs, min(s.y, s.w) / params.cs, max(s.x, s.z) / params.cs, max(s.y, s.w) / params.cs); }

@group(0) @binding(4) var<storage, read> cellStart: array<u32>;
@group(0) @binding(5) var<storage, read> cellList: array<vec2<u32>>;
@group(0) @binding(6) var<storage, read_write> evCount: array<atomic<u32>>;
@group(0) @binding(7) var<storage, read_write> events: array<vec4<u32>>;
@group(0) @binding(8) var<storage, read> evStart: array<u32>;
@group(0) @binding(9) var<storage, read_write> flags: array<atomic<u32>>;   // [0]: pair counter, [1]: collinear pivots
@group(0) @binding(10) var<storage, read_write> pairEdges: array<vec2<u32>>;
fn emit(seg: u32, num: vec2<u32>, den: vec2<u32>, delta: i32, px: i32, py: i32, vid: u32) {
  if (params.mode == 0u) { atomicAdd(&evCount[seg], 1u); return; }
  let k = atomicAdd(&evCount[seg], 1u); let at = (evStart[seg] + k) * 2u; if (at + 1u >= arrayLength(&events)) { return; }
  events[at] = vec4<u32>(num.x, num.y, den.x, den.y); events[at + 1u] = vec4<u32>(bitcast<u32>(delta), bitcast<u32>(px), bitcast<u32>(py), vid);
}
fn dotw(ux: i32, uy: i32, vx: i32, vy: i32) -> vec2<u32> { let a = muls(ux, vx); let b = muls(uy, vy); var lo = a.x + b.x; var hi = a.y + b.y; if (lo < a.x) { hi = hi + 1u; } return vec2<u32>(lo, hi); }
@compute @workgroup_size(256) fn intersect(@builtin(global_invocation_id) gid_raw: vec3<u32>) { let gid = vec3<u32>(gid_raw.x + gid_raw.y * 16776960u, 0u, 0u);
  let a0 = gid.x; if (a0 >= arrayLength(&cellList) || params.cells == 0u) { return; }
  let c = cellList[a0].y; if (c >= params.cells) { return; }
  let s0 = cellStart[c]; let s1 = cellStart[c + 1u]; if (a0 < s0 || a0 >= s1 || badRange(s0, s1)) { return; }
  let L = layerInfo[segInfo[cellList[s0].x].x];
  let cl = i32(c) - L.z; let cellX = cl % L.x; let cellY = cl / L.x;
  for (var a = a0; a < a0 + 1u; a++) {
    let i = cellList[a].x; let A = segs[i]; let a1 = segInfo[i].z;
    for (var b = a + 1u; b < s1; b++) {
      let j = cellList[b].x; let Bs = segs[j]; let b1 = segInfo[j].z;
      let lox = max(min(A.x, A.z), min(Bs.x, Bs.z)); let hix = min(max(A.x, A.z), max(Bs.x, Bs.z));
      let loy = max(min(A.y, A.w), min(Bs.y, Bs.w)); let hiy = min(max(A.y, A.w), max(Bs.y, Bs.w));
      if (lox > hix || loy > hiy) { continue; }
      if (lox / params.cs != cellX || loy / params.cs != cellY) { continue; }
      if (i == j || i == b1 || a1 == j || a1 == b1) { continue; }   // adjacent edges meet only at their shared vertex
      let o1 = orientSoS(i, a1, j); let o2 = orientSoS(i, a1, b1); let o3 = orientSoS(j, b1, i); let o4 = orientSoS(j, b1, a1);
      if (!(o1 * o2 < 0 && o3 * o4 < 0)) { continue; }
      var den = cross(A.z - A.x, A.w - A.y, Bs.z - Bs.x, Bs.w - Bs.y);
      var numI = vec2<u32>(0u, 0u); var denI = vec2<u32>(1u, 0u); var numJ = vec2<u32>(0u, 0u); var denJ = vec2<u32>(1u, 0u);
      var px = 0; var py = 0;
      if (sign64(den) != 0) {
        numI = cross(Bs.x - A.x, Bs.y - A.y, Bs.z - Bs.x, Bs.w - Bs.y); denI = den;
        if (sign64(denI) < 0) { numI = neg64(numI); denI = neg64(denI); }
        numJ = cross(A.x - Bs.x, A.y - Bs.y, A.z - A.x, A.w - A.y); denJ = neg64(den);
        if (sign64(denJ) < 0) { numJ = neg64(numJ); denJ = neg64(denJ); }
        // the point is computed along the lower-index segment: which of the two a cell lists first depends on atomic order, and the
        //  two parametrisations round differently in f32 (measured: 1-unit differences between identical runs)
        // exact integer rounding (f32 rounded 0.84 % of points differently on SwiftShader than on Metal), along the lower-index segment
        if (params.mode == 0u) { }
        else if (i < j) { px = A.x + roundedShift(numI, denI, A.z - A.x); py = A.y + roundedShift(numI, denI, A.w - A.y); }
        else { px = Bs.x + roundedShift(numJ, denJ, Bs.z - Bs.x); py = Bs.y + roundedShift(numJ, denJ, Bs.w - Bs.y); }
      } else {   // collinear pair made to cross by SoS: next to the pivot endpoint
        if (params.mode == 1u) { atomicAdd(&flags[1], 1u); }
        let top = max(max(i, a1), max(j, b1)); var pv = a1;
        if (top == b1) { pv = j; } else if (top == j) { pv = b1; } else if (top == a1) { pv = i; }
        let Pv = vtx(pv); px = Pv.x; py = Pv.y;
        if (pv == i) { numI = vec2<u32>(0u, 0u); } else if (pv == a1) { numI = vec2<u32>(1u, 0u); } else { numI = dotw(px - A.x, py - A.y, A.z - A.x, A.w - A.y); denI = dotw(A.z - A.x, A.w - A.y, A.z - A.x, A.w - A.y); }
        if (pv == j) { numJ = vec2<u32>(0u, 0u); } else if (pv == b1) { numJ = vec2<u32>(1u, 0u); } else { numJ = dotw(px - Bs.x, py - Bs.y, Bs.z - Bs.x, Bs.w - Bs.y); denJ = dotw(Bs.z - Bs.x, Bs.w - Bs.y, Bs.z - Bs.x, Bs.w - Bs.y); }
      }
      var vid = 0u;
      if (params.mode == 1u) { let pid = atomicAdd(&flags[0], 1u); vid = params.n + pid; if (pid < arrayLength(&pairEdges)) { pairEdges[pid] = vec2<u32>(i, j); } }
      var dI = -1; if (o3 < 0) { dI = 1; }
      var dJ = -1; if (o1 < 0) { dJ = 1; }
      emit(i, numI, denI, dI, px, py, vid);
      emit(j, numJ, denJ, dJ, px, py, vid);
    }
  }
}`,`intersect`),sort:await t(`// a range from a corrupt scan must not spin the GPU: a dispatch keeps running after its process is killed (measured). Observed max 107 per cell, 13 per segment.
const RANGE_CAP = 4096u;
fn badRange(lo: u32, hi: u32) -> bool { return hi < lo || hi - lo > RANGE_CAP; }

fn mulu(a: u32, b: u32) -> vec2<u32> {   // unsigned 32x32 -> 64 (lo, hi)
  let al = a & 0xffffu; let ah = a >> 16u; let bl = b & 0xffffu; let bh = b >> 16u;
  let ll = al * bl; let lh = al * bh; let hl = ah * bl; let hh = ah * bh;
  var lo = ll; var hi = hh + (lh >> 16u) + (hl >> 16u);
  let t1 = lh << 16u; lo = lo + t1; if (lo < t1) { hi = hi + 1u; }
  let t2 = hl << 16u; lo = lo + t2; if (lo < t2) { hi = hi + 1u; }
  return vec2<u32>(lo, hi);
}
fn muls(a: i32, b: i32) -> vec2<u32> {   // signed 32x32 -> 64, two's complement
  let neg = (a < 0) != (b < 0);
  var r = mulu(u32(abs(a)), u32(abs(b)));
  if (neg) { r = neg64(r); }
  return r;
}
fn neg64(a: vec2<u32>) -> vec2<u32> { var lo = ~a.x; var hi = ~a.y; lo = lo + 1u; if (lo == 0u) { hi = hi + 1u; } return vec2<u32>(lo, hi); }
fn sub64(a: vec2<u32>, b: vec2<u32>) -> vec2<u32> { var hi = a.y - b.y; if (a.x < b.x) { hi = hi - 1u; } return vec2<u32>(a.x - b.x, hi); }
fn sign64(a: vec2<u32>) -> i32 { if ((a.y & 0x80000000u) != 0u) { return -1; } if (a.x == 0u && a.y == 0u) { return 0; } return 1; }
fn cross(ux: i32, uy: i32, vx: i32, vy: i32) -> vec2<u32> { return sub64(muls(ux, vy), muls(uy, vx)); }
fn orient(ax: i32, ay: i32, bx: i32, by: i32, cx: i32, cy: i32) -> i32 { return sign64(cross(bx - ax, by - ay, cx - ax, cy - ay)); }
fn u64f(a: vec2<u32>) -> f32 { return f32(a.y) * 4294967296.0 + f32(a.x); }   // non-negative values only
// exact rounded quotient round(num * |d| / den) for 0 <= num < den (u64), |d| < 2^31: restoring division in 128-bit arithmetic
fn add128u(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { var r: vec4<u32>; r.x = a.x + b.x; var c = select(0u, 1u, r.x < a.x);
  let y = a.y + b.y; var c1 = select(0u, 1u, y < a.y); r.y = y + c; if (r.y < y) { c1 = 1u; } c = c1;
  let z = a.z + b.z; var c2 = select(0u, 1u, z < a.z); r.z = z + c; if (r.z < z) { c2 = 1u; } c = c2; r.w = a.w + b.w + c; return r; }
fn sub128u(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { return add128u(a, add128u(vec4<u32>(~b.x, ~b.y, ~b.z, ~b.w), vec4<u32>(1u, 0u, 0u, 0u))); }
fn ge128(a: vec4<u32>, b: vec4<u32>) -> bool { if (a.w != b.w) { return a.w > b.w; } if (a.z != b.z) { return a.z > b.z; } if (a.y != b.y) { return a.y > b.y; } return a.x >= b.x; }
fn shl128(a: vec4<u32>, s: u32) -> vec4<u32> { if (s == 0u) { return a; } let t = 32u - s; return vec4<u32>(a.x << s, (a.y << s) | (a.x >> t), (a.z << s) | (a.y >> t), (a.w << s) | (a.z >> t)); }
fn roundedShift(num: vec2<u32>, den: vec2<u32>, d: i32) -> i32 {
  if (d == 0) { return 0; }
  let ad = u32(abs(d)); let lo = mulu(num.x, ad); let hi = mulu(num.y, ad);
  var n = vec4<u32>(lo.x, lo.y, 0u, 0u); n = add128u(n, vec4<u32>(0u, hi.x, hi.y, 0u));
  n = shl128(n, 1u); n = add128u(n, vec4<u32>(den.x, den.y, 0u, 0u));
  let dd = shl128(vec4<u32>(den.x, den.y, 0u, 0u), 1u);
  var q = 0u; var sh = shl128(dd, 31u);
  for (var b = 31; b >= 0; b--) { if (ge128(n, sh)) { n = sub128u(n, sh); q = q | (1u << u32(b)); }
    sh = vec4<u32>((sh.x >> 1u) | (sh.y << 31u), (sh.y >> 1u) | (sh.z << 31u), (sh.z >> 1u) | (sh.w << 31u), sh.w >> 1u); }
  if (d < 0) { return -i32(q); } return i32(q);
}
struct Params { n: u32, cells: u32, cs: i32, mode: u32 }
@group(0) @binding(0) var<uniform> params: Params;
@group(0) @binding(1) var<storage, read> segs: array<vec4<i32>>;
@group(0) @binding(2) var<storage, read> segInfo: array<vec4<u32>>;
@group(0) @binding(3) var<storage, read> layerInfo: array<vec4<i32>>;   // gw, gh, cellBase, 0
fn vtx(v: u32) -> vec2<i32> { return segs[v].xy; }
fn orientSoS(p: u32, q: u32, r: u32) -> i32 {   // Simulation of Simplicity: higher id dominates, x displacement before y
  let P = vtx(p); let Q = vtx(q); let R = vtx(r);
  let d = orient(P.x, P.y, Q.x, Q.y, R.x, R.y); if (d != 0) { return d; }
  var ids = array<u32, 3>(p, q, r);
  var cv = array<vec2<i32>, 3>(R - Q, P - R, Q - P);
  for (var round = 0; round < 3; round++) {
    var top = 0u; var found = false;
    for (var k = 0; k < 3; k++) { if (ids[k] != 0xffffffffu && (!found || ids[k] > top)) { top = ids[k]; found = true; } }
    if (!found) { break; }
    var c = vec2<i32>(0, 0);
    for (var k = 0; k < 3; k++) { if (ids[k] == top) { c = c + cv[k]; ids[k] = 0xffffffffu; } }
    if (c.y != 0) { return -sign(c.y); }
    if (c.x != 0) { return sign(c.x); }
  }
  return 0;
}
fn cellRange(i: u32) -> vec4<i32> { let s = segs[i]; return vec4<i32>(min(s.x, s.z) / params.cs, min(s.y, s.w) / params.cs, max(s.x, s.z) / params.cs, max(s.y, s.w) / params.cs); }

@group(0) @binding(4) var<storage, read> evStart: array<u32>;
@group(0) @binding(5) var<storage, read_write> events: array<vec4<u32>>;
@group(0) @binding(6) var<storage, read> pairEdges: array<vec2<u32>>;
fn add64(a: vec2<u32>, b: vec2<u32>) -> vec3<u32> { var lo = a.x + b.x; var c = 0u; if (lo < a.x) { c = 1u; } var hi = a.y + b.y + c; var c2 = 0u; if (hi < a.y || (c == 1u && hi == a.y)) { c2 = 1u; } return vec3<u32>(lo, hi, c2); }
fn mul128(a: vec2<u32>, b: vec2<u32>) -> vec4<u32> {
  let p00 = mulu(a.x, b.x); let p01 = mulu(a.x, b.y); let p10 = mulu(a.y, b.x); let p11 = mulu(a.y, b.y);
  var r0 = p00.x;
  let s1 = add64(vec2<u32>(p00.y, 0u), vec2<u32>(p01.x, p01.y));   // limbs 1,2 (+carry into 3)
  let s2 = add64(vec2<u32>(s1.x, s1.y), vec2<u32>(p10.x, p10.y));
  let s3 = add64(vec2<u32>(s2.y, s1.z + s2.z), vec2<u32>(p11.x, p11.y));
  return vec4<u32>(r0, s2.x, s3.x, s3.y);
}
fn lt128(x: vec4<u32>, y: vec4<u32>) -> bool {
  if (x.w != y.w) { return x.w < y.w; } if (x.z != y.z) { return x.z < y.z; } if (x.y != y.y) { return x.y < y.y; } return x.x < y.x;
}
fn before(p: vec4<u32>, q: vec4<u32>) -> bool { return lt128(mul128(p.xy, q.zw), mul128(q.xy, p.zw)); }
// ---- two events at the same place on a segment: ordered as if every vertex were moved by an infinitesimal amount,
//  higher vertex ids first, x before y (the same perturbation the crossing test uses). The order is the sign of the
//  difference of the two events' parameters' derivatives, each a fraction of signed integers up to 128 bits.
struct SM { m: vec4<u32>, neg: bool }
fn isZero128(a: vec4<u32>) -> bool { return a.x == 0u && a.y == 0u && a.z == 0u && a.w == 0u; }
fn add128(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> {
  var r = vec4<u32>(0u); var carry = 0u;
  for (var k = 0; k < 4; k++) { let s1 = a[k] + b[k]; var c = 0u; if (s1 < a[k]) { c = 1u; } let s2 = s1 + carry; if (s2 < s1) { c = 1u; } r[k] = s2; carry = c; }
  return r; }
fn sub128(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> {   // a >= b
  var r = vec4<u32>(0u); var borrow = 0u;
  for (var k = 0; k < 4; k++) { let d1 = a[k] - b[k]; var c = 0u; if (a[k] < b[k]) { c = 1u; } let d2 = d1 - borrow; if (d1 < borrow) { c = 1u; } r[k] = d2; borrow = c; }
  return r; }
fn smAdd(a: SM, b: SM) -> SM {
  if (a.neg == b.neg) { return SM(add128(a.m, b.m), a.neg); }
  if (lt128(a.m, b.m)) { return SM(sub128(b.m, a.m), b.neg); }
  return SM(sub128(a.m, b.m), a.neg); }
fn smNeg(a: SM) -> SM { return SM(a.m, !a.neg); }
fn smProd(u: vec2<u32>, x: i32) -> SM { return SM(mul128(u, vec2<u32>(u32(abs(x)), 0u)), x < 0); }   // unsigned 64 x signed 32
fn mul256(a: vec4<u32>, b: vec4<u32>) -> array<u32, 8> {
  var r: array<u32, 8>;
  for (var i = 0; i < 4; i++) { var carry = 0u;
    for (var j = 0; j < 4; j++) { let p = mulu(a[i], b[j]); let s1 = r[i + j] + p.x; var c = 0u; if (s1 < p.x) { c = 1u; } let s2 = s1 + carry; if (s2 < s1) { c = c + 1u; } r[i + j] = s2; carry = p.y + c; }
    r[i + 4] = carry; }
  return r; }
// sign of num1/den1 - num2/den2, by cross-multiplying (a zero denominator gives equal, as on the CPU)
fn cmpFrac(n1in: SM, d1: SM, n2in: SM, d2: SM) -> i32 {
  var n1 = n1in; var n2 = n2in; if (d1.neg) { n1.neg = !n1.neg; } if (d2.neg) { n2.neg = !n2.neg; }
  let l = mul256(n1.m, d2.m); let r = mul256(n2.m, d1.m);
  var lz = true; var rz = true; var mag = 0;
  for (var k = 7; k >= 0; k--) { if (l[k] != 0u) { lz = false; } if (r[k] != 0u) { rz = false; } if (mag == 0 && l[k] != r[k]) { if (l[k] < r[k]) { mag = -1; } else { mag = 1; } } }
  let ln = n1.neg && !lz; let rn = n2.neg && !rz;
  if (ln != rn) { if (ln) { return -1; } return 1; }
  if (ln) { return -mag; }
  return mag; }
struct Shift { num: SM, den: SM }
// the derivative of the event's parameter along segment A when vertex v moves in x (axis 0) or y (axis 1)
fn shiftOf(A: u32, n: vec2<u32>, d: vec2<u32>, C: u32, v: u32, axis: u32) -> Shift {
  let a0 = A; let a1 = segInfo[A].z; let c0 = C; let c1 = segInfo[C].z;
  let Pa0 = vtx(a0); let Pa1 = vtx(a1); let Pc0 = vtx(c0); let Pc1 = vtx(c1);
  let dAx = Pa1.x - Pa0.x; let dAy = Pa1.y - Pa0.y; let dCx = Pc1.x - Pc0.x; let dCy = Pc1.y - Pc0.y;
  var D = cross(dAx, dAy, dCx, dCy); let Dneg = sign64(D) < 0; if (Dneg) { D = neg64(D); }
  let den = SM(mul128(D, d), Dneg);
  // cg(u) = gx * u.y - gy * u.x, for u = (w - a0) * d - n * dA, and for u = dC
  var cgC = dCy; if (axis == 1u) { cgC = -dCx; }
  var num = SM(vec4<u32>(0u), false); var touched = false;
  if (v == c0 || v == c1) {
    var w = Pc1; if (v == c1) { w = Pc0; }
    var part: SM;
    if (axis == 0u) { part = smAdd(smProd(d, w.y - Pa0.y), smNeg(smProd(n, dAy))); }
    else { part = smNeg(smAdd(smProd(d, w.x - Pa0.x), smNeg(smProd(n, dAx)))); }
    if (v == c0) { num = smAdd(num, part); }
    if (v == c1) { num = smAdd(num, smNeg(part)); }
    touched = true; }
  if (v == c0 && v == c1) { touched = true; }
  if (v == a0) { let lo = d.x - n.x; var hi = d.y - n.y; if (d.x < n.x) { hi = hi - 1u; } num = smAdd(num, smNeg(smProd(vec2<u32>(lo, hi), cgC))); touched = true; }
  if (v == a1) { num = smAdd(num, smNeg(smProd(n, cgC))); touched = true; }
  if (!touched) { return Shift(SM(vec4<u32>(0u), false), SM(vec4<u32>(1u, 0u, 0u, 0u), false)); }
  return Shift(num, den); }
fn otherEdge(A: u32, vid: u32) -> u32 { let pid = vid - params.n; if (pid >= arrayLength(&pairEdges)) { return A; } let e = pairEdges[pid]; if (e.x == A) { return e.y; } return e.x; }
// -1: p first, 1: q first, 0: the perturbation does not separate them (two segments on one line)
fn sosOrder(A: u32, p0: vec4<u32>, p1: vec4<u32>, q0: vec4<u32>, q1: vec4<u32>) -> i32 {
  let Cp = otherEdge(A, p1.w); let Cq = otherEdge(A, q1.w);
  var ids = array<u32, 6>(A, segInfo[A].z, Cp, segInfo[Cp].z, Cq, segInfo[Cq].z);
  for (var round = 0; round < 6; round++) {
    var top = 0u; var found = false;
    for (var k = 0; k < 6; k++) { if (ids[k] != 0xffffffffu && (!found || ids[k] > top)) { top = ids[k]; found = true; } }
    if (!found) { break; }
    for (var k = 0; k < 6; k++) { if (ids[k] == top) { ids[k] = 0xffffffffu; } }
    for (var axis = 0u; axis < 2u; axis++) {
      let sp = shiftOf(A, p0.xy, p0.zw, Cp, top, axis); let sq = shiftOf(A, q0.xy, q0.zw, Cq, top, axis);
      let c = cmpFrac(sp.num, sp.den, sq.num, sq.den);
      if (c != 0) { return c; } } }
  return 0; }
fn beforeExact(A: u32, k0: vec4<u32>, k1: vec4<u32>, p0: vec4<u32>, p1: vec4<u32>) -> bool {
  if (before(k0, p0)) { return true; }
  if (before(p0, k0)) { return false; }
  if (params.mode == 0u) { return false; }
  return sosOrder(A, k0, k1, p0, p1) < 0; }
@compute @workgroup_size(256) fn sortEvents(@builtin(global_invocation_id) gid_raw: vec3<u32>) { let gid = vec3<u32>(gid_raw.x + gid_raw.y * 16776960u, 0u, 0u);
  let i = gid.x; if (i >= params.n) { return; }
  let r0 = evStart[i]; let r1 = evStart[i + 1u]; if (badRange(r0, r1)) { return; }
  for (var a = r0 + 1u; a < r1; a++) {
    let k0 = events[a * 2u]; let k1 = events[a * 2u + 1u]; var b = a;
    loop { if (b == r0) { break; } let p = events[(b - 1u) * 2u]; let p1 = events[(b - 1u) * 2u + 1u]; if (!beforeExact(i, k0, k1, p, p1)) { break; } events[b * 2u] = p; events[b * 2u + 1u] = p1; b = b - 1u; }
    events[b * 2u] = k0; events[b * 2u + 1u] = k1;
  }
}`,`sort`),link:await t(`
struct LP { e: u32, v: u32, pad0: u32, pad1: u32 }
@group(0) @binding(0) var<uniform> lp: LP;
@group(0) @binding(1) var<storage, read> pv: array<vec4<u32>>;          // start vid, end vid, layer
@group(0) @binding(2) var<storage, read> pc: array<vec4<i32>>;          // sx, sy, ex, ey
@group(0) @binding(3) var<storage, read_write> vcount: array<atomic<u32>>;
@group(0) @binding(4) var<storage, read> vstart: array<u32>;
@group(0) @binding(5) var<storage, read_write> vlist: array<u32>;
@group(0) @binding(6) var<storage, read_write> succ: array<u32>;
@group(0) @binding(7) var<storage, read_write> labA: array<vec2<u32>>;   // label, next
@group(0) @binding(8) var<storage, read_write> labB: array<vec2<u32>>;
@compute @workgroup_size(256) fn vcountK(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u); if (g.x >= lp.e) { return; } atomicAdd(&vcount[pv[g.x].x], 1u); }
@compute @workgroup_size(256) fn vscatter(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u); if (g.x >= lp.e) { return; } let v = pv[g.x].x; let k = atomicAdd(&vcount[v], 1u); vlist[vstart[v] + k] = g.x; }
@compute @workgroup_size(256) fn successor(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u);
  let e = g.x; if (e >= lp.e) { return; }
  let v = pv[e].y; let a = vstart[v]; let b = vstart[v + 1u];
  if (b == a) { succ[e] = e; labA[e] = vec2<u32>(e, e); return; }
  var best = vlist[a];
  if (b - a > 1024u) { atomicAdd(&vcount[lp.v], 1u); succ[e] = e; labA[e] = vec2<u32>(e, e); return; }   // out-degree cap: a corrupt vstart must not spin the GPU
  if (b - a > 1u) {   // first outgoing edge clockwise from the reverse of the incoming one
    let q = pc[e]; let rin = atan2(f32(q.y - q.w), f32(q.x - q.z)); var bestAng = 10.0;
    for (var k = a; k < b; k++) { let o = vlist[k]; let r = pc[o]; var ang = rin - atan2(f32(r.w - r.y), f32(r.z - r.x));
      if (!(ang > 0.0)) { ang = ang + 6.2831853; } if (ang > 6.2831853) { ang = ang - 6.2831853; }   // a difference of two atan2 lies in [-2pi, 2pi]: one step each, no loop
      if (ang < bestAng) { bestAng = ang; best = o; } }
  }
  succ[e] = best; labA[e] = vec2<u32>(min(e, best), best);
}
@compute @workgroup_size(256) fn jumpAB(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u); let e = g.x; if (e >= lp.e) { return; } let s = labA[e]; let t = labA[s.y]; labB[e] = vec2<u32>(min(s.x, t.x), t.y); }
@compute @workgroup_size(256) fn jumpBA(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u); let e = g.x; if (e >= lp.e) { return; } let s = labB[e]; let t = labB[s.y]; labA[e] = vec2<u32>(min(s.x, t.x), t.y); }
`,`link`),scan:await t(z,`scan`),check:await t(`
@group(0) @binding(0) var<uniform> cp: vec4<u32>;   // n, cap
@group(0) @binding(1) var<storage, read> starts: array<u32>;
@group(0) @binding(2) var<storage, read_write> bad: array<atomic<u32>>;
@compute @workgroup_size(256) fn check(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u); let i = g.x; if (i >= cp.x) { return; }
  let lo = starts[i]; let hi = starts[i + 1u]; if (hi < lo || hi - lo > cp.y) { atomicAdd(&bad[0], 1u); } }`,`check`),glue:await t(`// a range from a corrupt scan must not spin the GPU: a dispatch keeps running after its process is killed (measured). Observed max 107 per cell, 13 per segment.
const RANGE_CAP = 4096u;
fn badRange(lo: u32, hi: u32) -> bool { return hi < lo || hi - lo > RANGE_CAP; }

fn mulu(a: u32, b: u32) -> vec2<u32> {   // unsigned 32x32 -> 64 (lo, hi)
  let al = a & 0xffffu; let ah = a >> 16u; let bl = b & 0xffffu; let bh = b >> 16u;
  let ll = al * bl; let lh = al * bh; let hl = ah * bl; let hh = ah * bh;
  var lo = ll; var hi = hh + (lh >> 16u) + (hl >> 16u);
  let t1 = lh << 16u; lo = lo + t1; if (lo < t1) { hi = hi + 1u; }
  let t2 = hl << 16u; lo = lo + t2; if (lo < t2) { hi = hi + 1u; }
  return vec2<u32>(lo, hi);
}
fn muls(a: i32, b: i32) -> vec2<u32> {   // signed 32x32 -> 64, two's complement
  let neg = (a < 0) != (b < 0);
  var r = mulu(u32(abs(a)), u32(abs(b)));
  if (neg) { r = neg64(r); }
  return r;
}
fn neg64(a: vec2<u32>) -> vec2<u32> { var lo = ~a.x; var hi = ~a.y; lo = lo + 1u; if (lo == 0u) { hi = hi + 1u; } return vec2<u32>(lo, hi); }
fn sub64(a: vec2<u32>, b: vec2<u32>) -> vec2<u32> { var hi = a.y - b.y; if (a.x < b.x) { hi = hi - 1u; } return vec2<u32>(a.x - b.x, hi); }
fn sign64(a: vec2<u32>) -> i32 { if ((a.y & 0x80000000u) != 0u) { return -1; } if (a.x == 0u && a.y == 0u) { return 0; } return 1; }
fn cross(ux: i32, uy: i32, vx: i32, vy: i32) -> vec2<u32> { return sub64(muls(ux, vy), muls(uy, vx)); }
fn orient(ax: i32, ay: i32, bx: i32, by: i32, cx: i32, cy: i32) -> i32 { return sign64(cross(bx - ax, by - ay, cx - ax, cy - ay)); }
fn u64f(a: vec2<u32>) -> f32 { return f32(a.y) * 4294967296.0 + f32(a.x); }   // non-negative values only
// exact rounded quotient round(num * |d| / den) for 0 <= num < den (u64), |d| < 2^31: restoring division in 128-bit arithmetic
fn add128u(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { var r: vec4<u32>; r.x = a.x + b.x; var c = select(0u, 1u, r.x < a.x);
  let y = a.y + b.y; var c1 = select(0u, 1u, y < a.y); r.y = y + c; if (r.y < y) { c1 = 1u; } c = c1;
  let z = a.z + b.z; var c2 = select(0u, 1u, z < a.z); r.z = z + c; if (r.z < z) { c2 = 1u; } c = c2; r.w = a.w + b.w + c; return r; }
fn sub128u(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { return add128u(a, add128u(vec4<u32>(~b.x, ~b.y, ~b.z, ~b.w), vec4<u32>(1u, 0u, 0u, 0u))); }
fn ge128(a: vec4<u32>, b: vec4<u32>) -> bool { if (a.w != b.w) { return a.w > b.w; } if (a.z != b.z) { return a.z > b.z; } if (a.y != b.y) { return a.y > b.y; } return a.x >= b.x; }
fn shl128(a: vec4<u32>, s: u32) -> vec4<u32> { if (s == 0u) { return a; } let t = 32u - s; return vec4<u32>(a.x << s, (a.y << s) | (a.x >> t), (a.z << s) | (a.y >> t), (a.w << s) | (a.z >> t)); }
fn roundedShift(num: vec2<u32>, den: vec2<u32>, d: i32) -> i32 {
  if (d == 0) { return 0; }
  let ad = u32(abs(d)); let lo = mulu(num.x, ad); let hi = mulu(num.y, ad);
  var n = vec4<u32>(lo.x, lo.y, 0u, 0u); n = add128u(n, vec4<u32>(0u, hi.x, hi.y, 0u));
  n = shl128(n, 1u); n = add128u(n, vec4<u32>(den.x, den.y, 0u, 0u));
  let dd = shl128(vec4<u32>(den.x, den.y, 0u, 0u), 1u);
  var q = 0u; var sh = shl128(dd, 31u);
  for (var b = 31; b >= 0; b--) { if (ge128(n, sh)) { n = sub128u(n, sh); q = q | (1u << u32(b)); }
    sh = vec4<u32>((sh.x >> 1u) | (sh.y << 31u), (sh.y >> 1u) | (sh.z << 31u), (sh.z >> 1u) | (sh.w << 31u), sh.w >> 1u); }
  if (d < 0) { return -i32(q); } return i32(q);
}
struct Params { n: u32, cells: u32, cs: i32, mode: u32 }
@group(0) @binding(0) var<uniform> params: Params;
@group(0) @binding(1) var<storage, read> segs: array<vec4<i32>>;
@group(0) @binding(2) var<storage, read> segInfo: array<vec4<u32>>;
@group(0) @binding(3) var<storage, read> layerInfo: array<vec4<i32>>;   // gw, gh, cellBase, 0
fn vtx(v: u32) -> vec2<i32> { return segs[v].xy; }
fn orientSoS(p: u32, q: u32, r: u32) -> i32 {   // Simulation of Simplicity: higher id dominates, x displacement before y
  let P = vtx(p); let Q = vtx(q); let R = vtx(r);
  let d = orient(P.x, P.y, Q.x, Q.y, R.x, R.y); if (d != 0) { return d; }
  var ids = array<u32, 3>(p, q, r);
  var cv = array<vec2<i32>, 3>(R - Q, P - R, Q - P);
  for (var round = 0; round < 3; round++) {
    var top = 0u; var found = false;
    for (var k = 0; k < 3; k++) { if (ids[k] != 0xffffffffu && (!found || ids[k] > top)) { top = ids[k]; found = true; } }
    if (!found) { break; }
    var c = vec2<i32>(0, 0);
    for (var k = 0; k < 3; k++) { if (ids[k] == top) { c = c + cv[k]; ids[k] = 0xffffffffu; } }
    if (c.y != 0) { return -sign(c.y); }
    if (c.x != 0) { return sign(c.x); }
  }
  return 0;
}
fn cellRange(i: u32) -> vec4<i32> { let s = segs[i]; return vec4<i32>(min(s.x, s.z) / params.cs, min(s.y, s.w) / params.cs, max(s.x, s.z) / params.cs, max(s.y, s.w) / params.cs); }

struct GP { n: u32, polys: u32, fill: u32, mode: u32 }
@group(0) @binding(4) var<uniform> gp: GP;
@group(0) @binding(5) var<storage, read> evStart: array<u32>;
@group(0) @binding(6) var<storage, read> events: array<vec4<u32>>;
@group(0) @binding(7) var<storage, read> polyInfo: array<vec4<u32>>;      // first, count, layer segStart, layer segEnd
@group(0) @binding(8) var<storage, read_write> work: array<u32>;
@group(0) @binding(9) var<storage, read_write> polyW: array<i32>;
fn leQ(v: u32, a0: u32, ay: i32, dA: vec2<i32>) -> bool {
  if (v == a0) { var s = sign(dA.y); if (s == 0) { s = sign(dA.x); } return s >= 0; }
  let d = vtx(v).y - ay; if (d != 0) { return d < 0; } return v < a0; }
@compute @workgroup_size(256) fn rays(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u);
  let p = g.x; if (p >= gp.polys) { return; }
  let pi = polyInfo[p]; let a0 = pi.x; let a1 = segInfo[a0].z; let A0 = vtx(a0); let dA = vtx(a1) - A0;
  var wn = 0;
  for (var c = pi.z; c < pi.w; c++) { let c1 = segInfo[c].z;
    if (leQ(c, a0, A0.y, dA) == leQ(c1, a0, A0.y, dA)) { continue; }
    var side = 1;
    if (c != a0) {
      if (c1 == a0) { side = orientSoS(c, c1, a1); if (side == 0) { let dc = vtx(c1) - vtx(c); side = sign(dc.x * dA.x + dc.y * dA.y); } }
      else { side = orientSoS(c, c1, a0); } }
    let C0 = vtx(c); let C1 = vtx(c1);
    if (C1.y > C0.y || (C1.y == C0.y && c1 > c)) { if (side > 0) { wn = wn + 1; } } else { if (side < 0) { wn = wn - 1; } } }
  polyW[p] = wn;
}
@compute @workgroup_size(256) fn deltaSums(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u);
  let a = g.x; if (a > gp.n) { return; } if (a == gp.n) { work[a] = 0u; return; }
  if (badRange(evStart[a], evStart[a + 1u])) { return; }
  var s = 0; for (var r = evStart[a]; r < evStart[a + 1u]; r++) { s = s + bitcast<i32>(events[r * 2u + 1u].x); } work[a] = bitcast<u32>(s);
}`,`glue`),pieces:await t(`// a range from a corrupt scan must not spin the GPU: a dispatch keeps running after its process is killed (measured). Observed max 107 per cell, 13 per segment.
const RANGE_CAP = 4096u;
fn badRange(lo: u32, hi: u32) -> bool { return hi < lo || hi - lo > RANGE_CAP; }

fn mulu(a: u32, b: u32) -> vec2<u32> {   // unsigned 32x32 -> 64 (lo, hi)
  let al = a & 0xffffu; let ah = a >> 16u; let bl = b & 0xffffu; let bh = b >> 16u;
  let ll = al * bl; let lh = al * bh; let hl = ah * bl; let hh = ah * bh;
  var lo = ll; var hi = hh + (lh >> 16u) + (hl >> 16u);
  let t1 = lh << 16u; lo = lo + t1; if (lo < t1) { hi = hi + 1u; }
  let t2 = hl << 16u; lo = lo + t2; if (lo < t2) { hi = hi + 1u; }
  return vec2<u32>(lo, hi);
}
fn muls(a: i32, b: i32) -> vec2<u32> {   // signed 32x32 -> 64, two's complement
  let neg = (a < 0) != (b < 0);
  var r = mulu(u32(abs(a)), u32(abs(b)));
  if (neg) { r = neg64(r); }
  return r;
}
fn neg64(a: vec2<u32>) -> vec2<u32> { var lo = ~a.x; var hi = ~a.y; lo = lo + 1u; if (lo == 0u) { hi = hi + 1u; } return vec2<u32>(lo, hi); }
fn sub64(a: vec2<u32>, b: vec2<u32>) -> vec2<u32> { var hi = a.y - b.y; if (a.x < b.x) { hi = hi - 1u; } return vec2<u32>(a.x - b.x, hi); }
fn sign64(a: vec2<u32>) -> i32 { if ((a.y & 0x80000000u) != 0u) { return -1; } if (a.x == 0u && a.y == 0u) { return 0; } return 1; }
fn cross(ux: i32, uy: i32, vx: i32, vy: i32) -> vec2<u32> { return sub64(muls(ux, vy), muls(uy, vx)); }
fn orient(ax: i32, ay: i32, bx: i32, by: i32, cx: i32, cy: i32) -> i32 { return sign64(cross(bx - ax, by - ay, cx - ax, cy - ay)); }
fn u64f(a: vec2<u32>) -> f32 { return f32(a.y) * 4294967296.0 + f32(a.x); }   // non-negative values only
// exact rounded quotient round(num * |d| / den) for 0 <= num < den (u64), |d| < 2^31: restoring division in 128-bit arithmetic
fn add128u(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { var r: vec4<u32>; r.x = a.x + b.x; var c = select(0u, 1u, r.x < a.x);
  let y = a.y + b.y; var c1 = select(0u, 1u, y < a.y); r.y = y + c; if (r.y < y) { c1 = 1u; } c = c1;
  let z = a.z + b.z; var c2 = select(0u, 1u, z < a.z); r.z = z + c; if (r.z < z) { c2 = 1u; } c = c2; r.w = a.w + b.w + c; return r; }
fn sub128u(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { return add128u(a, add128u(vec4<u32>(~b.x, ~b.y, ~b.z, ~b.w), vec4<u32>(1u, 0u, 0u, 0u))); }
fn ge128(a: vec4<u32>, b: vec4<u32>) -> bool { if (a.w != b.w) { return a.w > b.w; } if (a.z != b.z) { return a.z > b.z; } if (a.y != b.y) { return a.y > b.y; } return a.x >= b.x; }
fn shl128(a: vec4<u32>, s: u32) -> vec4<u32> { if (s == 0u) { return a; } let t = 32u - s; return vec4<u32>(a.x << s, (a.y << s) | (a.x >> t), (a.z << s) | (a.y >> t), (a.w << s) | (a.z >> t)); }
fn roundedShift(num: vec2<u32>, den: vec2<u32>, d: i32) -> i32 {
  if (d == 0) { return 0; }
  let ad = u32(abs(d)); let lo = mulu(num.x, ad); let hi = mulu(num.y, ad);
  var n = vec4<u32>(lo.x, lo.y, 0u, 0u); n = add128u(n, vec4<u32>(0u, hi.x, hi.y, 0u));
  n = shl128(n, 1u); n = add128u(n, vec4<u32>(den.x, den.y, 0u, 0u));
  let dd = shl128(vec4<u32>(den.x, den.y, 0u, 0u), 1u);
  var q = 0u; var sh = shl128(dd, 31u);
  for (var b = 31; b >= 0; b--) { if (ge128(n, sh)) { n = sub128u(n, sh); q = q | (1u << u32(b)); }
    sh = vec4<u32>((sh.x >> 1u) | (sh.y << 31u), (sh.y >> 1u) | (sh.z << 31u), (sh.z >> 1u) | (sh.w << 31u), sh.w >> 1u); }
  if (d < 0) { return -i32(q); } return i32(q);
}
struct Params { n: u32, cells: u32, cs: i32, mode: u32 }
@group(0) @binding(0) var<uniform> params: Params;
@group(0) @binding(1) var<storage, read> segs: array<vec4<i32>>;
@group(0) @binding(2) var<storage, read> segInfo: array<vec4<u32>>;
@group(0) @binding(3) var<storage, read> layerInfo: array<vec4<i32>>;   // gw, gh, cellBase, 0
fn vtx(v: u32) -> vec2<i32> { return segs[v].xy; }
fn orientSoS(p: u32, q: u32, r: u32) -> i32 {   // Simulation of Simplicity: higher id dominates, x displacement before y
  let P = vtx(p); let Q = vtx(q); let R = vtx(r);
  let d = orient(P.x, P.y, Q.x, Q.y, R.x, R.y); if (d != 0) { return d; }
  var ids = array<u32, 3>(p, q, r);
  var cv = array<vec2<i32>, 3>(R - Q, P - R, Q - P);
  for (var round = 0; round < 3; round++) {
    var top = 0u; var found = false;
    for (var k = 0; k < 3; k++) { if (ids[k] != 0xffffffffu && (!found || ids[k] > top)) { top = ids[k]; found = true; } }
    if (!found) { break; }
    var c = vec2<i32>(0, 0);
    for (var k = 0; k < 3; k++) { if (ids[k] == top) { c = c + cv[k]; ids[k] = 0xffffffffu; } }
    if (c.y != 0) { return -sign(c.y); }
    if (c.x != 0) { return sign(c.x); }
  }
  return 0;
}
fn cellRange(i: u32) -> vec4<i32> { let s = segs[i]; return vec4<i32>(min(s.x, s.z) / params.cs, min(s.y, s.w) / params.cs, max(s.x, s.z) / params.cs, max(s.y, s.w) / params.cs); }

struct GP { n: u32, polys: u32, fill: u32, mode: u32 }
@group(0) @binding(4) var<uniform> gp: GP;
@group(0) @binding(5) var<storage, read> evStart: array<u32>;
@group(0) @binding(6) var<storage, read> events: array<vec4<u32>>;
@group(0) @binding(7) var<storage, read> leftW: array<vec2<u32>>;       // per segment: (scanned delta sum, polygon index)
@group(0) @binding(8) var<storage, read> polyInfoW: array<vec4<i32>>;   // first, count, start winding, 0
@group(0) @binding(9) var<storage, read_write> pieceCount: array<u32>;
@group(0) @binding(10) var<storage, read_write> pv: array<vec4<u32>>;   // start vid, end vid, layer
@group(0) @binding(11) var<storage, read_write> pcd: array<vec4<i32>>;   // two entries per piece: coordinates, parent direction
fn insideOf(w: i32) -> bool { if (gp.fill == 3u) { return (w & 1) != 0; } if (gp.fill == 2u) { return w < 0; } if (gp.fill == 1u) { return w > 0; } return w != 0; }
@compute @workgroup_size(256) fn pieces(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u);
  let a = g.x; if (a >= gp.n) { return; }
  let lw = leftW[a]; let pw = polyInfoW[lw.y]; let firstScan = leftW[u32(pw.x)].x;
  var wl = pw.z + bitcast<i32>(lw.x - firstScan);
  let S = segs[a]; var x = S.x; var y = S.y; var vid = a; let nxt = segInfo[a].z; let dir = vec2<i32>(S.z - S.x, S.w - S.y); let layer = segInfo[a].x;
  var k = 0u; let base = pieceCount[a]; let r0 = evStart[a]; let r1 = evStart[a + 1u]; if (badRange(r0, r1)) { return; }
  for (var r = r0; r <= r1; r++) {
    var nx = S.z; var ny = S.w; var nv = nxt; var d = 0;
    if (r < r1) { let e = events[r * 2u + 1u]; d = bitcast<i32>(e.x); nx = bitcast<i32>(e.y); ny = bitcast<i32>(e.z); nv = e.w; }
    let il = insideOf(wl); let ir = insideOf(wl - 1);
    if (il != ir) {
      if (gp.mode == 1u) { let o = base + k;
        if (il) { pv[o] = vec4<u32>(vid, nv, layer, 0u); pcd[o * 2u] = vec4<i32>(x, y, nx, ny); pcd[o * 2u + 1u] = vec4<i32>(0, 0, dir.x, dir.y); }
        else { pv[o] = vec4<u32>(nv, vid, layer, 0u); pcd[o * 2u] = vec4<i32>(nx, ny, x, y); pcd[o * 2u + 1u] = vec4<i32>(0, 0, -dir.x, -dir.y); } }
      k = k + 1u; }
    x = nx; y = ny; vid = nv; wl = wl + d; }
  if (gp.mode == 0u) { pieceCount[a] = k; }
}`,`pieces`),ties:await t(`
@group(0) @binding(0) var<uniform> tp: vec4<u32>;
@group(0) @binding(1) var<storage, read> evStart: array<u32>;
@group(0) @binding(2) var<storage, read> events: array<vec4<u32>>;
@group(0) @binding(3) var<storage, read_write> tieList: array<atomic<u32>>;
fn mulu(a: u32, b: u32) -> vec2<u32> { let al = a & 0xffffu; let ah = a >> 16u; let bl = b & 0xffffu; let bh = b >> 16u; let ll = al * bl; let lh = al * bh; let hl = ah * bl; let hh = ah * bh;
  var lo = ll; var hi = hh + (lh >> 16u) + (hl >> 16u); let t1 = lh << 16u; lo = lo + t1; if (lo < t1) { hi = hi + 1u; } let t2 = hl << 16u; lo = lo + t2; if (lo < t2) { hi = hi + 1u; } return vec2<u32>(lo, hi); }
fn add128(a: vec4<u32>, b: vec4<u32>) -> vec4<u32> { var r: vec4<u32>; r.x = a.x + b.x; var c = select(0u, 1u, r.x < a.x);
  let y = a.y + b.y; var c1 = select(0u, 1u, y < a.y); r.y = y + c; if (r.y < y) { c1 = 1u; } c = c1;
  let z = a.z + b.z; var c2 = select(0u, 1u, z < a.z); r.z = z + c; if (r.z < z) { c2 = 1u; } c = c2; r.w = a.w + b.w + c; return r; }
fn mul128(a: vec2<u32>, b: vec2<u32>) -> vec4<u32> { let p00 = mulu(a.x, b.x); let p01 = mulu(a.x, b.y); let p10 = mulu(a.y, b.x); let p11 = mulu(a.y, b.y);
  var r = vec4<u32>(p00.x, p00.y, p11.x, p11.y); r = add128(r, vec4<u32>(0u, p01.x, p01.y, 0u)); r = add128(r, vec4<u32>(0u, p10.x, p10.y, 0u)); return r; }
@compute @workgroup_size(256) fn ties(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u);
  let a = g.x; if (a >= tp.x) { return; } if (evStart[a + 1u] < evStart[a] || evStart[a + 1u] - evStart[a] > 4096u) { return; }   // RANGE_CAP (this shader has no prelude)
  for (var r = evStart[a] + 1u; r < evStart[a + 1u]; r++) { let p = events[(r - 1u) * 2u]; let q = events[r * 2u];
    if (all(mul128(p.xy, q.zw) == mul128(q.xy, p.zw))) { let k = atomicAdd(&tieList[0], 1u); atomicStore(&tieList[1u + k], a); return; } }
}`,`ties`),zip:await t(`
@group(0) @binding(0) var<uniform> zp: vec4<u32>;
@group(0) @binding(1) var<storage, read> a: array<u32>;
@group(0) @binding(2) var<storage, read> b: array<u32>;
@group(0) @binding(3) var<storage, read_write> o: array<vec2<u32>>;
@compute @workgroup_size(256) fn zip(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u); if (g.x < zp.x) { o[g.x] = vec2<u32>(a[g.x], b[g.x]); } }`,`zip`),directions:await t(`
@group(0) @binding(0) var<uniform> dp: vec4<u32>;
@group(0) @binding(1) var<storage, read> pcd: array<vec4<i32>>;
@group(0) @binding(2) var<storage, read_write> dirOut: array<vec4<i32>>;
@compute @workgroup_size(256) fn dirs(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u); if (g.x < dp.x) { dirOut[g.x] = pcd[g.x * 2u + 1u]; } }`,`directions`),compact:await t(`
@group(0) @binding(0) var<uniform> dp: vec4<u32>;
@group(0) @binding(1) var<storage, read> pcd: array<vec4<i32>>;
@group(0) @binding(2) var<storage, read> succIn: array<u32>;
@group(0) @binding(3) var<storage, read> pvIn: array<vec4<u32>>;
@group(0) @binding(4) var<storage, read_write> compactOut: array<vec4<i32>>;
@compute @workgroup_size(256) fn compact(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = g_raw.x + g_raw.y * 16776960u; if (g < dp.x) { let c = pcd[g * 2u]; compactOut[g] = vec4<i32>(c.x, c.y, bitcast<i32>(succIn[g]), bitcast<i32>(pvIn[g].z)); } }`,`compact`),gate:await t(`
@group(0) @binding(0) var<uniform> gu: vec4<u32>;   // x: index into src, y: use src (1) or the constant z
@group(0) @binding(1) var<storage, read> bad: array<u32>;
@group(0) @binding(2) var<storage, read> src: array<u32>;
@group(0) @binding(3) var<storage, read_write> dst: array<u32>;
// a count for a later kernel's uniform, zero once any range check has failed: every later loop is bounded by that count
@compute @workgroup_size(1) fn gate() { var v = gu.z; if (gu.y == 1u) { v = src[gu.x]; } if (bad[0] != 0u) { v = 0u; } dst[0] = v; }`,`gate`),args:await t(`
@group(0) @binding(0) var<uniform> au: vec4<u32>;   // x: workgroup size
@group(0) @binding(1) var<storage, read> cnt: array<u32>;
@group(0) @binding(2) var<storage, read_write> args: array<u32>;
@compute @workgroup_size(1) fn argsK() { let groups = max(1u, (cnt[0] + au.x - 1u) / au.x); args[0] = min(groups, 65535u); args[1] = (groups + 65534u) / 65535u; args[2] = 1u; }`,`args`),polygonWinding:await t(`
@group(0) @binding(0) var<uniform> pu: vec4<u32>;
@group(0) @binding(1) var<storage, read> polyInfo: array<vec4<u32>>;
@group(0) @binding(2) var<storage, read> polyW: array<i32>;
@group(0) @binding(3) var<storage, read_write> polyInfoW: array<vec4<i32>>;
@compute @workgroup_size(256) fn polyWK(@builtin(global_invocation_id) g_raw: vec3<u32>) { let g = vec3<u32>(g_raw.x + g_raw.y * 16776960u, 0u, 0u); let p = g.x; if (p >= pu.x) { return; } let q = polyInfo[p]; polyInfoW[p] = vec4<i32>(i32(q.x), i32(q.y), polyW[p], 0); }`,`polygon winding`)},s={expand:i(o.expand,a.expand,`expand`),cellCount:i(o.bin,a.bin,`count`),cellScatter:i(o.bin,a.bin,`scatter`),intersect:i(o.intersect,a.intersect,`intersect`),sortEvents:i(o.sort,a.sort,`sortEvents`),vertexCount:i(o.link,a.link,`vcountK`),vertexScatter:i(o.link,a.link,`vscatter`),successor:i(o.link,a.link,`successor`),scanBlock:i(o.scan,a.scan,`scanBlock`),scanAddOffsets:i(o.scan,a.scan,`addOff`),checkRanges:i(o.check,a.check,`check`),rays:i(o.glue,a.glue,`rays`),deltaSums:i(o.glue,a.glue,`deltaSums`),pieces:i(o.pieces,a.pieces,`pieces`),ties:i(o.ties,a.ties,`ties`),zip:i(o.zip,a.zip,`zip`),directions:i(o.directions,a.directions,`dirs`),compact:i(o.compact,a.compact,`compact`),gate:i(o.gate,a.gate,`gate`),dispatchArguments:i(o.args,a.args,`argsK`),polygonWinding:i(o.polygonWinding,a.polygonWinding,`polyWK`)},c=/* @__PURE__ */ new Map,l=[],u=[],d=null,f=t=>{let n=e.createBuffer({size:16,usage:t});return u.push(n),n},p=(t,n)=>{let r=Math.max(65536,2**Math.ceil(Math.log2(Math.max(16,t)))),i=`${r}:${n}`,a=c.get(i)?.pop();return a||=e.createBuffer({size:r,usage:n|G.COPY_DST}),l.push([i,a]),a},m=()=>{for(let[e,t]of l)c.has(e)||c.set(e,[]),c.get(e).push(t);for(let e of u)e.destroy?.();l=[],u=[]},h=()=>(d||=e.createCommandEncoder(),d),g=(t,n)=>{let r=e.createBindGroup({layout:t,entries:n.map((e,t)=>({binding:t,resource:{buffer:e}}))});return u.push(r),r},_=(e,t,n,r)=>{let i=Math.ceil(r/256),a=1;i>K&&(a=Math.ceil(i/K),i=K);let o=h().beginComputePass();o.setPipeline(e),o.setBindGroup(0,g(t,n)),o.dispatchWorkgroups(i,a),o.end()},v=(e,t,n,r)=>{let i=h().beginComputePass();i.setPipeline(e),i.setBindGroup(0,g(t,n)),i.dispatchWorkgroupsIndirect(r,0),i.end()},y=e=>h().clearBuffer(e),b=(e,t,n,r,i)=>h().copyBufferToBuffer(e,t,n,r,i),x=t=>{let n=f(G.UNIFORM|G.COPY_DST);return e.queue.writeBuffer(n,0,new Uint32Array(t)),n},S=(e,t)=>{let n=Math.ceil(t/256),r=x([t,0,0,0]),i=p(n*4+4,G.STORAGE);_(s.scanBlock,a.scan,[r,e,i],t),n!==1&&(S(i,n),_(s.scanAddOffsets,a.scan,[r,e,i],t))},C=(e,t,n,r)=>_(s.checkRanges,a.check,[x([t,n,0,0]),e,r],t),w=(e,t,n,r,i,o=0)=>{let c=p(16,G.STORAGE|G.COPY_SRC),l=1,u=t;return t||(l=0,u=p(16,G.STORAGE)),_(s.gate,a.gate,[x([n,l,o,0]),e,u,c],1),b(c,0,r,i*4,4),c},T=e=>{let t=p(16,G.STORAGE|G.INDIRECT);return _(s.dispatchArguments,a.args,[x([256,0,0,0]),e,t],1),t},E=async()=>{d&&=(e.queue.submit([d.finish()]),null),await e.queue.onSubmittedWorkDone()},D=async(t,n,r)=>{let i=Math.max(4,n*4),a=e.createBuffer({size:Math.ceil(i/16)*16,usage:G.MAP_READ|G.COPY_DST}),o=e.createCommandEncoder();o.copyBufferToBuffer(t,0,a,0,Math.ceil(i/4)*4),e.queue.submit([o.finish()]),await a.mapAsync(1);let s=r(new Uint32Array(a.getMappedRange(),0,n));return a.unmap(),a.destroy(),s},O=async(t,n,r)=>{let i=t.segmentCount,o=t.cellCount,c=t.polygonCount,l=t.layerCount,u=Math.max(1,t.cellEntryCount),d=Math.max(65536,i*n),f=Math.ceil(d/2),h=i+d,g=i+f,O=2**Math.ceil(Math.log2(Math.max(h*32,d*32)));if(O>e.limits.maxStorageBufferBindingSize||O>e.limits.maxBufferSize)return{ok:!1,reason:`a ${O} byte buffer is over this device's limit`,overflow:!1};let k=performance.now(),A=x([i,o,ne,0]),j=x([i,o,ne,1]),M=p(i*8,G.STORAGE),N=p(c*4,G.STORAGE),P=p(l*16,G.STORAGE),F=p(c*16,G.STORAGE),I=(t,n,r)=>{n.gpuBuffer?b(n.gpuBuffer,n.offset??0,t,0,r*4):e.queue.writeBuffer(t,0,n,0,r)};I(M,t.points,i*2),I(N,t.polyLayer,c),I(P,t.layerInfo,l*4),I(F,t.polyInfo,c*4);let L=p(i*16,G.STORAGE),R=p(i*16,G.STORAGE),z=p(i*4,G.STORAGE),B=[0,1,2,3,4].map(()=>p(16,G.STORAGE)),V=p(16,G.STORAGE|G.COPY_SRC);y(V),_(s.expand,a.expand,[x([i,c,0,0]),M,F,N,L,R,z],i);let H=p((o+1)*4,G.STORAGE|G.COPY_SRC);y(H),_(s.cellCount,a.bin,[A,L,R,P,H,B[0],B[1]],i),S(H,o+1),C(H,o,re,V),w(V,null,0,j,1,o),w(V,null,0,A,1,o);let ee=p((o+1)*4,G.STORAGE),te=p(u*8,G.STORAGE);y(ee),_(s.cellScatter,a.bin,[A,L,R,P,ee,H,te],i);let U=p((i+1)*4,G.STORAGE|G.COPY_SRC),W=p(16,G.STORAGE),K=p(16,G.STORAGE|G.COPY_SRC);y(K),y(W),y(U),_(s.intersect,a.intersect,[A,L,R,P,H,te,U,B[0],B[2],W,B[1]],u),S(U,i+1),C(U,i,re,V);let ie=x([i,c,0,0]),ae=x([i,c,0,1]),oe=x([i,0,0,0]);for(let e of[j,ie,ae,oe])w(V,null,0,e,0,i);let se=p((i+1)*4,G.STORAGE);y(se);let ce=p(d*32,G.STORAGE),le=p(f*8,G.STORAGE);_(s.intersect,a.intersect,[j,L,R,P,H,te,se,ce,U,K,le],u),_(s.sortEvents,a.sort,[j,L,R,P,U,ce,le],i);let q=p(262148,G.STORAGE|G.COPY_SRC);y(q),_(s.ties,a.ties,[oe,U,ce,q],i);let ue=p((i+1)*4,G.STORAGE),J=p(c*4,G.STORAGE),de=[j,L,R,P,ie,U,ce,F,ue,J];_(s.rays,a.glue,de,c),_(s.deltaSums,a.glue,de,i+1),S(ue,i+1);let Y=p(c*16,G.STORAGE);_(s.polygonWinding,a.polygonWinding,[x([c,0,0,0]),F,J,Y],c);let X=p(i*8,G.STORAGE);_(s.zip,a.zip,[x([i,0,0,0]),ue,z,X],i);let fe=p((i+1)*4,G.STORAGE|G.COPY_SRC);y(fe);let pe=[j,L,R,P];_(s.pieces,a.pieces,[...pe,ie,U,ce,X,Y,fe,B[3],B[4]],i),S(fe,i+1);let me=p(h*16,G.STORAGE),he=p(h*32,G.STORAGE);_(s.pieces,a.pieces,[...pe,ae,U,ce,X,Y,fe,me,he],i);let ge=p(16,G.STORAGE|G.COPY_SRC);b(fe,i*4,ge,0,4);let _e=x([0,0,0,0]);b(ge,0,_e,0,4);let ve=T(ge),ye=p(h*16,G.STORAGE);v(s.directions,a.directions,[_e,he,ye],ve);let be=x([0,g,0,0]);b(ge,0,be,0,4);let xe=p((g+1)*4,G.STORAGE),Se=p((g+1)*4,G.STORAGE|G.COPY_SRC),Ce=p(h*4,G.STORAGE),we=p(h*4,G.STORAGE),Te=p(h*8,G.STORAGE),Ee=p(h*8,G.STORAGE);y(Se),y(xe),v(s.vertexCount,a.link,[be,me,ye,xe,B[2],Ce,we,Te,Ee],ve),S(xe,g+1),C(xe,g,1024,V);let De=w(V,ge,0,be,0),Z=T(De),Oe=[be,me,ye,Se,xe,Ce,we,Te,Ee];v(s.vertexScatter,a.link,Oe,Z),v(s.successor,a.link,Oe,Z);let ke=p(h*16,G.STORAGE|G.COPY_SRC);v(s.compact,a.compact,[_e,he,we,me,ke],ve);let Ae=p(32,G.STORAGE|G.COPY_SRC);b(ge,0,Ae,0,4),b(U,i*4,Ae,4,4),b(K,0,Ae,8,4),b(q,0,Ae,12,4),b(V,0,Ae,16,4),b(Se,g*4,Ae,20,4),await E();let[je,Me,Ne,Pe,Fe,Q]=await D(Ae,6,e=>Array.from(e)),Ie={pieceCount:je,eventCount:Me,pairCount:Ne,tiedSegments:Pe,eventsPerSegment:n};if(Me>d||Ne>f)return m(),{ok:!1,overflow:!0,reason:`${Me} crossings over the ${d} the buffers held`,...Ie};if(Fe>0||Q>0||je>h)return m(),{ok:!1,overflow:!1,reason:`the pipeline stopped itself: ${Fe} ranges out of bounds, ${Q} vertices over the degree limit`,...Ie};let Le=r(je);return await D(ke,je*4,e=>Le.set(new Int32Array(e.buffer,e.byteOffset,e.length))),m(),{ok:!0,ms:performance.now()-k,...Ie}},k=async(e,t)=>{if(e.segmentCount===0||e.polygonCount===0)return t(0),{ok:!0,ms:0,pieceCount:0,eventCount:0,pairCount:0,tiedSegments:0};let n=null;for(let r of ie)if(n=await O(e,r,t),n.ok||!n.overflow)return n;return n},A=await W(e);return{union:k,front:A,dispose:()=>{m();for(let e of c.values())for(let t of e)t.destroy();c.clear(),A.dispose()}}}const le=e=>typeof e?.contour_phase_mode==`function`,q=e=>typeof e?.contour_mesh==`function`;async function ue(e){return e.meshRoute!==!1&&e.contourGpu.front&&q(e.kernel)?fe(e):pe(e)}const J=({kernel:e,stl:t,paramsText:n,onProgress:r},i)=>{e.contour_phase_mode(0);let a=e.slice(t,n,r);return a?.stats&&(a.stats.contour_engine=`cpu`,a.stats.contour_engine_reason=i),a},de=({kernel:e,paramsText:t},n)=>(e.contour_phase_mode(0),n?.stats&&(n.stats.contour_engine=`cpu`,n.stats.contour_engine_reason=`this slice has its own contour path`,Number(JSON.parse(t).reuse_stages)>=2&&(n.stats.contour_engine=`reused`,delete n.stats.contour_engine_reason)),n),Y=({kernel:e,stl:t,paramsText:n,onProgress:r},i)=>{e.contour_phase_mode(i);try{return e.slice(t,n,r)}catch(t){throw e.contour_phase_mode(0),t}},X=({kernel:e,stl:t,paramsText:n,onProgress:r},i)=>{let a;try{a=e.slice(t,n,r)}finally{e.contour_phase_mode(0)}return a?.stats&&Object.assign(a.stats,{contour_engine:`gpu`},i),a};async function fe(e){let{kernel:t,contourGpu:n,canceled:r=()=>!1}=e,i=performance.now(),a=Y(e,3);if(!a?.captured)return de(e,a);let o=performance.now()-i,s=performance.now(),c;try{let e=t.contour_mesh();c=await n.front.cut(e.tris,e.planes)}catch(e){c={failure:String(e?.message??e)}}if(r())return t.contour_phase_mode(0),{error:`canceled`};if(c.failure)return J(e,c.failure);t.contour_origin_buffer(c.input.layerCount).set(c.origins),t.contour_open_layers().set(c.openLayers);let l;try{l=await n.union(c.input,e=>t.contour_result_buffer(e))}catch(e){l={ok:!1,reason:String(e?.message??e)}}if(r())return t.contour_phase_mode(0),{error:`canceled`};if(!l.ok)return J(e,l.reason);let u=t.contour_assemble();if(u.unavailable)return J(e,`a layer the GPU left open has no mesh to be rebuilt from`);let d=performance.now()-s,f=0;for(let e of c.openLayers)f+=e;return X(e,{contour_front:`gpu`,contour_capture_ms:o,contour_front_ms:c.ms,contour_gpu_ms:d,contour_fallback_layers:u.fallbackLayers,contour_open_layers:f,contour_pieces:l.pieceCount,contour_crossings:l.eventCount})}async function pe(e){let{kernel:t,contourGpu:n,canceled:r=()=>!1}=e,i=performance.now(),a=Y(e,1);if(!a?.captured)return de(e,a);let o=performance.now()-i,s=performance.now(),c;try{c=await n.union(t.contour_gpu_input(),e=>t.contour_result_buffer(e))}catch(e){c={ok:!1,reason:String(e?.message??e)}}if(r())return t.contour_phase_mode(0),{error:`canceled`};if(!c.ok)return J(e,c.reason);let l=t.contour_assemble(),u=performance.now()-s;return X(e,{contour_front:`cpu`,contour_capture_ms:o,contour_gpu_ms:u,contour_fallback_layers:l.fallbackLayers,contour_pieces:c.pieceCount,contour_crossings:c.eventCount})}const me=.5;function he(e,t){return t<=e.tipLayers?e.minRadius+(e.branchRadius-e.minRadius)*t/e.tipLayers:e.branchRadius+(t-e.tipLayers)*e.radiusIncreasePerLayer}function ge({tips:e,layerCount:t,settings:n,bed:r,grid:i,reachAt:a}){let o=/* @__PURE__ */ new Map,s=0;for(let n=0;n+3<e.length;n+=4){let r=Math.round(e[n+2]);r<0||r>=t||(o.has(r)||o.set(r,[]),o.get(r).push({x:e[n],y:e[n+1],height:0,radius:e[n+3]}),s++)}let c=Array.from({length:t},()=>[]),l=(e,t,r,i,a,o)=>{let s=i-t,l=a-r,u=Math.hypot(s,l),d=1,f=0;u>1e-9&&(d=s/u,f=l/u);let p=Math.min(2,Math.hypot(u,n.layerHeight)/n.layerHeight);c[e].push((t+i)/2,(r+a)/2,d,f,o,p,u/2,0)},u=(e,t,n)=>e-n>=r.minX&&e+n<=r.maxX&&t-n>=r.minY&&t+n<=r.maxY,d={tips:s,steps:0,merges:0,roots:0,onModel:0,withoutGrowth:0,withoutRoom:0},f=[0,0];for(let e=-i.movePixels;e<=i.movePixels;e++)for(let t=-i.movePixels;t<=i.movePixels;t++)(t!==0||e!==0)&&t*t+e*e<=i.movePixels*i.movePixels&&f.push(t,e);let p=i.layersPerStep??1,m=(e,t)=>t+(Math.floor((e-t)/i.pixel)+.5)*i.pixel,h=Math.max(n.maxMove,i.movePixels*i.pixel),g=[];for(let e=t-1;e>=0;e--){for(let t of o.get(e)??[])g.push(t);if(e===0)break;let t=Math.floor((e-1)/p),r=/* @__PURE__ */ new Map;g.forEach((e,t)=>{let n=Math.floor(e.x/30)*65536+Math.floor(e.y/30);r.has(n)||r.set(n,[]),r.get(n).push(t)});let s=[];for(let o=0;o<g.length;o++){let c=g[o];d.steps++;let h=c.x,_=c.y,v=1/0,y=Math.floor(c.x/30),b=Math.floor(c.y/30);for(let e=-1;e<=1;e++)for(let t=-1;t<=1;t++)for(let n of r.get((y+e)*65536+b+t)??[]){if(n===o)continue;let e=Math.hypot(g[n].x-c.x,g[n].y-c.y);e<v&&(v=e,h=g[n].x,_=g[n].y)}let x=he(n,c.height+1),S=m(c.x,i.originX),C=m(c.y,i.originY),w=-1,T=1/0,E=-1,D=1/0,O=-1,k=0,A=1;t!==Math.floor(e/p)&&(A=f.length/2);for(let e=0;e<A;e++){let n=S+f[e*2]*i.pixel,r=C+f[e*2+1]*i.pixel,o=a(t,n,r);if(!u(n,r,c.radius)||(o>k&&(k=o,O=e),o<c.radius))continue;let s=Math.hypot(n-h,r-_);s<D&&(D=s,E=e),o>=x&&u(n,r,x)&&s<T&&(T=s,w=e)}let j=x,M=c.height+1;if(w<0){if(j=c.radius,M=c.height,w=E,w>=0)d.withoutGrowth++;else{if(O<0){d.onModel++,l(e,c.x,c.y,c.x,c.y,c.radius);continue}w=O,d.withoutRoom++}}let N=S+f[w*2]*i.pixel,P=C+f[w*2+1]*i.pixel;l(e,N,P,c.x,c.y,(c.radius+j)/2),c.x=N,c.y=P,c.radius=j,c.height=M,s.push(c)}s.sort((e,t)=>t.radius-e.radius);let c=[],_=/* @__PURE__ */ new Map,v=h;s.length&&(v=Math.max(h,s[0].radius*me));for(let e of s){let t=Math.floor(e.x/v),n=Math.floor(e.y/v),r=null;for(let i=-1;i<=1&&!r;i++)for(let a=-1;a<=1&&!r;a++)for(let o of _.get((t+i)*65536+n+a)??[])if(Math.hypot(o.x-e.x,o.y-e.y)<=Math.max(h,o.radius*me)){r=o;break}if(r){d.merges++,r.height=Math.max(r.height,e.height);continue}c.push(e);let i=t*65536+n;_.has(i)||_.set(i,[]),_.get(i).push(e)}g=c}for(let e of g)d.roots++,l(0,e.x,e.y,e.x,e.y,e.radius);let _=new Uint32Array(t+1);for(let e=0;e<t;e++)_[e+1]=_[e]+c[e].length/8;let v=new Float32Array(_[t]*8);return c.forEach((e,t)=>v.set(e,_[t]*8)),{sections:v,layerStart:_,stats:d}}const _e=[1,0,-1,0],ve=[0,1,0,-1],ye=[0,1,0,-1],be=[-1,0,1,0],xe=[0,1,1,0],Se=[0,0,1,1];let Ce=/* @__PURE__ */ new Int32Array,we=/* @__PURE__ */ new Uint8Array;const Te=e=>(e-=e>>>1&1431655765,e=(e&858993459)+(e>>>2&858993459),Math.imul(e+(e>>>4)&252645135,16843009)>>>24);function Ee(e,t,n,r,i,a){let o=Math.ceil((i+2)/32),s=o*32,c=o*(a+2);Ce.length<c?Ce=new Int32Array(c):Ce.fill(0,0,c),we.length<s*(a+2)&&(we=new Uint8Array(s*(a+2)));let l=Ce,u=we;for(let s=0;s<a;s++){let a=(r+s)*t,c=(s+1)*o;for(let r=0;r<o;r++){let o=Math.max(0,1-r*32),s=Math.min(32,i+1-r*32);if(s<=o)continue;let u=n-1+r*32,d=Math.floor(u/32),f=u-d*32,p=0;d>=0&&d<t&&(p=e[a+d]>>>f),f>0&&d+1>=0&&d+1<t&&(p|=e[a+d+1]<<32-f);let m=-1;s-o<32&&(m=(1<<s-o)-1<<o),l[c+r]=p&m}}let d=/* @__PURE__ */ new Int32Array(1024),f=0,p=0;for(let e=1;e<a+1;e++)for(let t=0,n=e*o;t<o;t++,n++){let r=l[n];if(r===0)continue;p+=Te(r);let i=r<<1,a=r>>>1;t>0&&(i|=l[n-1]>>>31),t+1<o&&(a|=l[n+1]<<31);let c=r&~l[n-o],m=r&~a,h=r&~l[n+o],g=r&~i,_=c|m|h|g;for(;_!==0;){let n=31-Math.clz32(_&-_);_&=_-1;let r=e*s+t*32+n;if(u[r]=c>>>n&1|(m>>>n&1)<<1|(h>>>n&1)<<2|(g>>>n&1)<<3,f===d.length){let e=new Int32Array(d.length*2);e.set(d),d=e}d[f++]=r}}let m=e=>l[e>>>5]>>>(e&31)&1,h=[];for(let e=0;e<f;e++){let t=d[e];for(;u[t]!==0;){let e=0;for(;!(u[t]&1<<e);)e++;let n=[],r=t,i=-1;for(;u[r]&1<<e;){if(u[r]&=~(1<<e),e!==i){let t=r%s-1,a=(r-r%s)/s-1;n.push(t+xe[e],a+Se[e]),i=e}let t=r+_e[e]+ve[e]*s,a=t+ye[e]+be[e]*s;m(t)!==0&&m(a)!==0?(r=a,e=(e+3)%4):m(t)===0?e=(e+1)%4:r=t}n.length>=8&&h.push(n)}}return{rings:h,solidPixels:p}}function De(e,t){let n=e.length/2;if(n<4)return e;let r=0,i=-1;for(let t=1;t<n;t++){let n=(e[t*2]-e[0])**2+(e[t*2+1]-e[1])**2;n>i&&(i=n,r=t)}let a=new Uint8Array(n+1);a[0]=1,a[r]=1,a[n]=1;let o=t=>e[t%n*2],s=t=>e[t%n*2+1],c=[0,r,r,n];for(;c.length;){let e=c.pop(),n=c.pop(),r=o(n),i=s(n),l=o(e)-r,u=s(e)-i,d=Math.hypot(l,u)||1,f=t,p=-1;for(let t=n+1;t<e;t++){let e=Math.abs((o(t)-r)*u-(s(t)-i)*l)/d;e>f&&(f=e,p=t)}p>=0&&(a[p]=1,c.push(n,p,p,e))}let l=[];for(let t=0;t<n;t++)a[t]&&l.push(e[t*2],e[t*2+1]);return l}const Z=.1,Oe=.05,ke=65535,Ae=4096,je=.001,Me=`struct Slot { origin: vec2f, extent: vec2f, pixelMm: f32, xyDistance: f32, maxRadius: f32, logSpan: f32, step: i32, first: i32, movePixels: i32,
  tileSize: vec2i, tileOrigin: vec2i, sourceOrigin: vec2i }
@group(0) @binding(0) var<uniform> slot: Slot;
fn toClip(point: vec2f) -> vec2f { let unit = (point - slot.origin) / slot.extent; return vec2f(unit.x * 2.0 - 1.0, 1.0 - unit.y * 2.0); }`,Ne=`@vertex fn full(@builtin(vertex_index) index: u32) -> @builtin(position) vec4f {
  return vec4f(f32(i32(index & 1u) * 4 - 1), f32(i32(index >> 1u) * 4 - 1), 0.5, 1.0); }`,Pe=`${Me}
@vertex fn fan(@location(0) position: vec2f) -> @builtin(position) vec4f { return vec4f(toClip(position), 0.5, 1.0); }
@fragment fn none() {}
${Ne}
@fragment fn seed(@builtin(position) at: vec4f) -> @location(0) vec2u { return vec2u(at.xy); }
@fragment fn unseed() -> @location(0) vec2u { return vec2u(${ke}u); }`,Fe=`${Me}
@group(0) @binding(1) var source: texture_2d<u32>;
${Ne}
@fragment fn jump(@builtin(position) at: vec4f) -> @location(0) vec2u {
  let here = vec2i(at.xy); let low = slot.tileOrigin; let high = low + slot.tileSize;
  var best = vec2u(${ke}u); var bestDistance = 3.0e38;
  for (var dy = -1; dy <= 1; dy++) { for (var dx = -1; dx <= 1; dx++) {
    let sampleAt = here + vec2i(dx, dy) * slot.step;
    if (sampleAt.x < low.x || sampleAt.y < low.y || sampleAt.x >= high.x || sampleAt.y >= high.y) { continue; }
    let candidate = textureLoad(source, sampleAt, 0).xy;
    if (candidate.x == ${ke}u) { continue; }
    let delta = vec2f(vec2i(candidate) - here); let distance = dot(delta, delta);
    if (distance < bestDistance) { bestDistance = distance; best = candidate; }
  } }
  return best; }`,Q=`${Me}
@group(0) @binding(1) var nearest: texture_2d<u32>;
@group(0) @binding(2) var below: texture_2d<f32>;
${Ne}
struct Out { @location(0) reach: f32, @location(1) coded: f32 }
@fragment fn reachable(@builtin(position) at: vec4f) -> Out {
  let here = vec2i(at.xy); let local = here - slot.tileOrigin;
  let seed = textureLoad(nearest, here, 0).xy;
  var value = slot.maxRadius;
  if (seed.x != ${ke}u) { value = min(slot.maxRadius, length(vec2f(vec2i(seed) - here)) * slot.pixelMm - slot.xyDistance); }
  if (slot.first == 0) {
    var carried = -1.0e30; let reachSquared = slot.movePixels * slot.movePixels;
    for (var dy = -slot.movePixels; dy <= slot.movePixels; dy++) { for (var dx = -slot.movePixels; dx <= slot.movePixels; dx++) {
      if (dx * dx + dy * dy > reachSquared) { continue; }
      let sampleAt = slot.sourceOrigin + clamp(local + vec2i(dx, dy), vec2i(0), slot.tileSize - vec2i(1));
      carried = max(carried, textureLoad(below, sampleAt, 0).x);
    } }
    value = min(value, carried);
  }
  // 0: the pixel itself is solid (the model, or a layer within the z distances of it); 1: free, with room for no branch
  var code = 1.0;
  if (seed.x == u32(here.x) && seed.y == u32(here.y)) { code = 0.0; }
  else if (value >= ${Oe}) { code = clamp(floor(2.0 + 253.0 * log(value / ${Oe}) / slot.logSpan), 2.0, 255.0); }
  return Out(value, code / 255.0); }`,Ie=`${Me}
@group(0) @binding(1) var nearest: texture_2d<u32>;
struct Corner { @builtin(position) position: vec4f, @location(0) local: vec2f, @location(1) @interpolate(flat) shape: vec2f, @location(2) @interpolate(flat) halfRun: f32 }
@vertex fn section(@builtin(vertex_index) index: u32, @location(0) centre: vec2f, @location(1) along: vec2f, @location(2) shape: vec2f, @location(3) run: vec2f) -> Corner {
  let corners = array<vec2f, 6>(vec2f(-1, -1), vec2f(1, -1), vec2f(1, 1), vec2f(-1, -1), vec2f(1, 1), vec2f(-1, 1));
  let local = corners[index] * vec2f(max(shape.x * shape.y, run.x + shape.x), shape.x);
  let point = centre + along * local.x + vec2f(-along.y, along.x) * local.y;
  return Corner(vec4f(toClip(point), 0.5, 1.0), local, shape, run.x); }
@fragment fn inside(corner: Corner) -> @location(0) f32 {
  let radius = corner.shape.x;
  let scaled = corner.local / vec2f(radius * corner.shape.y, radius);
  let beside = vec2f(max(abs(corner.local.x) - corner.halfRun, 0.0), corner.local.y);
  if (dot(scaled, scaled) > 1.0 && dot(beside, beside) > radius * radius) { discard; }
  let here = vec2i(corner.position.xy); let seed = textureLoad(nearest, here, 0).xy;
  if (seed.x != ${ke}u && length(vec2f(vec2i(seed) - here)) * slot.pixelMm < slot.xyDistance) { discard; }
  return 1.0; }`,Le=`@group(0) @binding(0) var mask: texture_2d<f32>;
${Ne}
@fragment fn pack(@builtin(position) position: vec4f) -> @location(0) u32 {
  let first = vec2i(i32(position.x) * 32, i32(position.y));
  let width = i32(textureDimensions(mask).x);
  var bits = 0u;
  for (var bit = 0; bit < 32; bit++) {
    if (first.x + bit < width && textureLoad(mask, first + vec2i(bit, 0), 0).r > 0.5) { bits |= 1u << u32(bit); }
  }
  return bits; }`,Re=2147483648,ze=`struct Table { mixed: atomic<u32>, entries: array<u32> }
struct Batch { rows: u32, blocksPerRow: u32, blockCount: u32, unused: u32 }
@group(0) @binding(0) var coded: texture_2d<f32>;
@group(0) @binding(1) var<storage, read_write> table: Table;
@group(0) @binding(2) var<storage, read_write> blocks: array<u32>;
@group(0) @binding(3) var<uniform> batch: Batch;
fn codeAt(x: u32, y: u32, width: u32) -> u32 {
  if (x >= width || y >= batch.rows) { return 0u; }
  return u32(round(textureLoad(coded, vec2u(x, y), 0).r * 255.0)); }
@compute @workgroup_size(64) fn pack(@builtin(global_invocation_id) id: vec3u) {
  let block = id.x;
  if (block >= batch.blockCount) { return; }
  let width = textureDimensions(coded).x;
  let left = (block % batch.blocksPerRow) * 8u; let top = (block / batch.blocksPerRow) * 8u;
  var words: array<u32, 16>;
  let first = codeAt(left, top, width);
  var uniform = true;
  for (var row = 0u; row < 8u; row++) { for (var column = 0u; column < 8u; column++) {
    let code = codeAt(left + column, top + row, width);
    if (code != first) { uniform = false; }
    let at = row * 8u + column;
    words[at / 4u] |= code << ((at % 4u) * 8u);
  } }
  if (uniform) { table.entries[block] = first; return; }
  let slot = atomicAdd(&table.mixed, 1u);
  table.entries[block] = ${Re}u | slot;
  for (var word = 0u; word < 16u; word++) { blocks[slot * 16u + word] = words[word]; }
}`;function Be(e){let t=e.createBindGroupLayout({entries:[{binding:0,visibility:4,texture:{sampleType:`unfilterable-float`}},{binding:1,visibility:4,buffer:{type:`storage`}},{binding:2,visibility:4,buffer:{type:`storage`}},{binding:3,visibility:4,buffer:{type:`uniform`}}]}),n=e.createComputePipeline({layout:e.createPipelineLayout({bindGroupLayouts:[t]}),compute:{module:e.createShaderModule({code:ze}),entryPoint:`pack`}});return{encode:(r,i,a,o)=>{let s=Math.ceil(a/8),c=s*Math.ceil(o/8),l=(c+1)*4,u=e.createBuffer({size:l,usage:132}),d=e.createBuffer({size:c*64,usage:132}),f=e.createBuffer({size:16,usage:72});e.queue.writeBuffer(f,0,new Uint32Array([o,s,c,0]));let p=e.createBuffer({size:l,usage:9}),m=r.beginComputePass();return m.setPipeline(n),m.setBindGroup(0,e.createBindGroup({layout:t,entries:[{binding:0,resource:i},{binding:1,resource:{buffer:u}},{binding:2,resource:{buffer:d}},{binding:3,resource:{buffer:f}}]})),m.dispatchWorkgroups(Math.ceil(c/64)),m.end(),r.copyBufferToBuffer(u,0,p,0,l),{submitted:async()=>{await p.mapAsync(1);let t=new Uint32Array(p.getMappedRange()),n=t[0],r=/* @__PURE__ */ new Uint8Array,i=null;if(n>0){i=e.createBuffer({size:n*64,usage:9});let t=e.createCommandEncoder();t.copyBufferToBuffer(d,0,i,0,n*64),e.queue.submit([t.finish()]),await i.mapAsync(1),r=new Uint8Array(i.getMappedRange())}return u.destroy(),d.destroy(),f.destroy(),{table:t.subarray(1),blocks:r,blocksPerRow:s,bytes:t.byteLength+r.byteLength,release:()=>{p.unmap(),p.destroy(),i&&(i.unmap(),i.destroy())}}}}}}}function Ve(e,t,n){let r=e.table[Math.floor(n/8)*e.blocksPerRow+Math.floor(t/8)];return r<Re?r:e.blocks[(r-Re)*64+n%8*8+t%8]}const He=e=>{let t=[];for(let n=2**Math.ceil(Math.log2(Math.max(2,e)));n>=1;n/=2)t.push(n);return t.push(1),t};function Ue(e){let t=e.createShaderModule({code:Pe}),n=e.createShaderModule({code:Fe}),r=e.createShaderModule({code:Q}),i=e.createShaderModule({code:Ie}),a={binding:0,visibility:3,buffer:{type:`uniform`,hasDynamicOffset:!0,minBindingSize:72}},o={binding:1,visibility:2,texture:{sampleType:`uint`}},s={binding:2,visibility:2,texture:{sampleType:`unfilterable-float`}},c=e.createBindGroupLayout({entries:[a]}),l=e.createBindGroupLayout({entries:[a,o]}),u=e.createBindGroupLayout({entries:[a,o,s]}),d=t=>e.createPipelineLayout({bindGroupLayouts:[t]}),f={compare:`always`,passOp:`keep`,failOp:`keep`,depthFailOp:`keep`},p=Array.from({length:8},(n,r)=>e.createRenderPipeline({layout:d(c),vertex:{module:t,entryPoint:`fan`,buffers:[{arrayStride:8,attributes:[{shaderLocation:0,offset:0,format:`float32x2`}]}]},fragment:{module:t,entryPoint:`none`,targets:[{format:`rg16uint`,writeMask:0}]},primitive:{cullMode:`none`},depthStencil:{format:`depth24plus-stencil8`,depthCompare:`always`,depthWriteEnabled:!1,stencilWriteMask:1<<r,stencilFront:{...f,passOp:`invert`},stencilBack:{...f,passOp:`invert`}}})),m=e.createRenderPipeline({layout:d(c),vertex:{module:t,entryPoint:`full`},fragment:{module:t,entryPoint:`seed`,targets:[{format:`rg16uint`}]},depthStencil:{format:`depth24plus-stencil8`,depthCompare:`always`,depthWriteEnabled:!1,stencilWriteMask:0,stencilFront:{...f,compare:`not-equal`},stencilBack:{...f,compare:`not-equal`}}}),h=e.createRenderPipeline({layout:d(c),vertex:{module:t,entryPoint:`full`},fragment:{module:t,entryPoint:`unseed`,targets:[{format:`rg16uint`}]},depthStencil:{format:`depth24plus-stencil8`,depthCompare:`always`,depthWriteEnabled:!1,stencilWriteMask:0,stencilFront:{...f,compare:`equal`},stencilBack:{...f,compare:`equal`}}}),g=e.createRenderPipeline({layout:d(l),vertex:{module:n,entryPoint:`full`},fragment:{module:n,entryPoint:`jump`,targets:[{format:`rg16uint`}]}}),_=e.createRenderPipeline({layout:d(u),vertex:{module:r,entryPoint:`full`},fragment:{module:r,entryPoint:`reachable`,targets:[{format:`r32float`},{format:`r8unorm`}]}}),v={arrayStride:32,stepMode:`instance`,attributes:[0,1,2,3].map(e=>({shaderLocation:e,offset:e*8,format:`float32x2`}))},y=e.createRenderPipeline({layout:d(l),vertex:{module:i,entryPoint:`section`,buffers:[v]},fragment:{module:i,entryPoint:`inside`,targets:[{format:`r8unorm`}]}}),b=e.createShaderModule({code:Le}),x=e.createBindGroupLayout({entries:[{binding:0,visibility:2,texture:{sampleType:`float`}}]}),S=e.createRenderPipeline({layout:d(x),vertex:{module:b,entryPoint:`full`},fragment:{module:b,entryPoint:`pack`,targets:[{format:`r32uint`}]}}),C=Be(e),w=({tileWidth:t,tileRows:n,uniforms:r,jumpSteps:i,jumpSlotOf:a})=>{let o=Math.min(Ae,e.limits.maxTextureDimension2D),s=Math.max(1,Math.floor(o/t)),u=Math.min(32,s*Math.max(1,Math.floor(o/n))),d=[Math.min(s,u)*t,Math.ceil(u/s)*n],f=e.createTexture({size:d,format:`depth24plus-stencil8`,usage:16}),_=[0,1].map(()=>e.createTexture({size:d,format:`rg16uint`,usage:20})),v=_.map(e=>e.createView()),y=f.createView(),b={binding:0,resource:{buffer:r,size:72}},x=e.createBindGroup({layout:c,entries:[b]}),S=v.map(t=>e.createBindGroup({layout:l,entries:[b,{binding:1,resource:t}]}));return{size:d,tileCount:u,tileOrigin:e=>[e%s*t,Math.floor(e/s)*n],seedViews:v,sampledGroups:S,slotGroup:x,slotBinding:b,flood:(e,t,n)=>{let r=e.beginRenderPass({colorAttachments:[{view:v[0],loadOp:`load`,storeOp:`store`}],depthStencilAttachment:{view:y,depthClearValue:1,depthLoadOp:`clear`,depthStoreOp:`discard`,stencilClearValue:0,stencilLoadOp:`clear`,stencilStoreOp:`discard`}});r.setStencilReference(0),r.setVertexBuffer(0,t.buffer);for(let e of n)r.setBindGroup(0,x,[e.fillSlot*256]),r.setViewport(...e.rect,0,1),r.setScissorRect(...e.rect),e.layers.forEach((e,n)=>{let i=t.layerVertexStart[e+1]-t.layerVertexStart[e];i>0&&(r.setPipeline(p[n]),r.draw(i,1,t.layerVertexStart[e]))});r.setViewport(0,0,d[0],d[1],0,1);for(let e of[m,h]){r.setPipeline(e);for(let e of n)r.setScissorRect(...e.rect),r.draw(3)}r.end();let o=0;for(let t=0;t<i;t++){let r=e.beginRenderPass({colorAttachments:[{view:v[1-o],loadOp:`load`,storeOp:`store`}]});r.setPipeline(g),n.forEach((e,n)=>{r.setBindGroup(0,S[o],[a(n,t)*256]),r.setScissorRect(...e.rect),r.draw(3)}),r.end(),o=1-o}return o},destroy:()=>{f.destroy(),_.forEach(e=>e.destroy())}}};return{run:async(t,{canceled:n=()=>!1}={})=>{let r=performance.now(),i={layerHeight:t.layerHeight,xyDistance:t.xyDistance,maxMove:t.maxMove,minRadius:t.minRadius,branchRadius:t.branchRadius,radiusIncreasePerLayer:t.radiusIncreasePerLayer,tipLayers:t.tipLayers},a=t.tips,o=Math.min(t.supportLayers,t.outlines.layerRingStart.length-1);if(!(a.length>=4)||o<1)return{ok:!1,reason:`the slice has no support tips`};if(!(i.maxMove>0))return{ok:!1,reason:`the branch angle allows no sideways move`};let s=.2,c=Math.max(2,Math.ceil(s/i.maxMove-je)),l=Math.max(1,Math.floor(i.maxMove*c/s+je));if(t.zDistanceBottomLayers+t.zDistanceTopLayers+c>8)return{ok:!1,reason:`the support z distance spans more layers than the collision fill joins`};let{layerRingStart:d,ringStart:f,points:p}=t.outlines,m=0;for(let e=2;e<a.length;e+=4)m=Math.max(m,Math.round(a[e]));let h=Math.min(o,m+1),g=he(i,h)+i.maxMove,v=1/0,b=1/0,T=-1/0,E=-1/0;for(let e=0;e<p.length;e+=2)v=Math.min(v,p[e]),T=Math.max(T,p[e]),b=Math.min(b,p[e+1]),E=Math.max(E,p[e+1]);for(let e=0;e<a.length;e+=4)v=Math.min(v,a[e]),T=Math.max(T,a[e]),b=Math.min(b,a[e+1]),E=Math.max(E,a[e+1]);let D=g+i.xyDistance+1,O={minX:t.bedMinX,minY:t.bedMinY,maxX:t.bedMaxX,maxY:t.bedMaxY},k=Math.max(O.minX,v-D),A=Math.max(O.minY,b-D),j=Math.min(O.maxX,T+D)-k,M=Math.min(O.maxY,E+D)-A;if(!(j>0&&M>0))return{ok:!1,reason:`the object lies off the bed`};let N=Math.ceil(h/c);if(j*M/(s*s)*N>1342177280)return{ok:!1,reason:`the plate is too large for the support field`};let P=Math.ceil(j/s),F=Math.ceil(M/s),I=Math.ceil(j/Z),L=Math.ceil(M/Z),R=Math.min(Ae,e.limits.maxTextureDimension2D);if(I>R||L>R)return{ok:!1,reason:`the support grid (${I} x ${L}) is past this device's texture size`};let z=new Uint32Array(o+1),B=0;for(let e=0;e<o;e++){for(let t=d[e];t<d[e+1];t++)B+=Math.max(0,f[t+1]-f[t]-2)*3;z[e+1]=B}let V=new Float32Array(Math.max(6,B*2)),H=0;for(let e=0;e+1<f.length;e++){let t=f[e],n=f[e+1];for(let e=t+1;e+1<n;e++)V[H++]=p[t*2],V[H++]=p[t*2+1],V[H++]=p[e*2],V[H++]=p[e*2+1],V[H++]=p[e*2+2],V[H++]=p[e*2+3]}let ee={layerVertexStart:z,buffer:e.createBuffer({size:V.byteLength,usage:40})};e.queue.writeBuffer(ee.buffer,0,V);let te=He(Math.ceil((g+i.xyDistance)/s)+1),U=He(Math.ceil(i.xyDistance/Z)+1),W=34+32*te.length,G=W+64,ne=G+64*U.length,K=(e,t)=>34+e*te.length+t,re=(e,t)=>G+e*U.length+t,ie=e.createBuffer({size:ne*256,usage:72}),ae=/* @__PURE__ */ new ArrayBuffer(ne*256),oe=new Float32Array(ae),se=new Int32Array(ae),ce=Math.log(g/Oe),le=i.xyDistance,q=(e,{pixelMm:t,tile:n,step:r=0,first:a=0,tileOrigin:o=[0,0],sourceOrigin:s=[0,0],clearance:c=i.xyDistance,plate:u=[k,A,j,M]})=>{let d=e*256/4;oe.set([...u,t,c,g,ce],d),se.set([r,a,l,0,n[0],n[1],o[0],o[1],s[0],s[1]],d+8)},ue=[P,F];q(0,{pixelMm:s,tile:ue,clearance:le});let J=[],de=()=>{for(let e of J)e.destroy()};J.push(ee.buffer,ie);let Y=w({tileWidth:P,tileRows:F,uniforms:ie,jumpSteps:te.length,jumpSlotOf:K});J.push(Y);let X=Y.tileCount;for(let e=0;e<X;e++){let t=Y.tileOrigin((e+X-1)%X);q(2+e,{pixelMm:s,tile:ue,tileOrigin:Y.tileOrigin(e),sourceOrigin:t,clearance:le}),te.forEach((t,n)=>q(K(e,n),{pixelMm:s,tile:ue,tileOrigin:Y.tileOrigin(e),step:t}))}q(1,{pixelMm:s,tile:ue,first:1,clearance:le}),e.queue.writeBuffer(ie,0,ae);let fe=(e,n=1)=>{let r=[];for(let i=e-t.zDistanceBottomLayers;i<e+n+t.zDistanceTopLayers;i++)i>=0&&i<o&&r.push(i);return r},pe=[0,1].map(()=>e.createTexture({size:Y.size,format:`r32float`,usage:20})),me=e.createTexture({size:Y.size,format:`r8unorm`,usage:20});J.push(...pe,me);let _e=pe.map(e=>e.createView()),ve=me.createView(),ye=[0,1].flatMap(t=>[0,1].map(n=>e.createBindGroup({layout:u,entries:[Y.slotBinding,{binding:1,resource:Y.seedViews[t]},{binding:2,resource:_e[n]}]}))),be=[],xe=0,Se=0,Ce=[],we=async()=>{let e=await Ce.shift();Se+=e.bytes,be.push(e)},Te=()=>{for(let e of be)e.release();for(let e of Ce)e.then(e=>e.release());be.length=0,Ce.length=0};for(let t=0,r=0;t<N;t+=X,r++){if(n())return Te(),de(),{ok:!1,reason:`canceled`};Ce.length===4&&await we();let r=Math.min(N,t+X),i=e.createCommandEncoder(),a=[];for(let e=t;e<r;e++)a.push({layers:fe(e*c,c),rect:[...Y.tileOrigin(e-t),P,F],fillSlot:0});let o=Y.flood(i,ee,a);xe+=1+te.length;for(let e=t;e<r;e++){let n=e-t,r=e&1,[a,s]=Y.tileOrigin(n),c=2+n;e===0&&(c=1);let l=i.beginRenderPass({colorAttachments:[_e[r],ve].map(e=>({view:e,loadOp:`load`,storeOp:`store`}))});l.setScissorRect(a,s,P,F),l.setPipeline(_),l.setBindGroup(0,ye[o*2+(1-r)],[c*256]),l.draw(3),l.end(),xe++}let s=Y.tileOrigin(r-t-1)[1]+F,l=C.encode(i,ve,Y.size[0],s);e.queue.submit([i.finish()]),Ce.push(l.submitted())}for(;Ce.length;)await we();let ke=performance.now()-r,Me=performance.now(),Ne=/* @__PURE__ */ new Float32Array(256);Ne[1]=.001;for(let e=2;e<256;e++)Ne[e]=Oe*Math.exp((e-2)/253*ce);let Pe=new Uint32Array(X),Fe=new Uint32Array(X);for(let e=0;e<X;e++)[Pe[e],Fe[e]]=Y.tileOrigin(e);let Q=ge({tips:a,layerCount:h,settings:i,bed:O,grid:{originX:k,originY:A,pixel:s,movePixels:l,layersPerStep:c},reachAt:(e,t,n)=>{let r=Math.floor((t-k)/s),i=Math.floor((n-A)/s);if(r<0||i<0||r>=P||i>=F)return 0;let a=Math.floor(e/X),o=e-a*X;return Ne[Ve(be[a],Pe[o]+r,Fe[o]+i)]}});Te();let Ie=performance.now()-Me,Le=performance.now(),Re=w({tileWidth:R,tileRows:R,uniforms:ie,jumpSteps:U.length,jumpSlotOf:re}),ze=e.createTexture({size:Re.size,format:`r8unorm`,usage:20}),Be=Math.ceil(Re.size[0]/32),Ue=Math.ceil(Be*4/256)*256,We=e.createTexture({size:[Be,Re.size[1]],format:`r32uint`,usage:17}),Ge=e.createBuffer({size:Math.max(32,Q.sections.byteLength),usage:40});e.queue.writeBuffer(Ge,0,Q.sections),J.push(Re,ze,We,Ge);let Ke=ze.createView(),qe=We.createView(),Je=e.createBindGroup({layout:x,entries:[{binding:0,resource:Ke}]}),$=e=>{let t=1/0,n=1/0,r=-1/0,i=-1/0;for(let a=Q.layerStart[e];a<Q.layerStart[e+1];a++){let e=a*8,o=Q.sections[e+4]*Q.sections[e+5]+Q.sections[e+6];t=Math.min(t,Q.sections[e]-o),r=Math.max(r,Q.sections[e]+o),n=Math.min(n,Q.sections[e+1]-o),i=Math.max(i,Q.sections[e+1]+o)}let a=Math.max(0,Math.floor((t-k)/Z)-1),o=Math.max(0,Math.floor((n-A)/Z)-1),s=Math.min(I,Math.ceil((r-k)/Z)+1),c=Math.min(L,Math.ceil((i-A)/Z)+1);return{x:a,y:o,width:s-a,rows:c-o}},Ye=Math.ceil(i.xyDistance/Z)+2,Xe=e=>{let t=Math.max(0,e.x-Ye),n=Math.max(0,e.y-Ye);return{x:t,y:n,width:Math.min(I,e.x+e.width+Ye)-t,rows:Math.min(L,e.y+e.rows+Ye)-n}},Ze=new Uint32Array(o+1),Qe=[0],$e=[],et=Array(h).fill(null),tt=0,nt=0,rt=0,it=[];for(let e=0;e<h;e++){if(Q.layerStart[e+1]===Q.layerStart[e])continue;let t=$(e);t.width>0&&t.rows>0&&it.push({layer:e,rect:t,window:Xe(t)})}let at=[],ot=async()=>{let{buffer:e,pending:t,mapped:n}=at.shift();await n;let r=new Uint32Array(e.getMappedRange());for(let e of t){let t=performance.now(),n=Ee(r,Ue/4,e.origin[0],e.origin[1],e.rect.width,e.rect.rows);tt+=n.solidPixels,et[e.layer]=n.rings.map(t=>{let n=De(t,1);for(let t=0;t<n.length;t+=2)n[t]=k+(e.rect.x+n[t])*Z,n[t+1]=A+(e.rect.y+n[t+1])*Z;return n}),rt+=performance.now()-t}e.unmap(),e.destroy()},st=0;for(let t=0;t<it.length;){if(n())return de(),{ok:!1,reason:`canceled`};at.length===4&&await ot();let r=[],i=0,a=0,o=0;for(;t<it.length&&r.length<64;){let{window:e}=it[t];if(i+e.width>Re.size[0]&&(i=0,a+=o,o=0),a+e.rows>Re.size[1])break;r.push({...it[t],at:[i,a]}),i+=e.width,o=Math.max(o,e.rows),t++}st++;let s=e.createCommandEncoder(),c=r.map(({layer:e,window:t,at:n},r)=>{let i=[n[0],n[1],t.width,t.rows],a=[k+t.x*Z,A+t.y*Z,t.width*Z,t.rows*Z];return q(W+r,{pixelMm:Z,tile:[t.width,t.rows],tileOrigin:n,plate:a}),U.forEach((e,i)=>q(re(r,i),{pixelMm:Z,tile:[t.width,t.rows],tileOrigin:n,step:e,plate:a})),{layers:fe(e),rect:i,fillSlot:W+r}});e.queue.writeBuffer(ie,W*256,ae,W*256,(ne-W)*256);let l=Re.flood(s,ee,c),u=s.beginRenderPass({colorAttachments:[{view:Ke,loadOp:`clear`,storeOp:`store`}]});u.setPipeline(y),u.setVertexBuffer(0,Ge);let d=[];r.forEach(({layer:e,rect:t,window:n,at:r},i)=>{let a=r[0]+t.x-n.x,o=r[1]+t.y-n.y;u.setBindGroup(0,Re.sampledGroups[l],[(W+i)*256]),u.setViewport(...c[i].rect,0,1),u.setScissorRect(a,o,t.width,t.rows),u.draw(6,Q.layerStart[e+1]-Q.layerStart[e],0,Q.layerStart[e]),d.push({layer:e,rect:t,origin:[a,o]})}),u.end();let f=a+o,p=s.beginRenderPass({colorAttachments:[{view:qe,loadOp:`load`,storeOp:`store`}]});p.setPipeline(S),p.setBindGroup(0,Je),p.setScissorRect(0,0,Be,f),p.draw(3),p.end(),xe+=3+U.length;let m=e.createBuffer({size:Ue*f,usage:9});s.copyTextureToBuffer({texture:We},{buffer:m,bytesPerRow:Ue},[Be,f]),nt+=Ue*f,e.queue.submit([s.finish()]),at.push({buffer:m,pending:d,mapped:m.mapAsync(1)})}for(;at.length;)await ot();for(let e=0;e<o;e++){for(let t of et[e]??[])if(!(t.length<6)){for(let e of t)$e.push(e);Qe.push($e.length/2)}Ze[e+1]=Qe.length-1}de();let ct=performance.now()-Le;return{ok:!0,layerRingStart:Ze,ringStart:Uint32Array.from(Qe),points:Float32Array.from($e),stats:{...Q.stats,layers:h,fieldPixelMm:s,layersPerStep:c,fieldGrid:[P,F],drawGrid:[I,L],passes:xe,drawBatches:st,fieldMs:ke,routeMs:Ie,drawMs:ct,traceMs:rt,totalMs:performance.now()-r,supportAreaMm2:tt*Z*Z,readMb:nt/1048576,fieldReadMb:Se/1048576,rings:Qe.length-1,vertices:$e.length/2}}}}}const We=e=>typeof e?.support_phase_mode==`function`;function Ge(e){let t=JSON.parse(e);return!!t.enable_support&&t.support_style===`tree`&&(t.tree_style??`organic`)===`organic`&&!(Number(t.raft_layers)>0)}const Ke=e=>({...e,outlines:{layerRingStart:Uint32Array.from(e.outlines.layerRingStart),ringStart:Uint32Array.from(e.outlines.ringStart),points:Float32Array.from(e.outlines.points)},layerZ:Float64Array.from(e.layerZ),tips:Float32Array.from(e.tips)});async function qe({kernel:e,supportGpu:t,unavailableReason:n=()=>null,stl:r,paramsText:i,onProgress:a,canceled:o=()=>!1}){let s=performance.now();e.support_phase_mode(1);let c;try{c=e.slice(r,i,a)}catch(t){throw e.support_phase_mode(0),t}if(!c?.supportCaptured)return e.support_phase_mode(0),c;let l=performance.now()-s,u=t=>{let n;try{n=e.slice(r,i,a)}finally{e.support_phase_mode(0)}return n?.stats&&Object.assign(n.stats,t),n},d;try{let r=await t;d=r?await r.run(Ke(e.support_phase_request()),{canceled:o}):{ok:!1,reason:n()??`no WebGPU device`}}catch(e){d={ok:!1,reason:String(e?.message??e)}}return o()?(e.support_phase_mode(0),{error:`canceled`}):d.ok?(e.support_phase_inject(d.layerRingStart,d.ringStart,d.points),u({support_engine:`gpu`,support_capture_ms:l,support_gpu:d.stats})):(e.support_phase_mode(3),u({support_engine:`cpu`,support_engine_reason:d.reason}))}const Je=/* @__PURE__ */ new Set([`smart`,`bucket`,`triangle`]);Object.freeze({width:200,depth:200}),Object.freeze([`#6aa0dc`,`#e08a2b`,`#e0473b`,`#3bb0e0`,`#7ad14a`,`#b06ad1`,`#d1c34a`,`#4ad1a8`,`#d16a9a`,`#6a7ad1`,`#8fd16a`,`#d18f6a`,`#6ad1d1`,`#c74ad1`,`#a8a8a8`,`#4a6ad1`]);const $=Object.freeze({TRAVEL:0,WALL:1,SPARSE:2,SOLID:3,SKIRT:4,SUPPORT:5,RAFT:6,GAP:7,THIN:8,BRIDGE:9,IRONING:10,PRIME:11}),Ye=(e,t)=>e+(t<<4),Xe=`;_GP_FIRST_LINE_M73_PLACEHOLDER`,Ze=`@PRINT_TIME_SEC@`,Qe=`@USED_FILAMENT_LENGTH@`,$e=e=>Math.floor((Math.max(0,e)+.5)/60),et=(e,t)=>`M73 P${e} R${t}`;function tt(e,t){let n=String(e??``),r=Number(t?.time_estimate)||0;if(n.includes(Ze)&&(n=n.split(Ze).join(r.toFixed(2))),n.includes(Qe)&&(n=n.split(Qe).join(((Number(t?.filament_mm)||0)/1e3).toFixed(2))),!n.includes(Xe))return n;let i=[];Array.isArray(t?.layer_times)&&(i=t.layer_times);let a=n.split(`
`),o=[],s=0,c=0,l=``;for(let e of a){if(e===Xe){l=et(0,$e(r)),o.push(l);continue}if(e===`;_GP_LAST_LINE_M73_PLACEHOLDER`){o.push(et(100,0));continue}if(o.push(e),!e.startsWith(`; LAYER `))continue;let t=0;r>0&&(t=Math.min(100,Math.floor(100*c/r)));let n=et(t,$e(r-c));n!==l&&(o.push(n),l=n),c+=Number(i[s])||0,s+=1}return o.join(`
`)}const nt=Object.freeze({width:200,depth:200});function rt(e){return{x:e?.bed_origin_x??0,y:e?.bed_origin_y??0}}function it(e){let t=rt(e);return{x:t.x+(e?.bed_width??nt.width)/2,y:t.y+(e?.bed_depth??nt.depth)/2}}function at(e){return{...e,gcode:tt(e.gcode,e.stats)}}function ot(e){return!e.sla&&!!e.layers?.length&&!!e.gcode}function st(e,t){let n=t;typeof t==`string`&&(n=JSON.parse(t));let r=gt(e.gcode,{center:it(n),filamentDiameter:n.filament_diameter,layerHeight:n.layer_height});if(!r.layers.length)return e;let{layers:i,path_segments:a,filament_mm:o,filament_mm_by_tool:s}=r.stats;return{...e,layers:r.layers,stats:{...e.stats,layers:i,path_segments:a,filament_mm:o,filament_mm_by_tool:s}}}function ct(e,t){let n=at(e);return!t||!ot(n)?n:st(n,t)}const lt=1e-6,ut=/^(filament|extruder)_colour\s*=\s*(.*)$/i,dt=e=>e.split(/[;,]/).map(e=>{let t=/^"?#?([0-9a-f]{6})(?:[0-9a-f]{2})?"?$/i.exec(e.trim());return t?`#`+t[1].toUpperCase():null}),ft={"outer wall":$.WALL,"external perimeter":$.WALL,"inner wall":$.WALL,perimeter:$.WALL,"internal perimeter":$.WALL,"overhang wall":$.WALL,"overhang perimeter":$.WALL,"sparse infill":$.SPARSE,"internal infill":$.SPARSE,"solid infill":$.SOLID,"internal solid infill":$.SOLID,"top solid infill":$.SOLID,"top surface":$.SOLID,"bottom surface":$.SOLID,skirt:$.SKIRT,brim:$.SKIRT,"skirt/brim":$.SKIRT,support:$.SUPPORT,"support material":$.SUPPORT,"support material interface":$.SUPPORT,"support interface":$.SUPPORT,"support transition":$.SUPPORT,raft:$.RAFT,"gap fill":$.GAP,"gap infill":$.GAP,"thin wall":$.THIN,bridge:$.BRIDGE,"bridge infill":$.BRIDGE,"internal bridge":$.BRIDGE,"internal bridge infill":$.BRIDGE,ironing:$.IRONING,"prime tower":$.PRIME,"wipe tower":$.PRIME,custom:$.WALL,"wall-outer":$.WALL,"wall-inner":$.WALL,fill:$.SPARSE,skin:$.SOLID,"support-interface":$.SUPPORT,"prime-tower":$.PRIME},pt=[[`skirt/brim`,$.SKIRT],[`skirt`,$.SKIRT],[`walls`,$.WALL],[`thin-wall`,$.THIN],[`gap-fill`,$.GAP],[`bridge`,$.BRIDGE],[`ironing`,$.IRONING],[`support`,$.SUPPORT],[`prime tower`,$.PRIME],[`wipe_tower_real`,$.PRIME]],mt=(e,t)=>e===t||t.length<e.length&&` (:/`.includes(e[t.length])&&e.startsWith(t),ht={1:$.WALL,2:$.WALL,3:$.WALL,4:$.SPARSE,5:$.SOLID,6:$.SOLID,7:$.SOLID,8:$.IRONING,9:$.BRIDGE,10:$.BRIDGE,11:$.GAP,12:$.SKIRT,13:$.SKIRT,14:$.SUPPORT,15:$.SUPPORT,16:$.SUPPORT,17:$.PRIME};function gt(e,{center:t={x:0,y:0},filamentDiameter:n,layerHeight:r}={}){let i=xt(e,{filamentDiameter:n,defaultLayerHeight:r});for(let e of i.layers){let n=e.paths;for(let e=0;e+8<=n.length;e+=8)n[e]-=t.x,n[e+1]-=t.y,n[e+4]-=t.x,n[e+5]-=t.y}return i}const _t=e=>e===32||e>=9&&e<=13,vt=Array.from({length:16},(e,t)=>10**t),yt={G2:2,G3:3};function bt(e){let t=[],n=-1;for(let r=0;r<e.length;r++){let i=e.charCodeAt(r);if(i>127)return e.split(/\s+/);let a=_t(i);a&&n>=0&&(t.push(e.slice(n,r)),n=-1),!a&&n<0&&(n=r)}return n>=0&&t.push(e.slice(n)),t}function xt(e,t={}){let n=Math.PI/4*(t.filamentDiameter>0?t.filamentDiameter:1.75)**2,r=t.defaultLayerHeight>0?t.defaultLayerHeight:.2,i=0,a=0,o=0,s=0,c=!0,l=!0,u=0,d=$.WALL,f=0,p=null,m=[],h=!1,g=!0,_=NaN,v=0,y=0,b=0,x=/* @__PURE__ */ new Set([0]),S=[],C=[],w=[],T=!1,E=()=>{d=$.WALL,f=0},D=(e,t=!1)=>{p={z:e,p:/* @__PURE__ */ new Float32Array(2048),w:/* @__PURE__ */ new Float32Array(256),segments:0},m.push(p),g=!1,_=NaN,(t||!T)&&E()},O=()=>m.length>1?m[m.length-2].z:0,k=(e,t,n,r,i,a,o,s)=>{if(p.segments===p.w.length){let e=new Float32Array(p.p.length*2),t=new Float32Array(p.w.length*2);e.set(p.p),t.set(p.w),p.p=e,p.w=t}let c=p.segments*8,l=p.p;l[c]=e,l[c+1]=t,l[c+2]=n,l[c+3]=o,l[c+4]=r,l[c+5]=i,l[c+6]=a,l[c+7]=o,p.w[p.segments]=s,p.segments++},A=(e,t,i,a,o,s,c)=>{let l=Math.hypot(a-e,o-t,s-i);if(!(l<lt)){if(c>lt){b+=c,S[u]=(S[u]??0)+c,g&&Number.isNaN(_)?D(s):g?D(_):!h&&s>p.z+.001&&D(s);let m=Math.max(.02,p.z-O()||r),y=f;f>0||(y=c*n/(l*m)+m*(1-Math.PI/4)),k(e,t,i,a,o,s,Ye(d,u),Math.min(3,Math.max(.05,y))),v++}else p&&(k(e,t,i,a,o,s,Ye($.TRAVEL,u),0),y++)}},j=(e,t,n,r,u,d,f)=>{let p=i,m=a,h=o,g=0;if(Number.isNaN(t)||(p=t,c||(p=i+t)),Number.isNaN(n)||(m=n,c||(m=a+n)),Number.isNaN(r)||(h=r,c||(h=o+r)),Number.isNaN(u)||(g=u,l&&(g=u-s)),e){let t=i+d,n=a+f,r=Math.hypot(i-t,a-n),s=Math.atan2(a-n,i-t),c=Math.atan2(m-n,p-t),l=e===3;l&&c<=s+lt&&(c+=2*Math.PI),!l&&c>=s-lt&&(c-=2*Math.PI);let u=Math.max(1,Math.min(360,Math.ceil(Math.abs(c-s)*r/.3))),_=i,v=a,y=o;for(let e=1;e<=u;e++){let i=s+(c-s)*e/u,a=t+r*Math.cos(i),l=n+r*Math.sin(i);e===u&&(a=p,l=m);let d=o+(h-o)*e/u;A(_,v,y,a,l,d,g/u),_=a,v=l,y=d}}else A(i,a,o,p,m,h,g);i=p,a=m,o=h,!Number.isNaN(u)&&l?s=u:Number.isNaN(u)||(s+=u)},M=(t,n)=>{let r=NaN,i=NaN,a=NaN,o=NaN,s=0,c=0,l=t+3;for(;l<n;){let t=e.charCodeAt(l);if(_t(t)){l++;continue}if(t===59)break;let u=t|32;if(u<97||u>122)return!1;l++;let d=!1;l<n&&(t=e.charCodeAt(l),t===45?(d=!0,l++):t===43&&l++);let f=0,p=0,m=0,h=!1;for(;l<n;l++)if(t=e.charCodeAt(l),t>=48&&t<=57)f=f*10+(t-48),p++,h&&m++;else if(t===46&&!h)h=!0;else break;if(l<n&&!_t(t)&&t!==59||p>15)return!1;if(p===0)continue;let g=f/vt[m];d&&(g=-g),u===120?r=g:u===121?i=g:u===122?a=g:u===101?o=g:u===105?s=g:u===106&&(c=g)}let u=e.charCodeAt(t+1)-48,d=0;return u>=2&&(d=u),j(d,r,i,a,o,s,c),!0},N=e.length,P=0;for(;P<=N;){let t=e.indexOf(`
`,P);t<0&&(t=N);let n=P;if(P=t+1,t-n>3&&e.charCodeAt(n)===71&&e.charCodeAt(n+2)===32){let r=e.charCodeAt(n+1)-48;if(r>=0&&r<=3&&M(n,t))continue}let r=e.slice(n,t),p=r.indexOf(`;`),m=(p<0?r:r.slice(0,p)).trim(),_=p<0?``:r.slice(p+1).trim();if(_&&!m){let e=_.toLowerCase(),t=ut.exec(_);if(t){t[1].toLowerCase()===`filament`?C=dt(t[2]):w=dt(t[2]);continue}if(e.startsWith(`type:`)){d=ft[e.slice(5).trim()]??$.WALL,T=!0;continue}if(e.startsWith(`feature:`)){d=ft[e.slice(8).trim()]??$.WALL,T=!0;continue}if(e.startsWith(`_extrusion_role:`)){d=ht[parseInt(e.slice(16),10)]??$.WALL,T=!0;continue}if(e.startsWith(`width:`)||e.startsWith(`line_width:`)){let t=parseFloat(e.slice(e.indexOf(`:`)+1));f=0,t>0&&(f=t);continue}if(e.startsWith(`layer_change`)||e.startsWith(`change_layer`)||e.startsWith(`layer:`)){h=!0,g=!0,E();continue}if(e.startsWith(`z:`)||e.startsWith(`z_height:`)){let t=parseFloat(e.slice(e.indexOf(`:`)+1));g&&t>0&&(h=!0,D(t));continue}let n=/^layer \d+ z([-\d.]+)/.exec(e);if(n){h=!0,D(parseFloat(n[1]),!0);continue}let r=pt.find(([t])=>mt(e,t));r&&(d=r[1]);continue}if(!m)continue;let v=bt(m),y=v[0].toUpperCase();if(y===`G90`)c=!0;else if(y===`G91`)c=!1;else if(y===`M82`)l=!0;else if(y===`M83`)l=!1;else if(/^T\d+$/.test(y)){let e=parseInt(y.slice(1),10);e<=254&&(u=e,x.add(u))}else if(y===`G92`||y===`G0`||y===`G1`||y===`G2`||y===`G3`){let e=NaN,t=NaN,n=NaN,r=NaN,c=0,l=0;for(let i=1;i<v.length;i++){let a=v[i][0],o=parseFloat(v[i].slice(1));Number.isNaN(o)||(a===`X`||a===`x`?e=o:a===`Y`||a===`y`?t=o:a===`Z`||a===`z`?n=o:a===`E`||a===`e`?r=o:a===`I`||a===`i`?c=o:(a===`J`||a===`j`)&&(l=o))}if(y===`G92`){Number.isNaN(e)||(i=e),Number.isNaN(t)||(a=t),Number.isNaN(n)||(o=n),Number.isNaN(r)||(s=r);continue}j(yt[y]??0,e,t,n,r,c,l)}}let F=Math.max(C.length,w.length),I=Array.from({length:F},(e,t)=>w[t]||C[t]||null),L=Array.from({length:Math.max(...x)+1},(e,t)=>S[t]||0);return{layers:m.map(e=>({z:e.z,paths:e.p.slice(0,e.segments*8),widths:e.w.slice(0,e.segments)})),stats:{layers:m.length,path_segments:v,travel_segments:y,filament_mm:b,tools:[...x].sort((e,t)=>e-t),filament_mm_by_tool:L,...I.some(Boolean)&&{colors:I}}}}const St={"slicer_core.wasm":5876528,"slicer_core.mt.wasm":6118191},Ct=e=>typeof e==`string`?e:JSON.stringify(e??{});let wt=!1;const Tt=(e,...t)=>{wt||console[e](...t)};let Et=null;const Dt=async(e,t)=>{if(e.protocol!==`file:`&&typeof fetch==`function`&&WebAssembly.compileStreaming)try{let n=performance.now(),r=await fetch(e);if(!r.ok||!r.body)return;let i=0,a=-1,o=0,s=r.body.pipeThrough(new TransformStream({transform(e,n){o||=performance.now(),i+=e.length;let r=Math.min(100,Math.floor(i*100/t));r!==a&&(a=r,self.postMessage({type:`kernelLoad`,loaded:Math.min(i,t),total:t})),n.enqueue(e)}})),c=await WebAssembly.compileStreaming(new Response(s,{headers:{"Content-Type":`application/wasm`}}));return Tt(`info`,`[slicer.worker] wasm ${i} bytes: first byte ${(o-n).toFixed(3)}ms, downloaded and compiled ${(performance.now()-n).toFixed(3)}ms`),c}catch(e){Tt(`warn`,`[slicer.worker] wasm prefetch failed, the glue loads it:`,e);return}},Ot=async(e,t)=>{if(!t)return e();let n,r=new Promise((e,t)=>{n=t});return Promise.race([e({instantiateWasm:(e,r)=>(WebAssembly.instantiate(t,e).then(e=>r(e,t),n),{})}),r])},kt=async()=>{if(typeof crossOriginIsolated<`u`&&crossOriginIsolated)try{let e=await Dt(new URL(`/assets/slicer_core.mt-BoVnUSVz.wasm`,``+import.meta.url),St[`slicer_core.mt.wasm`]),t=await Ot((await import(`./slicer_core.mt-lpOLHJNh.js`)).default,e);return Tt(`info`,`[slicer.worker] core: mt (threads)`),Et=`mt`,t}catch(e){Tt(`warn`,`[slicer.worker] mt load failed — falling back to st:`,e)}let e=await Dt(new URL(`/assets/slicer_core-D1J_wwO7.wasm`,``+import.meta.url),St[`slicer_core.wasm`]),t=await Ot((await import(`./slicer_core-1iaJmBsK.js`)).default,e);return Tt(`info`,`[slicer.worker] core: st`),Et=`st`,t};let At=null,jt=null,Mt=null,Nt=null,Pt=null,Ft=!1;const It=()=>{jt=null,Mt=null,Nt=null},Lt=e=>(Tt(`warn`,`[slicer.worker] GPU unavailable:`,e),Pt=`no WebGPU device: ${e?.message??e}`,null),Rt=()=>(jt??=se(self.navigator?.gpu).then(({device:e,reason:t})=>e?(e.lost.then(It),e):(Pt=t,Ft=!0,null)).catch(Lt),jt),zt=()=>(Mt??=Rt().then(e=>e&&ce(e)).catch(Lt),Mt),Bt=()=>(Nt??=Rt().then(e=>e&&Ue(e)).catch(Lt),Nt),Vt=(e,t)=>e.set_thread_limit?.(Number(t.threads)||0),Ht=async(e,t,n)=>{Vt(e,t);let r=new Uint8Array(t.stl),i=Ct(t.params);if(!t.gpu)return e.slice(r,i,n);let a=t=>{let a=e.slice(r,i,n);return a?.stats&&(a.stats.contour_engine=`cpu`,a.stats.contour_engine_reason=t),a};if(!le(e))return a(`this kernel build has no contour phase`);let o=()=>{let t=e.cancel_flag_view?.();return!!t&&t[0]!==0};if(!Ft&&self.navigator?.gpu&&We(e)&&Ge(i))return qe({kernel:e,supportGpu:Bt(),unavailableReason:()=>Pt,stl:r,paramsText:i,onProgress:n,canceled:o});let s=await zt();return s?ue({kernel:e,contourGpu:s,stl:r,paramsText:i,onProgress:n,canceled:o,meshRoute:Et===`st`}):a(Pt)},Ut=(e,t,n,r,i)=>{let a=e;if(e?.stats?.streamed&&(a={...e,layers:t,gcode:n.join(``)}),typeof a?.gcode!=`string`||!a.stats)return e;if(!i)return{...ct(a,Ct(r)),exportedPreview:!0};let o=at(a);return{...o,exportedPreview:!0,previewPending:ot(o)}},Wt=e=>{let t=/* @__PURE__ */ new Set;for(let n of e??[])n.paths?.buffer?.byteLength&&t.add(n.paths.buffer),n.widths?.buffer?.byteLength&&t.add(n.widths.buffer);return[...t]},Gt=e=>Number.isInteger(e)&&e>=1&&e<=16,Kt=/* @__PURE__ */ new Float32Array,qt=e=>{for(let t of e)if(!Gt(t))throw Error(`paint state must be an integer 1..16 (got ${JSON.stringify(t)})`);return e},Jt=(e,t)=>Array.isArray(e.states)?qt(e.states):t===null?null:[t],Yt=e=>e.state===void 0||e.state===null?null:(qt([e.state]),e.state),Xt=e=>+(e.cursor===`circle`),Zt=e=>Number.isFinite(e.px)&&Number.isFinite(e.py)&&Number.isFinite(e.pz),Qt={smart:0,bucket:1,triangle:2},$t=e=>Number.isFinite(e.angle)?e.angle:30,en=(e,t,n)=>{let r=$t(t);if(t.tool===`smart`){n===null?e.selector_seed_fill_erase(t.facet,t.hx,t.hy,t.hz,r):e.selector_seed_fill(t.facet,t.hx,t.hy,t.hz,r,n);return}let i=t.tool===`bucket`,a=-1;i&&(a=r),n===null?e.selector_bucket_fill_erase(t.facet,t.hx,t.hy,t.hz,a,i):e.selector_bucket_fill(t.facet,t.hx,t.hy,t.hz,a,i,n)},tn=(e,t,n)=>{let r={type:`painted`,enf:e.selector_painted_count(!0),blk:e.selector_painted_count(!1)},i=Jt(t,n);return i&&(r.counts=Object.fromEntries(i.map(t=>[t,e.selector_painted_count_state(t)]))),r};let nn=Promise.resolve();self.onmessage=e=>(nn=nn.then(()=>rn(e)).catch(e=>Tt(`warn`,`[slicer.worker] message failed:`,e)),nn);const rn=async e=>{let t=e.data,n=(e,n)=>{t?.requestId===void 0?self.postMessage(e,n):self.postMessage({...e,requestId:t.requestId},n)};t.quiet!==void 0&&(wt=!!t.quiet);try{if(t.cmd===`exportPaint`&&!At){n({type:`paintExport`,supported:!1,facets:[],hex:``});return}if(t.cmd===`slaJob`){let e=_(t.job);At||=kt();let r=await At;Vt(r,t);let i=(e,t)=>n({type:`progress`,done:e,total:t});if(r.slice_sla_job){r.set_layer_sink((e,t,r,i,a)=>{let o=[];i?.buffer&&o.push(i.buffer),a?.buffer&&o.push(a.buffer),n({type:`layer`,z:e,idx:t,gcode:``,paths:i,widths:a},o)});let t,a=performance.now();try{t=r.slice_sla_job(e,i)}finally{r.clear_layer_sink()}if(t?.error){n({type:`error`,error:String(t.error)});return}n({type:`done`,result:w(t,performance.now()-a)});return}n({type:`error`,code:`SLA_UNSUPPORTED_OBJECT_AWARE`,error:`Object-aware SLA slicing requires WASM kernel support`});return}if(t.cmd===`sla`){let e=Ct(t.params);At||=kt();let r=await At;Vt(r,t);let i=(e,t)=>n({type:`progress`,done:e,total:t});if(r.slice_sla){r.set_layer_sink((e,t,r,i,a)=>{let o=[];i&&i.buffer&&o.push(i.buffer),a&&a.buffer&&o.push(a.buffer),n({type:`layer`,z:e,idx:t,gcode:``,paths:i,widths:a},o)});let a,o=performance.now();try{a=r.slice_sla(new Uint8Array(t.stl),e,i)}finally{r.clear_layer_sink()}if(a&&a.error){n({type:`error`,error:String(a.error)});return}n({type:`done`,result:w(a,performance.now()-o)});return}let{sliceSla:a}=await import(`./sla_core-DV6s80Fq.js`),o=JSON.parse(e);v(o);let s=performance.now(),c=a(new Uint8Array(t.stl),o,{onProgress:i,onLayer:e=>{let t=[];e.paths?.buffer&&t.push(e.paths.buffer),e.widths?.buffer&&t.push(e.widths.buffer),n({type:`layer`,z:e.z,idx:e.idx,gcode:``,paths:e.paths,widths:e.widths},t)}});if(c&&c.error){n({type:`error`,error:String(c.error)});return}n({type:`done`,result:w(c,performance.now()-s)});return}At||=kt();let e=await At;if(t.cmd===`warmup`){n({type:`warm`,kernel:Et});return}if(t.cmd===`readback`){let e=st({gcode:t.gcode,stats:t.stats},Ct(t.params));n({type:`readback`,layers:e.layers??null,stats:e.stats},Wt(e.layers));return}if(t.cmd===`prepare`){let r=!1;t.keepPaint?r=e.selector_reprepare(new Uint8Array(t.stl)):e.selector_prepare(new Uint8Array(t.stl)),n({type:`prepared`,facets:e.selector_facet_count(),kept:r});return}if(t.cmd===`paint`){let r=Yt(t);if(Je.has(t.tool)){if(r===null)throw Error(`a '${t.tool}' fill needs an explicit integer state`);en(e,t,r)}else r===null?e.selector_paint(t.facet,t.hx,t.hy,t.hz,t.cx,t.cy,t.cz,t.radius,t.enforcer):Zt(t)&&e.selector_paint_stroke?e.selector_paint_stroke(t.facet,t.px,t.py,t.pz,t.hx,t.hy,t.hz,t.cx,t.cy,t.cz,t.radius,r,Xt(t)):e.selector_paint_shape(t.facet,t.hx,t.hy,t.hz,t.cx,t.cy,t.cz,t.radius,r,Xt(t));n(tn(e,t,r));return}if(t.cmd===`erase`){Je.has(t.tool)?en(e,t,null):Zt(t)&&e.selector_erase_stroke?e.selector_erase_stroke(t.facet,t.px,t.py,t.pz,t.hx,t.hy,t.hz,t.cx,t.cy,t.cz,t.radius,Xt(t)):e.selector_erase_shape?e.selector_erase_shape(t.facet,t.hx,t.hy,t.hz,t.cx,t.cy,t.cz,t.radius,Xt(t)):e.selector_erase(t.facet,t.hx,t.hy,t.hz,t.cx,t.cy,t.cz,t.radius),n(tn(e,t,null));return}if(t.cmd===`importPaint`){let r=0;e.selector_import_paint&&(r=e.selector_import_paint(t.facets,t.hex??``));let i=tn(e,t,null);i.applied=r,n(i);return}if(t.cmd===`meshBoolean`){if(!e.mesh_boolean){n({type:`meshBoolean`,error:`MESH_BOOLEAN_UNAVAILABLE: this kernel has no mesh boolean`});return}let r=e.mesh_boolean(t.first,t.second,t.operation);n({type:`meshBoolean`,error:r.error,positions:r.positions});return}if(t.cmd===`exportPaint`){let t=null;e.selector_export_paint&&(t=e.selector_export_paint()),n({type:`paintExport`,supported:!!e.selector_export_paint,facets:t?.facets??[],hex:t?.hex??``});return}if(t.cmd===`clear`){e.selector_clear();let r={type:`painted`,enf:0,blk:0},i=Jt(t,null);i&&(r.counts=Object.fromEntries(i.map(e=>[e,0]))),n(r);return}if(t.cmd===`overlay`){let r=Jt(t,null),i=r&&!r.includes(1)&&!r.includes(2),a={type:`overlay`,enf:Kt,blk:Kt};i||(a.enf=e.selector_overlay(!0),a.blk=e.selector_overlay(!1)),r&&(a.overlays=Object.fromEntries(r.map(t=>[t,e.selector_overlay_state(t)]))),n(a,[a.enf,a.blk,...Object.values(a.overlays??{})].filter(e=>e?.buffer&&e.byteLength>0).map(e=>e.buffer));return}if(t.cmd===`fillPreview`){if(!e.selector_fill_preview){n({type:`fillPreview`,supported:!1,tris:Kt});return}if(t.clear){e.selector_fill_preview_clear(),n({type:`fillPreview`,supported:!0,tris:Kt});return}let r=Qt[t.tool]??Qt.smart,i=$t(t);r===Qt.triangle&&(i=-1);let a=e.selector_fill_preview(t.facet,t.hx,t.hy,t.hz,i,r),o=[];a?.buffer&&a.byteLength>0&&o.push(a.buffer),n({type:`fillPreview`,supported:!0,tris:a},o);return}if(t.cmd===`paintMode`){if(Number.isFinite(t.overhangDeg)&&e.selector_set_overhang_limit&&e.selector_set_overhang_limit(t.overhangDeg),e.selector_set_clip_plane){let n=t.clipPlane;n?e.selector_set_clip_plane(n[0],n[1],n[2],n[3],!0):t.clipPlane===null&&e.selector_set_clip_plane(0,0,1,0,!1)}n({type:`paintMode`,ok:!0});return}if(t.stall)return;if(!self.__supSabSent){self.__supSabSent=!0;try{let t=e.sup_progress_view&&e.sup_progress_view(),r=e.cancel_flag_view&&e.cancel_flag_view();t&&t.buffer instanceof SharedArrayBuffer&&n({type:`supsab`,buf:t.buffer,ptr:t.byteOffset,cancelPtr:r?.byteOffset??0})}catch{}}let r=(e,t)=>n({type:`progress`,done:e,total:t}),i=t.exportedPreview===!0,a=[],o=[];e.set_layer_sink((e,t,r,s,c)=>{if(i){a.push({z:e,paths:s,widths:c}),r&&o.push(r),n({type:`layer`,z:e,idx:t});return}let l=[];s&&s.buffer&&l.push(s.buffer),c&&c.buffer&&l.push(c.buffer),n({type:`layer`,z:e,idx:t,gcode:r,paths:s,widths:c},l)});let s,c=performance.now();try{s=await Ht(e,t,r)}finally{e.clear_layer_sink()}if(s&&s.error){n({type:`error`,error:String(s.error)});return}let l=w(b(s),performance.now()-c);if(i){let e=Ut(l,a,o,t.params,t.deferPreview===!0);n({type:`done`,result:e},Wt(e.layers));return}n({type:`done`,result:l})}catch(e){let t={type:`error`,error:String(e&&e.message||e)};e?.code&&(t.code=e.code),n(t)}};