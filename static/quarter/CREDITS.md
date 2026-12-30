# 汐光大道 · 资源

建筑轮廓、立面、橱窗、街具、植物枝叶、地景、招牌均在本地绘制或建模。核心厂商楼标沿用本地厂商地块绑定，橱窗装饰店名为场景设计。退台塔冠、玻璃穹顶、喷泉、花树和远景均由本地代码生成。

Three.js r170 与 BufferGeometryUtils.js 来自 https://registry.npmjs.org/three/-/three-0.170.0.tgz ，MIT 许可见 LICENSE。工具模块使用本地相对导入。

Poly Haven 原始资源，CC0 https://polyhaven.com/license

- https://polyhaven.com/a/kloppenheim_06 天空，色调映射 JPG
- https://polyhaven.com/a/asphalt_02 沥青
- https://polyhaven.com/a/pavement_03 砖铺地面
- https://polyhaven.com/a/concrete_wall_004 混凝土
- https://polyhaven.com/a/bark_willow_02 柳树皮，文件在 assets/。已与本地保存的 Poly Haven 文件清单核对三张贴图的 MD5。

以上四种表面各使用 1K JPG 漫反射、OpenGL 法线、粗糙度贴图。材质从项目目录读取，无在线依赖。

海湾广场、低拱桥、枝叶花簇、屋顶采光环、远岸剪影与水面反光由 bay.js、harbor.js、dusk.js 本地生成。远岸仅为非厂商景观。未引入额外模型、第三方贴图或参考图纹理。

## 滨水建筑精修
- rooms.png 与 sakura.png 为本项目使用 OpenAI ImageGen 生成的原创窗景图集和透明樱花枝。静态素材本地随包提供，无运行时生成或外部网络依赖。窗格只表现室外观察到的室内景深。
- 建筑体量、拱廊、檐口、设备层与水面反射由本地 Three.js 几何和着色器生成。保留原有 Poly Haven 和 Three.js 授权信息。

## 广场与主馆
- cypress.png 为使用 OpenAI ImageGen 生成的两株柏树透明图集，使用四片交错弧面表现树冠。flagships.js 与 gardens.js 的建筑和景观由项目原生建模，不引入第三方模型。

## 远岸与立面
coast.png、bays.png 为 OpenAI ImageGen 生成的远岸与建筑窗格纹理。前者由天空与远海共用，后者用于中远景外墙和温室。没有将用户的参考图用作贴图。contact.js 从实际地块和植被位置在内存生成光照图。

## 主馆与广场精修
zelkova.png 是使用 OpenAI ImageGen 生成的透明榉树枝叶纹理。主馆石材剖面、拱石、枝杈与铺装由项目本地几何及着色器生成，无运行时外部请求。
foyer.png 为使用 OpenAI ImageGen 生成的门厅窗景，以原始 3:1 比例展示在门后，不含可进入的室内空间。

## 核心区资产工作流 · 2026-12-13

- atelier.png、roastery.png 为本项目由 OpenAI ImageGen 生成的办公窗景图集与咖啡店背柜，配合实体窗框、店面和展柜使用。没有将参考图用作城市贴图。
- assets/silks.png 为项目使用 OpenAI ImageGen 生成的三联展板图集，供北馆及东馆外墙灯箱使用。它不参与演员或厂商识别。
- assets/plaza-equinox.glb、assets/north-portico.glb、assets/north-lantern.glb、assets/north-loggia.glb、assets/quay-rotunda.glb 为项目原创。由 tools/build_quarter.py 在 Blender 4.3.2 中制作，源场景见 tools/quarter-core.blend。没有引入第三方付费模型。
- GLTFLoader.js 取自 Three.js 0.170.0，MIT 授权见 LICENSE。https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/loaders/GLTFLoader.js 。导入指向目录内相同版本的 Three.js 和 BufferGeometryUtils。
- 石材、路面与金属微表面复用前述 Poly Haven CC0 资源。幕墙、树木与大部分建筑主体沿用时城原有结构。Blender 仅用于资产生产，运行时无需安装。
- 中央喷泉的水面、弧形水束、溢流和散滴由本项目 fountain.js 生成。只复用场景的街景反射与沥青法线中的细纹噪声，无新增外部模型或水纹贴图。

## 东侧样板街角 · 2026-12-14

- `assets/promenade/` 内 10 个 GLB 为项目原创。门组、立面、书架、灯具、铺装、座椅花坛、窄花坛与树木均由项目脚本在 Blender 4.3.2 中建模。可编辑场景和制作说明在 `tools/promenade/`。运行时通过本地 Three.js 与 GLTFLoader 读取，不需要联网或安装 Blender。
- `surfaces/` 中新用的三组 1K JPG 来自 Poly Haven，均为 [CC0](https://polyhaven.com/license)。[Walnut Veneer](https://polyhaven.com/a/walnut_veneer) 由 Jenelle van Heerden 提供，[Marble 01](https://polyhaven.com/a/marble_01) 与 [Rock 01](https://polyhaven.com/a/rock_01) 由 Rob Tuytel 提供。各取漫反射、OpenGL 法线和粗糙度三个通道。Rock 01 用于铺装及基座，局部沿用原有树皮、混凝土与沥青。
- `lumen-back.png` 和 `folio-back.png` 是为这两处橱窗用 OpenAI ImageGen 制作的原创背板。沿用本项目的透明榉树、樱花枝与旧背柜贴图。书封、菜单、玻璃贴字和门楣在本地生成。背板只提供最深层的窗景，门窗、书架、展品、雨棚和绿化由实体网格表现。用户参考图仅供实拍对照。
