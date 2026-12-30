# 汐光大道 · FOLIO 整楼样板

本目录只负责既有地块 3 的建筑结构。快照对应 Prestige，正式厂商名由地块数据提供。不要把名称写死或将整楼作为其他厂商的默认模版。

## 资产边界

| 文件 | 内容 |
| --- | --- |
| `sections.py` | 以米为单位的板轮廓、转角切线、外法线、窗框扫掠、贴面与材质槽 |
| `storeys.py` | 四层退台、屋顶灯亭、六道石柱、窗洞与窗后短景深 |
| `portico.py` | 门头立体字、旧雨棚的肋条、门厅内侧、柱边格架、转角橱窗、后排书架 |
| `roof.py` | 采光顶、压顶、女儿墙、设备基座、风机与展框结构 |
| `bake.py` | Blender BVH 离线接触遮蔽，写入顶点颜色，排除透明件和发光件 |
| `build.py` | 从截面生成可编辑网格，导出楼体，然后装入已有首层模块，保存 `folio.blend` |
| `proof.py` | 重新导入发行用 GLB，以记录的 Three.js 相机生成线框、完整灰模和隐藏玻璃的补充图 |

运行文件为 `static/quarter/assets/folio/house.glb`。复用 `assets/promenade/threshold.glb`、`folio-vault.glb`、`folio-shelf.glb`，后者沿局部 X 偏移 −4.5175 米。三者不再次写入楼体 GLB。打开 `folio.blend` 可在四个集合中分别检查网格。材质的最终微表面、探针、灯效由 Three.js 绑定。Blender 中的纯色材质只作编辑预览。

- 局部原点在旧门槛，+X 顺街，+Y 向上，+Z 朝广场。Blender 编辑坐标为 (X, −Z, Y)，当前地块的 Three.js 世界坐标为 (28 − Z, Y, −23 + X)。门槛对应 (28, 0, −23)，落点在 (17, 1.72, −22.4) 附近。
- 楼体 17 个网格按 `folio-house_<base|middle|near>_<slot>` 分组。平面 UV 按米投射，书脊单独展开到既有压印图集。玻璃有前后面和封边，运行仅绘制正面以控制混合。独立铜框、密封条、真实退深和短窗景负责几何遮挡。门厅末端封闭。
- `base` 35,132 个三角面。中景再加 85,528，近景再加 6,500。按楼体包围盒距离，近景进入 26 米、退出 32 米，中景进入 68 米、退出 79 米。预加载与预编译由 `promenade/index.js` 管理。楼体丢失时保留原有西向门廊、原背板和旧的程序化高层。缺少首层必需模块则回到旧建筑。
- 共用 `tools/promenade/profiles.py` 的网格和 GLB 导出逻辑。没有修改公共导出器。没有下载新贴图或额外模型，依赖的现有 CC0 表面与授权记录见 [街角制作说明](../promenade/README.md) 和 [时城来源文件](../../static/quarter/CREDITS.md)。

## 在项目根目录重建

实测 Blender 4.3.2。路径以项目现有便携版本为例。重建会覆盖本目录的 `folio.blend` 和运行用 `house.glb`，手工改模前请另存并同步回对应的建模脚本。

```powershell
$blender = '.cache\arc\blender\blender-4.3.2-windows-x64\blender.exe'
& $blender -b --factory-startup --python-exit-code 1 -P tools/folio/build.py
node --test tests/test_folio.mjs tests/test_promenade.mjs tests/test_city_atlas.mjs tests/test_quarter_core.mjs
```

共享首层模块必须已经存在。无需访问数据库、材质站或网络 API。完整楼体的四个 GLB 合计 197,734 个三角面。默认构建只写开发目录。

## 相机和灰模复验

```powershell
& $blender -b --factory-startup -t 8 --python-exit-code 1 -P tools/folio/proof.py -- data/exports/folio-1214/after/run.json data/exports/folio-recheck portrait,oblique,section,detaildoor,front,portal,roof,lintel,nook 1664 14 wire,clay,open
```

相机文件必须包含对应的 `film-机位名`、世界位置、四元数、宽高比、FOV 和列主序投影矩阵。脚本把局部系转换为 Blender 坐标，独立计算投影、相机姿态和可见物体包围盒角点的像素偏差。线框使用 Cycles 的 Wireframe 节点展示导出网格。完整灰模所有物体共用一个中性材质，连玻璃都不透明。仅补充的 `open` 隐藏玻璃，不改变几何或相机。页面中的运行图来自时城实际渲染。

## 复用与验收

优先复用 `Elevation` 的框、截面和 `Plate` 的板带、收边与转角，具体柱距、轮廓、开口、屋顶与招牌由每栋自己的结构决定。若未来更改地块朝向，需重新计算入口遮挡、灯光局部坐标和接近路线。

每轮查看整楼、迎街正面、门槛两侧、上层窗、屋顶和地图落点。检查真实厚度、三角形绕序、UV 退化、构件接缝、探针反馈、质量切换、资源释放和回退。测试中的线段穿透抽查与预算是本样板的回归保护，不能单独证明美术质量。具体结果见 [本轮报告](../../data/exports/folio-1214/REPORT.md)。
