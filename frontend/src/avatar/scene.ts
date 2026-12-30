import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import firstModel from '../../../avatar/avatar.glb?url';
import { AvatarController } from '../../../avatar/avatar-controller.js';
import { Gauntlet } from '../dynamis/gauntlet';
import type { Finger } from '../dynamis/gems';
import { Reactor } from '../lock/reactor';
import { phone } from '../phone/phone';
import { Arrival, PAGE_AT_MS, Scan, SPHERE, surface } from './arrival';
import { Brain, type BrainState } from './brain';
import { Orbit } from './orbit';

// This model is not in the repository. Without it the page shows the first character.
const people = import.meta.glob<string>('../../../avatar/people/man.glb', { query: '?url', import: 'default', eager: true });
const modelUrl = Object.values(people)[0] ?? firstModel;

/** Phase 1 showed that drawing faster than this slows the language model. */
const FRAME_MS = 1000 / 30;

/** On a phone that can't keep up, the picture gets less sharp instead of jerky. It looks at this many frames at a time, and acts when most were slow. */
const WATCHED = 45;
const SLOW_MS = 1000 / 22;
const LEAST_SHARP = 0.75;

/** The reactor's size as the lock, and while Kronos rises from it. */
const SIZE = 0.5;
const FLOOR_SIZE = 0.4;

/** His turntable. He floats without it. */
const TURNTABLE = ['base_body', 'beam', 'glow_base_inner', 'glow_base_outer'];

/** Takes the turntable away and gilds the trim of his armour. */
function dress(model: THREE.Object3D) {
  for (const name of TURNTABLE) {
    const part = model.getObjectByName(name);
    if (!part) continue;
    part.removeFromParent();
    forget(part);
  }
  model.traverse((thing) => {
    for (const one of [(thing as THREE.Mesh).material ?? []].flat() as THREE.MeshStandardMaterial[]) {
      if (one.name !== 'armour_trim' && one.name !== 'armour_seam') continue;
      one.map = null;
      one.color.set(0xe0a53a);
      one.metalness = 1;
      one.roughness = 0.28;
    }
  });
}

/** Frees what a model holds on the graphics chip. */
function forget(root: THREE.Object3D) {
  root.traverse((thing) => {
    const { geometry, material, skeleton } = thing as THREE.SkinnedMesh;
    geometry?.dispose();
    skeleton?.dispose();
    for (const one of material ? [material].flat() : []) {
      for (const part of Object.values(one)) if (part instanceof THREE.Texture) part.dispose();
      one.dispose();
    }
  });
}

export type Who = 'kronos' | 'appolo';

/** Draws the reactor inside `host`, and Kronos or APPOLO on it once it is open. Each is loaded when he is first needed. Calls `onLost` when the graphics chip drops the picture, and then a new scene is needed. */
export async function createScene(host: HTMLElement, locked: boolean, onLost: (error: unknown) => void, first: Who = 'kronos') {
  let closed = false;
  await document.fonts.load('600 40px Rajdhani').catch(() => {}); // the scale is drawn with it
  const renderer = new THREE.WebGLRenderer();
  renderer.domElement.addEventListener('webglcontextlost', () => closed || onLost('graphics lost'));
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x000000);
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.38;
  const light = (color: number, intensity: number, x: number, y: number, z: number) => {
    const l = new THREE.DirectionalLight(color, intensity);
    l.position.set(x, y, z);
    scene.add(l);
  };
  light(0xf2f8ff, 1.5, -0.6, 1, 1.4);
  light(0xf0b84a, 2.2, 1.3, 0.4, -0.8);
  light(0x4fd8f5, 2, -1.3, 0.4, -0.8);

  const voiceLight = new THREE.PointLight(0x38d6ff, 0, 1.5);
  voiceLight.position.set(0, 0.12, 0.32);
  scene.add(voiceLight);

  const reactor = new Reactor(!!phone);
  const orbitals = new Orbit(!!phone);
  scene.add(reactor.root, orbitals.root);

  const camera = new THREE.PerspectiveCamera(24, 1, 0.05, 20);
  const orbit = new OrbitControls(camera, renderer.domElement);
  orbit.enablePan = false;
  orbit.enableDamping = true;
  orbit.minDistance = 0.6;
  orbit.maxDistance = 4.5;
  orbit.maxPolarAngle = 1.62;

  const target = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: phone ? 2 : 4 });
  const composer = new EffectComposer(renderer, target);
  const bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), 0.3, 0.45, 1);
  composer.addPass(new RenderPass(scene, camera));
  composer.addPass(bloom);
  composer.addPass(new OutputPass());

  let arrival: Arrival | null = null;
  let shut = locked;
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  let typing = false;
  reactor.open = locked ? 0 : 1;
  let model: THREE.Object3D | null = null;
  let avatar: AvatarController | null = null;
  let brain: Brain | null = null;
  let gauntlet: Gauntlet | null = null;
  /** Whether Dynamis is to be seen, and how far everyone has made room for it. */
  let raised = false;
  let room = 0;
  let scan: Scan | null = null;
  /** Where Kronos is, for the light that builds him, and how tall he is. */
  let form: Float32Array | null = null;
  let top = 0.5;
  /** Where the picture will be on the page, seen from where it is now. */
  let after = { x: 0, y: 0, w: 1, h: 1 };
  let who = first;
  let state: BrainState = 'idle';
  let sound: [AudioContext, AudioNode] | null = null;

  /** Moves the reactor from the size of the lock, 0, to that of the floor under Kronos, 1. */
  const settle = (k: number) => {
    const left = arrival ? arrival.ground : shut ? 1 : 0;
    const size = (SIZE + (FLOOR_SIZE - SIZE) * k) * left;
    reactor.root.visible = left > 0.01;
    reactor.root.scale.setScalar(Math.max(size, 0.001));
    reactor.root.position.y = -0.085 * size * k - 0.12 * (1 - left);
  };
  /** Puts the camera where it belongs for the lock or for Kronos. While the lock opens, `part` is the place of his picture in this one. */
  const place = (lock: boolean, w: number, h: number, part?: typeof after) => {
    camera.aspect = part ? part.w / part.h : w / h;
    if (lock) {
      // On a wide screen the text is in the corner; on a tall one it is below, and there is room to look down more steeply.
      const wide = camera.aspect > 1.6;
      const tilt = wide ? 0.86 : 1.02;
      // The keys of the PIN need the lower half, so the reactor moves up and back.
      const up = typing && !wide;
      const away = Math.max(wide ? 2.95 : 3.9, 3.35 / camera.aspect) * (up ? 1.3 : 1);
      orbit.target.set(0, 0, 0);
      camera.position.set(0, Math.sin(tilt) * away, Math.cos(tilt) * away);
      if (reactor.arrows) reactor.arrows.visible = wide && w >= 1200;
      camera.setViewOffset(w, h, wide ? w * 0.09 : 0, h * (wide ? 0.01 : up ? 0.255 : camera.aspect > 0.8 ? 0.13 : 0.09), w, h);
    } else {
      orbit.target.set(0, SPHERE.y, 0);
      if (!turnedByUser) camera.position.set(0.2, SPHERE.y + 0.06, 1.6);
      camera.position.sub(orbit.target).setLength(Math.max(1.58, 1.74 / camera.aspect)).add(orbit.target);
      if (part) camera.setViewOffset(part.w, part.h, -part.x, -part.y, w, h);
      else camera.clearViewOffset();
    }
    camera.lookAt(orbit.target);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
  };
  const aim = () => {
    const { clientWidth: w, clientHeight: h } = host;
    if (!w || !h) return;
    orbit.enabled = !shut;
    const k = shut ? (arrival?.glide ?? 0) : 1;
    settle(k);
    if (!shut || !k) return place(shut, w, h);
    // On the way: between the two pictures, in an arc around the reactor.
    place(true, w, h);
    const from = { at: new THREE.Spherical().setFromVector3(camera.position.clone().sub(orbit.target)), to: orbit.target.clone(), lens: camera.projectionMatrix.clone() };
    place(false, w, h, after);
    const at = new THREE.Spherical().setFromVector3(camera.position.clone().sub(orbit.target));
    at.set(mix(from.at.radius, at.radius, k), mix(from.at.phi, at.phi, k), mix(from.at.theta, at.theta, k));
    orbit.target.lerpVectors(from.to, orbit.target.clone(), k);
    camera.position.setFromSpherical(at).add(orbit.target);
    camera.lookAt(orbit.target);
    camera.projectionMatrix.elements.forEach((v, i, all) => (all[i] = mix(from.lens.elements[i], v, k)));
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
    camera.updateMatrixWorld();
  };
  let turnedByUser = false;
  orbit.addEventListener('start', () => (turnedByUser = true));

  const resize = new ResizeObserver(() => {
    const { clientWidth: w, clientHeight: h } = host;
    if (!w || !h) return;
    renderer.setSize(w, h);
    composer.setSize(w, h);
    aim();
    draw(0);
  });

  const dispose = () => {
    closed = true;
    renderer.setAnimationLoop(null);
    resize.disconnect();
    orbit.dispose();
    composer.dispose();
    bloom.dispose();
    scene.environment?.dispose();
    pmrem.dispose();
    brain?.dispose();
    gauntlet?.dispose();
    arrival?.dispose();
    forget(scene);
    orbitals.dispose();
    reactor.dispose();
    renderer.dispose();
    renderer.forceContextLoss(); // gives the memory back now, not at some later time
    renderer.domElement.remove();
  };

  /** How much of Kronos there is, when he comes without the reactor opening. */
  let rise = 1;
  /** Whether the light of this arrival builds him. */
  let built = false;
  const endArrival = () => {
    if (!arrival) return;
    scene.remove(arrival.root);
    arrival.dispose();
    arrival = null;
    rise = built ? 1 : rise;
  };
  const draw = (seconds: number) => {
    if (arrival) {
      arrival.update(seconds, renderer.domElement.height);
      reactor.open = arrival.opened;
      if (shut) aim();
      else settle(1);
      if (arrival.over && !shut) endArrival();
    }
    const coming = !shut || (arrival?.shown ?? 0) > 0;
    if (who === 'kronos') avatar?.update(seconds);
    brain?.update(seconds, who === 'appolo' && coming);
    const voice = shut ? 0 : ((who === 'appolo' ? brain : avatar)?.level ?? 0);
    voiceLight.intensity = 0.12 * voice;
    reactor.update(seconds, voice);
    bloom.strength = (shut ? 0.26 + 0.2 * Math.min(1.5, reactor.drive) * (1 - reactor.open) + 0.04 * reactor.open : 0.3) + 0.3 * (arrival?.burst ?? 0);
    if (model) {
      model.visible = coming && who === 'kronos';
      if (model.visible) rise = Math.min(1, rise + seconds / 0.9);
      scan?.set(arrival && built ? arrival.shown : rise, top);
    }
    gauntlet?.update(seconds, raised && !shut, calm.matches);
    const make = raised && !shut && gauntlet ? 1 : 0;
    room = calm.matches ? make : room + (make - room) * (1 - Math.exp(-4.5 * seconds));
    if (Math.abs(make - room) < 0.001) room = make;
    for (const one of [model, brain?.root]) one?.position.setX(-0.15 * room).setZ(-0.24 * room);
    const around = arrival ? arrival.sphere : shut ? 0 : 1;
    orbitals.update(seconds, voice, around, camera, renderer.domElement.height, calm.matches);
    composer.render();
  };

  host.append(renderer.domElement);
  resize.observe(host);

  /** Sends a model to the graphics chip while the lock is still shut, so the picture doesn't stop when he appears. */
  const prepare = (root: THREE.Object3D) => {
    renderer.setRenderTarget(target);
    renderer.compile(root, camera, scene);
    renderer.setRenderTarget(null);
    root.traverse((thing) => {
      const { material } = thing as THREE.Mesh;
      for (const one of material ? [material].flat() : [])
        for (const part of Object.values(one)) if (part instanceof THREE.Texture) renderer.initTexture(part);
    });
  };
  const loadKronos = () =>
    new GLTFLoader().loadAsync(modelUrl).then((g) => {
      if (closed) return;
      model = g.scene;
      dress(model);
      model.visible = false;
      scene.add(model);
      form = surface(model, phone ? 2600 : 5200);
      top = 0.1;
      for (let i = 1; i < form.length; i += 3) top = Math.max(top, form[i]);
      scan = new Scan(model);
      rise = 0;
      prepare(model);
      avatar = new AvatarController(model);
      avatar.setState(kronosState(state));
      if (sound) avatar.connect(...sound);
    });
  const loadAppolo = () =>
    Brain.load().then((b) => {
      if (closed) return b.dispose();
      brain = b;
      brain.setState(state);
      if (sound) brain.connect(...sound);
      scene.add(brain.root);
    });
  const loads: Partial<Record<Who, Promise<void>>> = {};
  /** Loads him once. A failed try can be repeated. */
  const need = (name: Who) =>
    (loads[name] ??= (name === 'kronos' ? loadKronos() : loadAppolo()).catch((error: unknown) => {
      delete loads[name];
      throw error;
    }));
  /** Takes the one who isn't shown out of a phone's memory. He is loaded again when he is called, which takes a moment. */
  const leave = (name: Who) => {
    if (name === 'appolo' && brain) {
      scene.remove(brain.root);
      brain.dispose();
      brain = null;
      delete loads.appolo;
    } else if (name === 'kronos' && model) {
      scene.remove(model);
      avatar?.disconnect();
      forget(model);
      model = avatar = scan = form = null;
      delete loads.kronos;
    }
  };

  let last = performance.now();
  let frames = 0;
  let slow = 0;
  const keepUp = (ms: number) => {
    if (ms > 1000) return; // it was out of sight
    if (ms > SLOW_MS) slow++;
    if (++frames < WATCHED) return;
    const sharp = renderer.getPixelRatio();
    if (slow > frames / 2 && sharp > LEAST_SHARP) {
      const next = Math.max(LEAST_SHARP, sharp * 0.75);
      renderer.setPixelRatio(next);
      composer.setPixelRatio(next);
    }
    frames = slow = 0;
  };
  renderer.setAnimationLoop((now: number) => {
    // The small allowance stops screen timing jitter from skipping an extra frame.
    if (now - last < FRAME_MS - 4 || !host.clientWidth) return;
    if (!shut) orbit.update();
    draw(Math.min((now - last) / 1000, 0.1));
    if (phone) keepUp(now - last);
    last = now;
  });

  const caster = new THREE.Raycaster();
  const aimAt = (x: number, y: number) => {
    const box = renderer.domElement.getBoundingClientRect();
    caster.setFromCamera(new THREE.Vector2(((x - box.left) / box.width) * 2 - 1, 1 - ((y - box.top) / box.height) * 2), camera);
    return caster.ray;
  };
  // A tap on a stone. A drag turns the view instead.
  let pressed: { x: number; y: number } | null = null;
  let onGem: ((finger: Finger) => void) | null = null;
  const stoneAt = (e: PointerEvent) => (raised && !shut && gauntlet && gauntlet.presence > 0.6 ? gauntlet.at(aimAt(e.clientX, e.clientY)) : null);
  renderer.domElement.addEventListener('pointerdown', (e) => (pressed = { x: e.clientX, y: e.clientY }));
  renderer.domElement.addEventListener('pointerup', (e) => {
    const still = pressed && Math.hypot(e.clientX - pressed.x, e.clientY - pressed.y) < 8;
    pressed = null;
    const finger = still && stoneAt(e);
    if (finger) onGem?.(finger);
  });
  renderer.domElement.addEventListener('pointermove', (e) => {
    if (e.pointerType !== 'mouse' || !gauntlet) return;
    gauntlet.near = stoneAt(e);
    renderer.domElement.style.cursor = gauntlet.near ? 'pointer' : '';
  });
  let fetching: Promise<void> | null = null;
  return {
    reactor,
    /** Brings Kronos or APPOLO. Resolves when he is loaded. */
    setCompanion(next: Who) {
      if (next !== who && next === 'kronos') rise = 0;
      who = next;
      return need(next).then(() => {
        if (phone && who === next) leave(next === 'kronos' ? 'appolo' : 'kronos');
      });
    },
    setState(next: BrainState) {
      state = next;
      avatar?.setState(kronosState(next));
      brain?.setState(next);
    },
    connect(context: AudioContext, node: AudioNode) {
      sound = [context, node];
      avatar?.connect(context, node);
      brain?.connect(context, node);
    },
    disconnect() {
      sound = null;
      avatar?.disconnect();
      brain?.disconnect();
    },
    /** Raises Dynamis beside him, or puts it away. It is loaded the first time. Resolves when it is there. */
    async setGauntlet(on: boolean, chosen: (finger: Finger) => void) {
      raised = on;
      onGem = chosen;
      if (!on) {
        if (gauntlet) gauntlet.chosen = gauntlet.near = null;
        renderer.domElement.style.cursor = '';
        return;
      }
      fetching ??= Gauntlet.load(!!phone).then((g) => {
        if (closed) return g.dispose();
        gauntlet = g;
        scene.add(g.root);
        g.root.visible = true;
        prepare(g.root);
      });
      await fetching.catch((error: unknown) => {
        fetching = null;
        throw error;
      });
    },
    /** Wakes a stone: its finger stretches and its light runs to the heart. Null puts it back to rest. */
    setGem(finger: Finger | null) {
      if (gauntlet) gauntlet.chosen = finger;
    },
    /** Makes room for the PIN's keys. */
    setTyping(on: boolean) {
      typing = on;
      aim();
    },
    /** Opens the reactor and lets him arrive. `part` is where his picture will be once `setLocked(false)` is called, which should be after the returned number of milliseconds. */
    unlock(part: typeof after) {
      if (!shut || arrival) return 0;
      after = part;
      const body = who === 'kronos' ? form : brain && surface(brain.root, phone ? 2600 : 5200);
      built = !!form && who === 'kronos';
      reactor.drive = 1.5;
      arrival = new Arrival(body, calm.matches);
      scene.add(arrival.root);
      return calm.matches ? PAGE_AT_MS / 3 : PAGE_AT_MS;
    },
    /** Shuts the reactor over him, or shows him. */
    setLocked(on: boolean) {
      if (on === shut) {
        if (!on || !arrival) return;
      }
      shut = on;
      if (on) endArrival();
      if (!arrival) {
        reactor.open = on ? 0 : 1;
        rise = on ? 1 : 0;
      }
      reactor.drive = 0;
      if (on) reactor.angle = 0;
      turnedByUser = false;
      aim();
    },
    /** Which way a point on the screen lies from the middle of the reactor, in degrees clockwise. */
    angleAt(x: number, y: number) {
      return reactor.angleAt(aimAt(x, y));
    },
    dispose,
  };
}
const mix = THREE.MathUtils.lerp;
const kronosState = (state: BrainState) => (state === 'listening' || state === 'thinking' ? state : 'idle');

export type Scene = Awaited<ReturnType<typeof createScene>>;
