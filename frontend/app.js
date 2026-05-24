const $ = (id) => document.getElementById(id);
const canvas = $("canvas");
const ctx = canvas.getContext("2d");

let lastResult = null;
let sampleTextA = "";
let sampleTextB = "";

async function apiBase() { return $("apiBase").value.replace(/\/$/, ""); }

async function loadFiles() {
  const fa = $("fileA").files[0];
  const fb = $("fileB").files[0];
  const data = new FormData();
  if (fa) data.append("file_a", fa);
  if (fb) data.append("file_b", fb);
  if (sampleTextA) data.append("text_a", sampleTextA);
  if (sampleTextB) data.append("text_b", sampleTextB);
  data.append("brush_mm", $("brush").value || "0");
  data.append("grid_size", $("gridSize").value || "240");
  data.append("name_a", fa ? fa.name : "robot_a");
  data.append("name_b", fb ? fb.name : "robot_b");
  const base = await apiBase();
  const res = await fetch(`${base}/api/analyze`, { method: "POST", body: data });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error || `请求失败 ${res.status}`);
  }
  return res.json();
}

async function loadSamples() {
  const base = await apiBase();
  const res = await fetch(`${base}/api/samples`);
  if (!res.ok) return null;
  return res.json();
}

function render(result) {
  lastResult = result;
  const paths = result.paths;
  const a = paths.robot_a;
  const b = paths.robot_b;

  const allPts = a.concat(b);
  const xs = allPts.map(p => p[0]);
  const ys = allPts.map(p => p[1]);
  const xmin = Math.min(...xs), xmax = Math.max(...xs);
  const ymin = Math.min(...ys), ymax = Math.max(...ys);
  const pad = 20;

  const W = canvas.width, H = canvas.height;
  const scaleX = (W - pad * 2) / (xmax - xmin || 1);
  const scaleY = (H - pad * 2) / (ymax - ymin || 1);
  const s = Math.min(scaleX, scaleY);
  const offX = pad + (W - pad * 2 - (xmax - xmin) * s) / 2;
  const offY = pad + (H - pad * 2 - (ymax - ymin) * s) / 2;
  const toPx = (x, y) => [offX + (x - xmin) * s, H - pad - (y - ymin) * s - (H - pad * 2 - (ymax - ymin) * s) / 2 + (H - pad * 2 - (ymax - ymin) * s) / 2 + 0];

  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#0b0d12";
  ctx.fillRect(0, 0, W, H);

  ctx.strokeStyle = "#1f2432";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 10; i++) {
    const x = pad + (W - pad * 2) * (i / 10);
    const y = pad + (H - pad * 2) * (i / 10);
    ctx.beginPath(); ctx.moveTo(x, pad); ctx.lineTo(x, H - pad); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(pad, y); ctx.lineTo(W - pad, y); ctx.stroke();
  }

  const transformPt = (x, y) => {
    const px = offX + (x - xmin) * s;
    const py = H - offY - (y - ymin) * s;
    return [px, py];
  };

  const drawPoints = (pts, color, alpha) => {
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    for (const [x, y] of pts) {
      const [px, py] = transformPt(x, y);
      ctx.beginPath();
      ctx.arc(px, py, 2.2, 0, Math.PI * 2);
      ctx.fill();
    }
    if (pts.length > 1) {
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      for (let i = 0; i < pts.length; i++) {
        const [px, py] = transformPt(pts[i][0], pts[i][1]);
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.stroke();
    }
    ctx.restore();
  };

  drawPoints(a, "#ff6b6b", 0.85);
  drawPoints(b, "#4dabf7", 0.85);

  const drawOverlap = (pts1, pts2) => {
    ctx.save();
    ctx.globalCompositeOperation = "source-over";
    const set = new Set();
    for (const [x, y] of pts1) {
      const [px, py] = transformPt(x, y);
      set.add(`${Math.round(px)},${Math.round(py)}`);
    }
    ctx.fillStyle = "#ffd43b";
    for (const [x, y] of pts2) {
      const [px, py] = transformPt(x, y);
      const key = `${Math.round(px)},${Math.round(py)}`;
      if (set.has(key)) {
        ctx.beginPath();
        ctx.arc(px, py, 3.5, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.restore();
  };
  drawOverlap(a, b);

  const blindSpots = result.blind_spots || [];
  if (blindSpots.length > 0) {
    ctx.save();
    ctx.font = "bold 16px -apple-system, sans-serif";
    for (const spot of blindSpots) {
      const [x, y] = spot.center;
      const [px, py] = transformPt(x, y);
      ctx.beginPath();
      ctx.arc(px, py, 10, 0, Math.PI * 2);
      ctx.fillStyle = "#ff9500";
      ctx.fill();
      ctx.strokeStyle = "#fff3";
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.fillStyle = "#0b0d12";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("!", px, py + 1);
    }
    ctx.restore();
  }

  const m = result.metrics;
  const metricsEl = $("metrics");
  metricsEl.style.display = "grid";
  metricsEl.innerHTML = `
    <div class="metric"><div class="label">重合比例 (overlap / union)</div><div class="value">${m.overlap_percent}%</div></div>
    <div class="metric"><div class="label">覆盖比例 (union / total)</div><div class="value">${m.coverage_percent}%</div></div>
    <div class="metric"><div class="label">漏扫盲区</div><div class="value">${blindSpots.length} 处</div></div>
  `;
  $("raw").value = JSON.stringify(result, null, 2);
}

$("btnAnalyze").addEventListener("click", async () => {
  const btn = $("btnAnalyze");
  btn.disabled = true;
  try {
    const res = await loadFiles();
    render(res);
  } catch (e) {
    alert(e.message);
  } finally {
    btn.disabled = false;
  }
});

$("btnSample").addEventListener("click", async () => {
  try {
    const samples = await loadSamples();
    if (!samples) throw new Error("无法获取示例");
    const a = samples.files.robot_a && samples.files.robot_a[0];
    const b = samples.files.robot_b && samples.files.robot_b[0];
    if (!a || !b) throw new Error("未找到示例文件");
    sampleTextA = a.content;
    sampleTextB = b.content;
    const data = new FormData();
    data.append("text_a", sampleTextA);
    data.append("text_b", sampleTextB);
    data.append("brush_mm", $("brush").value || "0");
    data.append("grid_size", $("gridSize").value || "240");
    data.append("name_a", a.name);
    data.append("name_b", b.name);
    const base = await apiBase();
    const res = await fetch(`${base}/api/analyze`, { method: "POST", body: data });
    if (!res.ok) throw new Error("分析失败");
    render(await res.json());
  } catch (e) {
    alert(e.message);
  }
});

$("btnClear").addEventListener("click", () => {
  $("fileA").value = "";
  $("fileB").value = "";
  sampleTextA = "";
  sampleTextB = "";
  $("metrics").style.display = "none";
  $("raw").value = "";
  ctx.clearRect(0, 0, canvas.width, canvas.height);
});

window.addEventListener("resize", () => { if (lastResult) render(lastResult); });
