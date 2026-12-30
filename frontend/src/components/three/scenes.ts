// Procedural low-poly 3D scenes for the decorative layer. This module is loaded on demand (see
// components/scene3d.tsx) only on devices that pass can3D(); nothing else imports three.js.
// Performance rules: no shadows, no textures or model downloads, capped pixel ratio, and the
// render loop runs only while the canvas is on screen and the tab is visible.
import {
  BoxGeometry,
  BufferGeometry,
  Color,
  ConeGeometry,
  CylinderGeometry,
  DirectionalLight,
  EdgesGeometry,
  Float32BufferAttribute,
  Group,
  HemisphereLight,
  IcosahedronGeometry,
  InstancedMesh,
  LineBasicMaterial,
  LineSegments,
  MathUtils,
  Matrix4,
  Mesh,
  MeshStandardMaterial,
  Object3D,
  PerspectiveCamera,
  Points,
  PointsMaterial,
  Raycaster,
  Scene,
  SphereGeometry,
  TorusGeometry,
  Vector2,
  Vector3,
  WebGLRenderer,
  type Material,
} from "three";

export type SceneKind = "login" | "cap" | "books" | "globe";

export type SceneOptions = {
  rtl: boolean;
  /** Called after the first frame, once the shaders are compiled. */
  onReady: () => void;
  /** Called when the device cannot keep a smooth frame rate or the GPU context is lost. */
  onFail: () => void;
};

// The interface palette (globals.css): ink, mineral teal, lime, paper and the course-cover tones.
const INK = 0x26353e;
const TEAL = 0x2b6e5b;
const LIME = 0xd5edb1;
const PAPER = 0xf3ecd9;
const GOLD = 0xe2b65c;
const BLUE = 0x3f6687;
const BROWN = 0x80583f;

function material(color: number, extra: Partial<MeshStandardMaterial> = {}) {
  return new MeshStandardMaterial({ color, roughness: 0.55, metalness: 0.05, flatShading: true, emissive: new Color(color), emissiveIntensity: 0, ...extra });
}

function mesh(geometry: BufferGeometry, mat: Material, x = 0, y = 0, z = 0) {
  const m = new Mesh(geometry, mat);
  m.position.set(x, y, z);
  return m;
}

/** A mortarboard with a swinging tassel. */
function cap(): Group {
  const g = new Group();
  const ink = material(INK);
  const gold = material(GOLD, { metalness: 0.35, roughness: 0.4 });
  g.add(mesh(new CylinderGeometry(0.6, 0.68, 0.5, 28), ink, 0, 0.04, 0));
  g.add(mesh(new CylinderGeometry(0.69, 0.69, 0.1, 28), material(LIME, { roughness: 0.7 }), 0, -0.18, 0));
  const board = mesh(new BoxGeometry(1.75, 0.09, 1.75), ink, 0, 0.33, 0);
  board.rotation.y = Math.PI / 4;
  g.add(board);
  g.add(mesh(new CylinderGeometry(0.09, 0.09, 0.06, 14), gold, 0, 0.4, 0));
  const cord = mesh(new CylinderGeometry(0.018, 0.018, 1.2, 6), gold, 0.6, 0.4, 0);
  cord.rotation.z = Math.PI / 2;
  g.add(cord);
  const pivot = new Group();
  pivot.position.set(1.2, 0.4, 0);
  pivot.add(mesh(new CylinderGeometry(0.018, 0.018, 0.55, 6), gold, 0, -0.27, 0));
  pivot.add(mesh(new ConeGeometry(0.09, 0.32, 10), gold, 0, -0.62, 0));
  g.add(pivot);
  g.userData.swing = pivot;
  return g;
}

/** One hardback: two covers, a spine and the page block. */
function book(w: number, h: number, d: number, color: number): Group {
  const g = new Group();
  const cover = material(color);
  const t = 0.045;
  g.add(mesh(new BoxGeometry(w, t, d), cover, 0, h / 2 - t / 2, 0));
  g.add(mesh(new BoxGeometry(w, t, d), cover, 0, -h / 2 + t / 2, 0));
  g.add(mesh(new BoxGeometry(t, h, d), cover, -w / 2 + t / 2, 0, 0));
  g.add(mesh(new BoxGeometry(w - 0.08, h - 2 * t, d - 0.06), material(PAPER, { roughness: 0.9 }), 0.02, 0, 0));
  return g;
}

/** A stack of three course books with a pencil on top. */
function books(): Group {
  const g = new Group();
  const a = book(1.6, 0.3, 1.12, TEAL);
  a.position.y = -0.42;
  const b = book(1.45, 0.26, 1.02, BLUE);
  b.position.set(0.05, -0.14, 0);
  b.rotation.y = 0.28;
  const c = book(1.5, 0.3, 1.08, BROWN);
  c.position.set(-0.04, 0.14, 0);
  c.rotation.y = -0.16;
  const pencil = new Group();
  pencil.add(mesh(new CylinderGeometry(0.05, 0.05, 1.05, 6), material(GOLD), 0, 0, 0));
  pencil.add(mesh(new ConeGeometry(0.05, 0.16, 6), material(PAPER), 0, 0.6, 0));
  pencil.add(mesh(new CylinderGeometry(0.052, 0.052, 0.1, 6), material(0xd98b7a), 0, -0.57, 0));
  pencil.rotation.set(0, 0.6, Math.PI / 2);
  pencil.position.set(0.05, 0.35, 0.18);
  g.add(a, b, c, pencil);
  return g;
}

/** A low-poly "knowledge network": faceted sphere, glowing nodes and orbiting rings. */
function globe(): Group {
  const g = new Group();
  const ico = new IcosahedronGeometry(1, 1);
  g.add(new Mesh(ico, material(TEAL, { roughness: 0.4, metalness: 0.15, transparent: true, opacity: 0.92 })));
  g.add(new LineSegments(new EdgesGeometry(ico), new LineBasicMaterial({ color: LIME, transparent: true, opacity: 0.55 })));
  // One node per unique vertex, drawn in a single instanced call.
  const seen = new Map<string, Vector3>();
  const pos = ico.getAttribute("position");
  for (let i = 0; i < pos.count; i++) {
    const v = new Vector3().fromBufferAttribute(pos, i);
    seen.set(`${v.x.toFixed(3)},${v.y.toFixed(3)},${v.z.toFixed(3)}`, v);
  }
  const nodes = new InstancedMesh(new SphereGeometry(0.05, 8, 6), material(LIME, { emissiveIntensity: 0.35 }), seen.size);
  let i = 0;
  for (const v of seen.values()) nodes.setMatrixAt(i++, new Matrix4().makeTranslation(v.x, v.y, v.z));
  g.add(nodes);
  const orbit = new Group();
  const ring = mesh(new TorusGeometry(1.45, 0.012, 6, 96), material(GOLD, { metalness: 0.4 }));
  ring.rotation.x = Math.PI / 2;
  orbit.add(ring, mesh(new SphereGeometry(0.08, 12, 8), material(GOLD, { emissiveIntensity: 0.3 }), 1.45, 0, 0));
  orbit.rotation.set(0.45, 0, 0.25);
  const orbit2 = new Group();
  const ring2 = mesh(new TorusGeometry(1.7, 0.008, 6, 96), material(LIME, { transparent: true, opacity: 0.6 }));
  ring2.rotation.x = Math.PI / 2;
  orbit2.add(ring2, mesh(new SphereGeometry(0.06, 12, 8), material(LIME, { emissiveIntensity: 0.4 }), -1.7, 0, 0));
  orbit2.rotation.set(-0.6, 0, -0.35);
  g.add(orbit, orbit2);
  g.userData.orbits = [orbit, orbit2];
  return g;
}

function particles(count: number, spread: Vector3): Points {
  const values: number[] = [];
  for (let i = 0; i < count; i++) values.push((Math.random() - 0.5) * spread.x, (Math.random() - 0.5) * spread.y, (Math.random() - 0.5) * spread.z);
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(values, 3));
  return new Points(geometry, new PointsMaterial({ color: LIME, size: 0.035, transparent: true, opacity: 0.55, depthWrite: false }));
}

type Hero = {
  object: Group;
  base: Vector3;
  phase: number;
  idleSpin: number;
  spin: number;
  scale: number;
  hover: number;
  tilt: number;
  materials: MeshStandardMaterial[];
};

const BUILDERS = { cap, books, globe } as const;

export function mountScene(canvas: HTMLCanvasElement, track: HTMLElement, kind: SceneKind, options: SceneOptions): () => void {
  const renderer = new WebGLRenderer({ canvas, alpha: true, antialias: window.devicePixelRatio < 2, powerPreference: "low-power", failIfMajorPerformanceCaveat: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, navigator.hardwareConcurrency > 4 ? 1.5 : 1.25));
  renderer.setClearColor(0x000000, 0);

  const scene = new Scene();
  const camera = new PerspectiveCamera(35, 1, 0.1, 50);
  camera.position.set(0, 0, kind === "login" ? 10 : 4.9);
  scene.add(new HemisphereLight(0xeaf6e4, 0x0b261f, 1.5));
  const key = new DirectionalLight(0xfff3dc, 2.6);
  key.position.set(-3, 4, 5);
  const rim = new DirectionalLight(0xcff5e0, 2);
  rim.position.set(4, -1, -3);
  scene.add(key, rim);

  const stage = new Group();
  scene.add(stage);
  const heroes: Hero[] = [];
  const addHero = (object: Group, scale: number, idleSpin: number) => {
    const found = new Set<MeshStandardMaterial>();
    object.traverse((child) => {
      const m = (child as Mesh).material;
      if (m instanceof MeshStandardMaterial) found.add(m);
    });
    const materials = [...found];
    for (const m of materials) m.userData.glow = m.emissiveIntensity;
    object.scale.setScalar(scale);
    stage.add(object);
    heroes.push({ object, base: new Vector3(), phase: Math.random() * Math.PI * 2, idleSpin, spin: 0, scale, hover: 0, tilt: 0, materials });
  };

  let dust: Points | null = null;
  if (kind === "login") {
    addHero(globe(), 1.25, 0.12);
    addHero(cap(), 0.7, 0.18);
    addHero(books(), 0.55, -0.14);
    heroes[1].object.rotation.set(0.35, 0.6, 0);
    heroes[2].object.rotation.set(0.45, -0.5, 0);
    dust = particles(110, new Vector3(9, 9, 3));
    scene.add(dust);
  } else {
    addHero(BUILDERS[kind](), { cap: 1, books: 1.15, globe: 0.8 }[kind], kind === "books" ? -0.16 : 0.2);
    heroes[0].object.rotation.set(kind === "globe" ? 0.25 : 0.38, kind === "books" ? 0.55 : 0.5, 0);
  }

  // Layout follows the canvas aspect. On the login panel the objects sit along the end edge
  // (right in English, left in Arabic) so they never cover the panel text.
  const side = options.rtl ? -1 : 1;
  function layout(width: number, height: number) {
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    if (kind !== "login") return;
    const halfH = Math.tan(MathUtils.degToRad(camera.fov / 2)) * camera.position.z;
    const halfW = halfH * camera.aspect;
    // Narrow panels (small laptops) leave no free column beside the text: keep to the corners.
    const roomy = width >= 640;
    const k = roomy ? 1 : 0.82;
    heroes[0].scale = 1.12 * k;
    heroes[1].scale = 0.7 * k;
    heroes[2].object.visible = roomy;
    heroes[0].base.set(side * (halfW - 0.3), -halfH + 0.95, -0.6);
    heroes[1].base.set(side * (halfW - 1.1 * k), halfH - 1.2, 0.4);
    heroes[2].base.set(side * (halfW - 1.0), 0.15, 0.2);
  }

  const resize = () => {
    const width = Math.max(1, canvas.clientWidth);
    const height = Math.max(1, canvas.clientHeight);
    renderer.setSize(width, height, false);
    layout(width, height);
  };
  resize();
  const resizer = new ResizeObserver(resize);
  resizer.observe(canvas);

  // Pointer: the whole track (banner or panel) tilts the stage; over the canvas, an object
  // under the pointer lifts and glows, and dragging spins it with inertia.
  const pointer = new Vector2();
  const tiltTarget = new Vector2();
  const tilt = new Vector2();
  const raycaster = new Raycaster();
  let hovered: Hero | null = null;
  let dragging: { hero: Hero; x: number; y: number; id: number } | null = null;

  const heroAt = (clientX: number, clientY: number): Hero | null => {
    const rect = canvas.getBoundingClientRect();
    if (clientX < rect.left || clientX > rect.right || clientY < rect.top || clientY > rect.bottom) return null;
    pointer.set(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObjects(heroes.filter((h) => h.object.visible).map((h) => h.object), true)[0];
    if (!hit) return null;
    let node: Object3D | null = hit.object;
    while (node && node.parent !== stage) node = node.parent;
    return heroes.find((h) => h.object === node) ?? null;
  };

  const onMove = (event: PointerEvent) => {
    const rect = track.getBoundingClientRect();
    tiltTarget.set(((event.clientX - rect.left) / rect.width) * 2 - 1, ((event.clientY - rect.top) / rect.height) * 2 - 1);
    if (dragging && event.pointerId === dragging.id) {
      dragging.hero.spin += (event.clientX - dragging.x) * 0.0022;
      dragging.hero.tilt = MathUtils.clamp(dragging.hero.tilt + (event.clientY - dragging.y) * 0.006, -0.6, 0.6);
      dragging.x = event.clientX;
      dragging.y = event.clientY;
      return;
    }
    if (event.pointerType === "mouse") {
      hovered = heroAt(event.clientX, event.clientY);
      canvas.style.cursor = hovered ? "grab" : "";
    }
  };
  const onLeave = () => {
    tiltTarget.set(0, 0);
    if (!dragging) hovered = null;
  };
  const onDown = (event: PointerEvent) => {
    const hero = heroAt(event.clientX, event.clientY) ?? (heroes.length === 1 ? heroes[0] : null);
    if (!hero) return;
    dragging = { hero, x: event.clientX, y: event.clientY, id: event.pointerId };
    hovered = hero;
    canvas.setPointerCapture(event.pointerId);
    canvas.style.cursor = "grabbing";
  };
  const onUp = (event: PointerEvent) => {
    if (!dragging || event.pointerId !== dragging.id) return;
    dragging = null;
    canvas.style.cursor = hovered ? "grab" : "";
    if (event.pointerType !== "mouse") hovered = null;
  };
  track.addEventListener("pointermove", onMove);
  track.addEventListener("pointerleave", onLeave);
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointercancel", onUp);

  // Render loop, paused when off screen or in a background tab.
  let frame = 0;
  let last = 0;
  let onScreen = true;
  let failed = false;
  let ready = false;
  let compiled = false;
  const samples: number[] = [];
  let warmup = 20;

  const tick = (now: number) => {
    frame = 0;
    const dt = last ? Math.min((now - last) / 1000, 0.1) : 1 / 60;
    if (last && now - last < 250) {
      if (warmup > 0) warmup--;
      else if (samples.length < 90) {
        samples.push(now - last);
        if (samples.length === 90) {
          const median = [...samples].sort((a, b) => a - b)[45];
          if (median > 42) return fail();
        }
      }
    }
    last = now;
    const t = now / 1000;
    tilt.lerp(tiltTarget, 1 - Math.exp(-dt * 4));
    stage.rotation.y = tilt.x * 0.28;
    stage.rotation.x = tilt.y * 0.16;
    for (const hero of heroes) {
      const active = hero === hovered;
      hero.hover += ((active ? 1 : 0) - hero.hover) * (1 - Math.exp(-dt * 8));
      const s = hero.scale * (1 + hero.hover * 0.08);
      hero.object.scale.setScalar(s);
      hero.object.position.set(hero.base.x, hero.base.y + Math.sin(t * 0.9 + hero.phase) * 0.08, hero.base.z);
      hero.object.rotation.y += (hero.idleSpin * (1 + hero.hover * 1.5)) * dt + hero.spin;
      hero.spin *= Math.exp(-dt * 3);
      if (!dragging || dragging.hero !== hero) hero.tilt *= Math.exp(-dt * 2.5);
      hero.object.rotation.z = hero.tilt * 0.5;
      for (const m of hero.materials) m.emissiveIntensity = hero.hover * 0.22 + (m.userData.glow as number);
      const swing = hero.object.userData.swing as Group | undefined;
      if (swing) swing.rotation.z = Math.sin(t * 2.1 + hero.phase) * 0.12 - MathUtils.clamp(hero.spin * 6, -0.5, 0.5);
      const orbits = hero.object.userData.orbits as Group[] | undefined;
      if (orbits) {
        orbits[0].rotation.y = t * 0.6;
        orbits[1].rotation.y = -t * 0.4;
      }
    }
    if (dust) dust.rotation.y = t * 0.02;
    renderer.render(scene, camera);
    if (!ready) {
      ready = true;
      options.onReady();
    }
    schedule();
  };

  const schedule = () => {
    if (!frame && compiled && onScreen && !document.hidden && !failed) frame = requestAnimationFrame(tick);
  };
  const pause = () => {
    if (frame) cancelAnimationFrame(frame);
    frame = 0;
    last = 0;
  };
  const visibility = new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
    if (onScreen) schedule();
    else pause();
  });
  visibility.observe(canvas);
  const onVisibility = () => (document.hidden ? pause() : schedule());
  document.addEventListener("visibilitychange", onVisibility);
  const onLost = (event: Event) => {
    event.preventDefault();
    fail();
  };
  canvas.addEventListener("webglcontextlost", onLost);

  function fail() {
    if (failed) return;
    failed = true;
    pause();
    options.onFail();
  }

  // Compile the shaders without blocking the main thread (KHR_parallel_shader_compile where
  // available) before the first frame, so loading a scene never freezes the page.
  renderer
    .compileAsync(scene, camera)
    .catch(() => undefined)
    .then(() => {
      compiled = true;
      schedule();
    });

  return () => {
    failed = true;
    pause();
    resizer.disconnect();
    visibility.disconnect();
    document.removeEventListener("visibilitychange", onVisibility);
    track.removeEventListener("pointermove", onMove);
    track.removeEventListener("pointerleave", onLeave);
    canvas.removeEventListener("pointerdown", onDown);
    canvas.removeEventListener("pointerup", onUp);
    canvas.removeEventListener("pointercancel", onUp);
    canvas.removeEventListener("webglcontextlost", onLost);
    scene.traverse((child) => {
      const item = child as Mesh;
      item.geometry?.dispose();
      const mats = Array.isArray(item.material) ? item.material : item.material ? [item.material] : [];
      for (const m of mats) m.dispose();
    });
    renderer.dispose();
    renderer.forceContextLoss();
  };
}
