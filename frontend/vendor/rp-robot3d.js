/**
 * ReplyPilot Lazy 3D GLB Renderer
 * Loads Three.js & GLTFLoader dynamically on demand, caches GLB ArrayBuffers,
 * pauses GPU rendering when hidden/closed or when prefers-reduced-motion is active,
 * and falls back cleanly to poster images on WebGL or asset errors.
 */

let threeModsPromise = null;
const glbBufferCache = new Map();

async function getThree() {
  if (!threeModsPromise) {
    threeModsPromise = Promise.all([
      import("./three/three.module.min.js"),
      import("./three/GLTFLoader.js"),
    ]).then(([THREE, loaderMod]) => ({
      THREE,
      GLTFLoader: loaderMod.GLTFLoader,
    }));
  }
  return threeModsPromise;
}

async function fetchGlbBuffer(url) {
  if (!glbBufferCache.has(url)) {
    const p = fetch(url, { mode: "cors", credentials: "omit" })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status} loading 3D model`);
        return res.arrayBuffer();
      })
      .catch((err) => {
        glbBufferCache.delete(url);
        throw err;
      });
    glbBufferCache.set(url, p);
  }
  const buf = await glbBufferCache.get(url);
  return buf.slice(0);
}

function fitAndCenterModel(THREE, root) {
  root.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(root);
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);
  const maxDim = Math.max(size.x, size.y, size.z, 0.001);
  const scale = 1.62 / maxDim;
  root.scale.setScalar(scale);
  root.position.set(-center.x * scale, -center.y * scale, -center.z * scale);
}

function setupSceneLights(THREE, scene, accentHex) {
  const hemi = new THREE.HemisphereLight(0xffffff, 0x334155, 1.45);
  scene.add(hemi);

  const key = new THREE.DirectionalLight(0xffffff, 1.85);
  key.position.set(2.4, 3.4, 3.6);
  scene.add(key);

  const rim = new THREE.DirectionalLight(accentHex || "#06b6d4", 1.15);
  rim.position.set(-2.5, 1.2, -2.2);
  scene.add(rim);

  const fill = new THREE.DirectionalLight(0xc7d2fe, 0.65);
  fill.position.set(0.0, -2.0, 2.5);
  scene.add(fill);
}

export async function mountRobot3D(container, opts = {}) {
  const {
    modelUrl,
    posterUrl = "",
    alt = "3D AI Robot",
    size = 64,
    accent = "#06b6d4",
    idleAnimation = true,
    interactive = false,
    paused = false,
    onLoad = null,
    onError = null,
    onSnapshot = null,
  } = opts;

  let disposed = false;
  let isPaused = !!paused;
  let idleEnabled = idleAnimation !== false;
  let isVisible = true;
  let curSize = Math.max(24, Number(size) || 64);
  let rafId = 0;
  let renderer = null;
  let scene = null;
  let camera = null;
  let mixer = null;
  let pivot = null;
  let dragYaw = 0;
  let dragPitch = 0;
  let dragging = false;
  let lastX = 0;
  let lastY = 0;
  let snapshotUrl = null;

  container.style.position = container.style.position || "relative";

  let fallbackImg = null;
  if (posterUrl) {
    fallbackImg = document.createElement("img");
    fallbackImg.src = posterUrl;
    fallbackImg.alt = alt;
    fallbackImg.decoding = "async";
    fallbackImg.style.cssText =
      "width:100%;height:100%;object-fit:contain;display:block;pointer-events:none;transition:opacity .2s ease;";
    container.replaceChildren(fallbackImg);
  } else {
    container.replaceChildren();
  }

  const reducedMotionQuery = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  let reducedMotion = !!reducedMotionQuery?.matches;

  const cleanupObservers = [];
  const io =
    typeof IntersectionObserver !== "undefined"
      ? new IntersectionObserver(
          (entries) => {
            isVisible = !!entries[0]?.isIntersecting;
            syncLoop();
          },
          { threshold: 0.01 },
        )
      : null;
  if (io) {
    io.observe(container);
    cleanupObservers.push(() => io.disconnect());
  }

  const onVisChange = () => syncLoop();
  document.addEventListener("visibilitychange", onVisChange);
  cleanupObservers.push(() => document.removeEventListener("visibilitychange", onVisChange));

  const onMotionChange = (e) => {
    reducedMotion = !!e.matches;
    syncLoop();
  };
  reducedMotionQuery?.addEventListener?.("change", onMotionChange);
  if (reducedMotionQuery?.removeEventListener) {
    cleanupObservers.push(() => reducedMotionQuery.removeEventListener("change", onMotionChange));
  }

  let clockLast = performance.now();

  function renderFrame(dt = 0) {
    if (disposed || !renderer || !scene || !camera) return;
    if (mixer && idleEnabled && !reducedMotion && !isPaused) {
      mixer.update(dt);
    }
    if (pivot) {
      if (idleEnabled && !reducedMotion && !dragging) {
        const t = performance.now() * 0.0014;
        pivot.rotation.y = dragYaw + Math.sin(t) * 0.22;
        pivot.rotation.x = dragPitch + Math.sin(t * 0.8) * 0.05;
      } else {
        pivot.rotation.y = dragYaw;
        pivot.rotation.x = dragPitch;
      }
    }
    renderer.render(scene, camera);
  }

  function tick(nowMs) {
    rafId = 0;
    if (disposed || isPaused || !isVisible || document.hidden || !idleEnabled || reducedMotion) {
      return;
    }
    const dt = Math.min(0.05, Math.max(0, (nowMs - clockLast) / 1000));
    clockLast = nowMs;
    renderFrame(dt);
    rafId = requestAnimationFrame(tick);
  }

  function syncLoop() {
    if (disposed || !renderer) return;
    const shouldAnimate = !isPaused && isVisible && !document.hidden && idleEnabled && !reducedMotion;
    if (shouldAnimate && !rafId) {
      clockLast = performance.now();
      rafId = requestAnimationFrame(tick);
    } else if (!shouldAnimate && rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
  }

  function showFallback(err) {
    if (renderer) {
      try {
        renderer.domElement.remove();
        renderer.dispose();
      } catch {}
      renderer = null;
    }
    if (fallbackImg) {
      fallbackImg.style.opacity = "1";
      if (!fallbackImg.isConnected) container.replaceChildren(fallbackImg);
    }
    if (err && typeof onError === "function") onError(err);
  }

  try {
    if (!modelUrl) throw new Error("Missing 3D model URL");
    const [{ THREE, GLTFLoader }, buffer] = await Promise.all([
      getThree(),
      fetchGlbBuffer(modelUrl),
    ]);
    if (disposed) return createController();

    const loader = new GLTFLoader();
    const gltf = await new Promise((resolve, reject) => {
      loader.parse(buffer, "", resolve, reject);
    });
    if (disposed) return createController();

    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(34, 1, 0.1, 20);
    camera.position.set(0.24, 0.18, 3.18);
    camera.lookAt(0, 0.02, 0);

    setupSceneLights(THREE, scene, accent);
    pivot = new THREE.Group();
    const model = gltf.scene;
    fitAndCenterModel(THREE, model);
    pivot.add(model);
    scene.add(pivot);

    if (gltf.animations?.length) {
      mixer = new THREE.AnimationMixer(model);
      const action = mixer.clipAction(gltf.animations[0]);
      action.play();
    }

    renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: "low-power",
      preserveDrawingBuffer: true,
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(curSize, curSize, false);
    if ("outputColorSpace" in renderer && THREE.SRGBColorSpace) {
      renderer.outputColorSpace = THREE.SRGBColorSpace;
    }
    if ("toneMapping" in renderer && THREE.ACESFilmicToneMapping) {
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.12;
    }

    const canvas = renderer.domElement;
    canvas.style.cssText =
      "width:100%;height:100%;display:block;border-radius:inherit;touch-action:pan-y;";
    canvas.setAttribute("aria-label", alt);
    canvas.setAttribute("role", "img");

    const onContextLost = (e) => {
      e.preventDefault();
      showFallback(new Error("WebGL context lost"));
    };
    canvas.addEventListener("webglcontextlost", onContextLost);
    cleanupObservers.push(() => canvas.removeEventListener("webglcontextlost", onContextLost));

    if (interactive) {
      canvas.style.cursor = "grab";
      const onDown = (e) => {
        dragging = true;
        lastX = e.clientX;
        lastY = e.clientY;
        canvas.style.cursor = "grabbing";
      };
      const onMove = (e) => {
        if (!dragging) return;
        const dx = e.clientX - lastX;
        const dy = e.clientY - lastY;
        lastX = e.clientX;
        lastY = e.clientY;
        dragYaw += dx * 0.015;
        dragPitch = Math.max(-0.55, Math.min(0.55, dragPitch + dy * 0.01));
        renderFrame(0);
      };
      const onUp = () => {
        if (!dragging) return;
        dragging = false;
        canvas.style.cursor = "grab";
      };
      canvas.addEventListener("pointerdown", onDown);
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
      cleanupObservers.push(() => {
        canvas.removeEventListener("pointerdown", onDown);
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
      });
    }

    // Render initial static frame before attaching so transition is crisp
    renderFrame(0);
    try {
      snapshotUrl = canvas.toDataURL("image/png");
      if (snapshotUrl && typeof onSnapshot === "function") onSnapshot(snapshotUrl);
    } catch {}

    container.replaceChildren(canvas);
    syncLoop();
    if (typeof onLoad === "function") onLoad({ snapshotUrl });
  } catch (err) {
    if (!disposed) showFallback(err);
  }

  function createController() {
    return {
      setPaused(next) {
        isPaused = !!next;
        syncLoop();
      },
      setIdle(next) {
        idleEnabled = !!next;
        if (!idleEnabled) renderFrame(0);
        syncLoop();
      },
      setSize(nextSize) {
        curSize = Math.max(24, Number(nextSize) || 64);
        if (renderer) {
          renderer.setSize(curSize, curSize, false);
          renderFrame(0);
        }
      },
      getSnapshot() {
        return snapshotUrl;
      },
      dispose() {
        disposed = true;
        if (rafId) cancelAnimationFrame(rafId);
        rafId = 0;
        cleanupObservers.forEach((fn) => fn());
        if (scene) {
          scene.traverse((obj) => {
            if (obj.geometry) obj.geometry.dispose?.();
            if (obj.material) {
              const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
              mats.forEach((m) => m.dispose?.());
            }
          });
        }
        if (renderer) {
          try {
            renderer.domElement.remove();
            renderer.dispose();
          } catch {}
          renderer = null;
        }
      },
    };
  }

  return createController();
}

window.ReplyPilot3D = { mountRobot3D };
