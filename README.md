# 扫地机路径重合度分析

分别存放两个机器人导出的坐标路径文件（CSV 或 TXT），后端计算两个路径的重合面积比例，前端用 Canvas 将两条路径重叠绘制。

## 目录结构

```
u3/
├── backend/        # Flask 后端：文件解析、坐标对齐、重合度计算
│   ├── app.py
│   └── requirements.txt
├── frontend/       # 纯前端：Canvas 可视化
│   ├── index.html
│   └── app.js
└── samples/        # 示例路径文件（可选）
    ├── robot_a.csv
    └── robot_b.csv
```

## 接口约定

### `POST /api/analyze`

请求 `multipart/form-data`:
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| file_a | file | 机器人 A 路径文件（CSV/TXT） |
| file_b | file | 机器人 B 路径文件 |
| text_a | string | 可替代 file_a 的文本内容 |
| text_b | string | 可替代 file_b 的文本内容 |
| brush_mm | number | 毛刷半径（毫米，用于膨胀膨胀）|
| grid_size | number | 网格分辨率（默认 200）|
| name_a / name_b | string | 机器人名 |

响应 JSON:
```json
{
  "id": "abc12345",
  "robot_a": { "name", "point_count", "bbox", "covered_pixels" },
  "robot_b": { "name", "point_count", "bbox", "covered_pixels" },
  "grid": { "width", "height", "brush_mm" },
  "metrics": {
    "overlap_pixels", "union_pixels", "total_pixels",
    "overlap_ratio", "coverage_ratio",
    "overlap_percent", "coverage_percent"
  },
  "paths": {
    "robot_a": [[x,y], ...],
    "robot_b": [[x,y], ...]
  }
}
```

### `GET /api/samples`
返回 `samples/` 中的示例文件内容。

### `GET /api/health`
健康检查。

## 启动后端

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py
# 监听 http://localhost:5001
```

## 启动前端

```bash
cd frontend
python -m http.server 5173
# 浏览器访问 http://localhost:5173
```

## 文件格式

CSV（带表头或不带表头都支持）：
```
x,y
100,100
200,100
```

TXT（空格 / 逗号 / 分号都可）：
```
100 100
200,100
```
