import csv
import re
import os
import uuid
import math
from collections import defaultdict
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import numpy as np
from scipy.ndimage import binary_dilation, label

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLE_DIR = os.path.join(BASE_DIR, "..", "samples")

app = Flask(__name__, static_folder=None)
CORS(app, resources={r"/api/*": {"origins": "*"}},
     supports_credentials=False,
     allow_headers=["Content-Type", "Authorization"],
     methods=["GET", "POST", "OPTIONS"])


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    return response


def parse_csv(content):
    points = []
    reader = csv.reader(content.splitlines())
    headers = None
    for row in reader:
        if not row:
            continue
        if headers is None:
            headers = [str(h).strip().lower() for h in row]
            if any(h in ("x", "lon", "pos_x", "x_m") for h in headers):
                continue
        numbers = []
        for v in row:
            try:
                numbers.append(float(str(v).strip()))
            except ValueError:
                continue
        if len(numbers) >= 2:
            points.append([numbers[0], numbers[1]])
    return points


def parse_text(content):
    points = []
    pattern = re.compile(r"(-?\d+(?:\.\d+)?)\s*[,\s]\s*(-?\d+(?:\.\d+)?)")
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = pattern.search(line)
        if m:
            points.append([float(m.group(1)), float(m.group(2))])
            continue
        parts = re.split(r"[,\s;]+", line)
        nums = []
        for p in parts:
            try:
                nums.append(float(p))
            except ValueError:
                continue
        if len(nums) >= 2:
            points.append([nums[0], nums[1]])
    return points


def parse_any(content):
    content = content.lstrip("\ufeff")
    if "," in content or ";" in content:
        pts = parse_csv(content)
        if pts:
            return pts
    return parse_text(content)


def bbox(points):
    if not points:
        return None
    pts = np.array(points, dtype=float)
    return {
        "min": [float(pts[:, 0].min()), float(pts[:, 1].min())],
        "max": [float(pts[:, 0].max()), float(pts[:, 1].max())],
    }


def dilate_mask(mask, radius):
    if radius <= 0:
        return mask.astype(bool)
    r = int(math.ceil(radius))
    y, x = np.ogrid[-r:r + 1, -r:r + 1]
    struct = (x * x + y * y) <= radius * radius
    return binary_dilation(mask.astype(bool), structure=struct)


def global_bbox(points_list):
    all_pts = []
    for pts in points_list:
        if pts:
            all_pts.extend(pts)
    if not all_pts:
        return None
    arr = np.array(all_pts, dtype=float)
    return {
        "xmin": float(arr[:, 0].min()),
        "ymin": float(arr[:, 1].min()),
        "xmax": float(arr[:, 0].max()),
        "ymax": float(arr[:, 1].max()),
    }


def rasterize_to_bbox(points, bbox_dict, grid_size=200, brush_radius=0):
    pts = np.array(points, dtype=float)
    if pts.size == 0:
        return None, None
    xmin = bbox_dict["xmin"]
    ymin = bbox_dict["ymin"]
    xmax = bbox_dict["xmax"]
    ymax = bbox_dict["ymax"]
    if xmax == xmin:
        xmax = xmin + 1.0
    if ymax == ymin:
        ymax = ymin + 1.0
    w = grid_size
    h = int(round(grid_size * (ymax - ymin) / (xmax - xmin))) if xmax != xmin else grid_size
    h = max(h, 1)
    scale_x = (w - 1) / (xmax - xmin)
    scale_y = (h - 1) / (ymax - ymin)
    scale = min(scale_x, scale_y)
    grid_brush = brush_radius * scale
    mask = np.zeros((h, w), dtype=bool)
    for x, y in pts:
        gx = int((x - xmin) * scale)
        gy = int(h - 1 - (y - ymin) * scale)
        gx = max(0, min(w - 1, gx))
        gy = max(0, min(h - 1, gy))
        mask[gy, gx] = True
    if brush_radius > 0:
        mask = dilate_mask(mask, grid_brush)
    info = {
        "xmin": float(xmin), "ymin": float(ymin),
        "xmax": float(xmax), "ymax": float(ymax),
        "width": w, "height": h, "scale": float(scale),
    }
    return mask, info


def detect_blind_spots(union_mask, bbox_dict, min_area_ratio=0.002):
    blind_mask = ~union_mask
    labeled, num_features = label(blind_mask)
    if num_features == 0:
        return []
    total_pixels = union_mask.shape[0] * union_mask.shape[1]
    min_area = int(total_pixels * min_area_ratio)
    xmin = bbox_dict["xmin"]
    ymin = bbox_dict["ymin"]
    xmax = bbox_dict["xmax"]
    ymax = bbox_dict["ymax"]
    w = union_mask.shape[1]
    h = union_mask.shape[0]
    scale_x = (w - 1) / (xmax - xmin) if xmax != xmin else 1.0
    scale_y = (h - 1) / (ymax - ymin) if ymax != ymin else 1.0
    blind_spots = []
    for lbl in range(1, num_features + 1):
        region = (labeled == lbl)
        area = int(region.sum())
        if area < min_area:
            continue
        ys, xs = np.where(region)
        cy_grid = float(ys.mean())
        cx_grid = float(xs.mean())
        cx_world = xmin + (cx_grid / scale_x)
        cy_world = ymin + ((h - 1 - cy_grid) / scale_y)
        bbox_world = None
        if len(xs) > 0 and len(ys) > 0:
            x0 = xmin + (xs.min() / scale_x)
            x1 = xmin + (xs.max() / scale_x)
            y0 = ymin + ((h - 1 - ys.max()) / scale_y)
            y1 = ymin + ((h - 1 - ys.min()) / scale_y)
            bbox_world = {
                "min": [round(float(x0), 2), round(float(y0), 2)],
                "max": [round(float(x1), 2), round(float(y1), 2)],
            }
        blind_spots.append({
            "center": [round(cx_world, 2), round(cy_world, 2)],
            "area_pixels": area,
            "area_ratio": round(area / total_pixels, 4),
            "bbox": bbox_world,
        })
    blind_spots.sort(key=lambda s: s["area_pixels"], reverse=True)
    return blind_spots


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


@app.route("/api/analyze", methods=["POST"])
def analyze():
    file_a = request.files.get("file_a")
    file_b = request.files.get("file_b")
    text_a = request.form.get("text_a") or (file_a.read().decode("utf-8") if file_a else None)
    text_b = request.form.get("text_b") or (file_b.read().decode("utf-8") if file_b else None)
    if not text_a or not text_b:
        return jsonify({"error": "Both file_a and file_b are required"}), 400
    try:
        grid_size = int(request.form.get("grid_size", 200))
        brush_mm = float(request.form.get("brush_mm", 0))
    except ValueError:
        grid_size, brush_mm = 200, 0.0

    points_a = parse_any(text_a)
    points_b = parse_any(text_b)
    if not points_a or not points_b:
        return jsonify({"error": "Could not parse one or both files. "
                                 "Expected CSV with x,y columns or text with pairs like (x,y)."}), 400

    shared_bbox = global_bbox([points_a, points_b])
    if shared_bbox is None:
        return jsonify({"error": "Empty paths"}), 400

    mask_a, info_a = rasterize_to_bbox(points_a, shared_bbox, grid_size=grid_size, brush_radius=brush_mm)
    mask_b, info_b = rasterize_to_bbox(points_b, shared_bbox, grid_size=grid_size, brush_radius=brush_mm)
    if mask_a is None or mask_b is None:
        return jsonify({"error": "Empty path"}), 400

    common_h = mask_a.shape[0]
    common_w = mask_a.shape[1]

    intersection = np.logical_and(mask_a, mask_b)
    union = np.logical_or(mask_a, mask_b)
    overlap_pixels = int(intersection.sum())
    union_pixels = int(union.sum())
    total_pixels = common_h * common_w
    overlap_ratio = (overlap_pixels / union_pixels) if union_pixels > 0 else 0.0
    coverage_ratio = (union_pixels / total_pixels) if total_pixels > 0 else 0.0
    covered_by_a = int(mask_a.sum())
    covered_by_b = int(mask_b.sum())

    blind_spots = detect_blind_spots(union, shared_bbox)

    result = {
        "id": uuid.uuid4().hex[:8],
        "robot_a": {
            "name": request.form.get("name_a", "robot_a"),
            "point_count": len(points_a),
            "bbox": bbox(points_a),
            "covered_pixels": covered_by_a,
        },
        "robot_b": {
            "name": request.form.get("name_b", "robot_b"),
            "point_count": len(points_b),
            "bbox": bbox(points_b),
            "covered_pixels": covered_by_b,
        },
        "grid": {
            "width": common_w, "height": common_h,
            "brush_mm": brush_mm,
            "shared_bbox": shared_bbox,
        },
        "metrics": {
            "overlap_pixels": overlap_pixels,
            "union_pixels": union_pixels,
            "total_pixels": total_pixels,
            "overlap_ratio": round(overlap_ratio, 4),
            "coverage_ratio": round(coverage_ratio, 4),
            "overlap_percent": round(overlap_ratio * 100, 2),
            "coverage_percent": round(coverage_ratio * 100, 2),
        },
        "paths": {
            "robot_a": points_a,
            "robot_b": points_b,
        },
        "blind_spots": blind_spots,
    }
    return jsonify(result)


@app.route("/api/samples", methods=["GET"])
def list_samples():
    samples = defaultdict(list)
    if not os.path.isdir(SAMPLE_DIR):
        return jsonify({"files": []})
    for name in sorted(os.listdir(SAMPLE_DIR)):
        p = os.path.join(SAMPLE_DIR, name)
        if not os.path.isfile(p):
            continue
        key = "robot_b" if "b" in name.lower() or "robot2" in name.lower() else "robot_a"
        samples[key].append({"name": name, "content": open(p, "r", encoding="utf-8").read()})
    return jsonify({"files": dict(samples)})


@app.route("/api/samples/<path:name>", methods=["GET"])
def get_sample(name):
    p = os.path.join(SAMPLE_DIR, name)
    if not os.path.isfile(p):
        return jsonify({"error": "not found"}), 404
    return send_from_directory(SAMPLE_DIR, name)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    app.run(host="0.0.0.0", port=port, debug=False)
