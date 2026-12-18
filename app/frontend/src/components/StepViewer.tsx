import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { Loader2 } from "lucide-react";
// @ts-ignore - no types shipped
import occtimportjs from "occt-import-js";
import wasmUrl from "occt-import-js/dist/occt-import-js.wasm?url";

let occtPromise: Promise<any> | null = null;
const getOcct = () => (occtPromise ??= occtimportjs({ locateFile: () => wasmUrl }));

/** Interactive STEP model viewer (OpenCascade WASM -> three.js). */
export function StepViewer({ url, className }: { url: string; className?: string }) {
  const host = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"loading" | "ready" | string>("loading");

  useEffect(() => {
    const el = host.current!;
    let disposed = false;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(window.devicePixelRatio);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(35, 1, 0.01, 1000);
    camera.up.set(0, 0, 1);
    scene.add(new THREE.HemisphereLight(0xffffff, 0x404040, 2.2));
    const dl = new THREE.DirectionalLight(0xffffff, 1.6);
    dl.position.set(5, -8, 10);
    scene.add(dl);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    const resize = () => {
      const w = el.clientWidth, h = el.clientHeight;
      renderer.setSize(w, h);
      camera.aspect = w / Math.max(h, 1);
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    resize();
    let raf = 0;
    const loop = () => {
      controls.update();
      renderer.render(scene, camera);
      raf = requestAnimationFrame(loop);
    };
    loop();

    (async () => {
      try {
        const [occt, buf] = await Promise.all([getOcct(), fetch(url).then((r) => {
          if (!r.ok) throw new Error(`model ${r.status}`);
          return r.arrayBuffer();
        })]);
        const res = occt.ReadStepFile(new Uint8Array(buf), null);
        if (!res.success) throw new Error("could not parse STEP");
        const group = new THREE.Group();
        for (const m of res.meshes) {
          const g = new THREE.BufferGeometry();
          g.setAttribute("position", new THREE.Float32BufferAttribute(m.attributes.position.array, 3));
          if (m.attributes.normal) g.setAttribute("normal", new THREE.Float32BufferAttribute(m.attributes.normal.array, 3));
          g.setIndex(new THREE.Uint32BufferAttribute(Uint32Array.from(m.index.array), 1));
          if (!m.attributes.normal) g.computeVertexNormals();
          const col = m.color ? new THREE.Color(m.color[0], m.color[1], m.color[2]) : new THREE.Color(0x888888);
          group.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: col, metalness: 0.15, roughness: 0.55, side: THREE.DoubleSide })));
        }
        if (disposed) return;
        scene.add(group);
        const box = new THREE.Box3().setFromObject(group);
        const size = box.getSize(new THREE.Vector3());
        const center = box.getCenter(new THREE.Vector3());
        const grid = new THREE.GridHelper(Math.max(size.x, size.y) * 3, 12, 0x10b981, 0x666666);
        grid.rotation.x = Math.PI / 2;
        grid.position.set(center.x, center.y, box.min.z);
        (grid.material as THREE.Material).opacity = 0.35;
        (grid.material as THREE.Material).transparent = true;
        scene.add(grid);
        const d = Math.max(size.x, size.y, size.z) * 2.2 + 1;
        camera.position.set(center.x + d * 0.7, center.y - d, center.z + d * 0.8);
        controls.target.copy(center);
        setState("ready");
      } catch (e: any) {
        if (!disposed) setState(String(e?.message || e));
      }
    })();

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      renderer.dispose();
      el.removeChild(renderer.domElement);
    };
  }, [url]);

  return (
    <div className={"relative overflow-hidden rounded-lg bg-gradient-to-b from-zinc-100 to-zinc-300 dark:from-zinc-800 dark:to-zinc-950 " + (className ?? "")}>
      <div ref={host} className="absolute inset-0" />
      {state === "loading" && (
        <div className="absolute inset-0 grid place-items-center text-sm text-zinc-500">
          <span className="flex items-center gap-2"><Loader2 className="size-4 animate-spin" /> Loading STEP…</span>
        </div>
      )}
      {state !== "loading" && state !== "ready" && <div className="absolute inset-0 grid place-items-center p-4 text-xs text-red-500">{state}</div>}
      {state === "ready" && <div className="pointer-events-none absolute bottom-1.5 right-2 text-[10px] text-zinc-500">drag to orbit · scroll to zoom</div>}
    </div>
  );
}
