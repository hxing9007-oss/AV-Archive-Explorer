# 映藏 · YingCang

> **把馆藏走成一座城。**  
> A local-first media archive and immersive 3D exploration workspace for Windows.

映藏不只是一个列表式作品资料库。它将作品、演出者、厂商、时间和收藏关系组织成可浏览的个人档案，也尝试将这些关系转化为空间：星穹中的关系图、时城中的街区与建筑、电影展厅中的作品画廊。你可以从一个番号、一位演出者或一条时间线出发，探索档案之间的联系。

## 核心能力

| 视角 | 功能 |
| --- | --- |
| **阅览与档案** | 作品编号与关键词检索、演出者资料、收藏、厂商分类、别名归一化、时间线与本地数据库管理 |
| **纪元 / 星穹** | 三维关系视图，将作品和演出者关系转换为星系、星轨与交互探索 |
| **时城** | Three.js 城市漫游、厂商地块、街区、地景与程序化建筑；包含独立场景模块与 Blender 资产生成脚本 |
| **电影模式** | 演出者展厅、作品画廊、时间线、展示与播放相关模块 |
| **资料工作台** | 本地优先的资料查询、字段补全、来源管理、缓存、质量检查、任务进度与可恢复更新 |

## 资料来源与路由

> 本仓库只公开程序源码、默认配置示例及筛选后的测试，不附带任何数据库、个人资料、作品图片或视频。资料来源的列举用于说明实现，不代表对任何站点内容或使用权的承诺。

| 来源/组件 | 源码中的用途 |
| --- | --- |
| R18 本地数据库（r18local） | 通过 SQLite 只读连接匹配番号、片名、演出者关系、发行时间及厂商等结构化字段；图库、封面地址等仅作本地查询与字段核验。R18 原库不写入用户数据，应用数据库独立管理。 |
| R18.dev | 网络结构化资料适配器，并提供当前版本识别、数据结构验证及可恢复更新逻辑；数据包由使用者自行合法取得，本仓库不分发数据包。 |
| Gfriends | 演出者头像索引、确认别名匹配、候选身份校验和本地缓存；不在 Git 仓库中存储头像。Wikipedia 亦用于公开人物资料与头像候选补充。 |
| 厂商官方资料 | 根据已确认厂商与作品前缀匹配来源，用于作品基础信息、介绍等字段；未核实厂商时不直接猜测。 |
| Jav321、JAV123、AVGood、JAVINFO、DMM/FANZA、MGStage、AV-Wiki、FC2、MOODYZ、LibreDMM、Seesaa 等 | 默认配置示例与各类结构化/API/HTML 适配器涉及的来源；用途取决于字段能力及分组。DMM、JAVINFO 等需使用者自行取得合法授权或凭据。 |
| Javinizer 相关适配器 | 参考、整理多来源配置，第三方归属保留在 `third_party/javinizer-go.LICENSE`（MIT）。源码中仍存在历史/可选适配器，例如 JavLibrary、JavDB、JavBus 等；它们不等于当前有效来源。 |

实际作品查询在匹配现有本地记录与可用 R18 离线库之后，按厂商验证和编号分组进入已验证来源，再根据缺失字段、来源健康状态、请求时限等条件决定是否补充。默认配置样例分为商业、特定编号、FC2/特定来源组，运行时还可按用户设置启用或禁用，因此不能将代码中的适配器列表等同于活跃路由。对无可用匹配、访问限制、身份冲突等情况保留诊断信息而不是将不同作品自动合并。

网络请求与 HTML 解析主要使用 **curl_cffi、HTTPX、requests、BeautifulSoup4**，统一请求管理、缓存、限流、状态检测与 robots 规则；不能绕过站点授权、访问规则、版权限制或安全验证。访问外部来源需要使用者自行遵循相应服务的条款。

## 架构与技术栈

- **Python / FastAPI / SQLite**：业务 API、只读原始资料源、应用数据、任务及元数据管理。
- **HTML / CSS / JavaScript / Three.js**：桌面交互、三维关系图、城市和画廊场景。
- **PyWebView + WebView2**：Windows 本地桌面外壳；打包入口使用 PyInstaller。
- **Blender Python / glTF**：场景建筑与网格的建模、导出工作流。
- **Pydantic / Pillow / OpenCC**：数据结构校验、图片处理与语言规范化。

```text
app/               Python 后端、资料适配器与工作流
config/            默认配置及编号归一化规则（非用户配置）
templates/         交互视图模板
static/            交互与三维场景源码
tools/             场景建模及导出脚本
tests/             筛选后的开发测试
desktop.py         Windows 桌面入口
```

## 开发环境

面向 Windows 11，建议 Python 3.12 与 Microsoft Edge WebView2 Runtime。从源码建立独立环境：

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

以上是源代码的开发启动方式，不是已验收的完整发行版。当前公开快照**没有**捆绑 R18 数据库、用户数据、图片缓存、城市 GLB/贴图、`static/app.ico`、大厅背景、可编辑 Blender 场景及构建产物；缺少相应授权资源时，部分场景、图标、测试或打包功能可能无法完整运行。可按 `static/quarter/CREDITS.md`、`static/quarter/WATERFRONT.md` 和 `tools/folio/README.md` 理解资产来源与导出流程，在自行取得合法资源并恢复必要文件后再尝试 `desktop.py` 或构建工具。请勿将本地开发服务器暴露到公共网络。

## 第三方归属

- Three.js r170、GLTFLoader、BufferGeometryUtils：MIT（`static/quarter/LICENSE`）。
- hls.js：Apache 2.0（`static/vendor/hls.LICENSE`）。
- Javinizer contributors：MIT（`third_party/javinizer-go.LICENSE`）。
- 城市场景资产来源与原始项目授权说明保留在 `static/quarter/CREDITS.md`。原项目使用的 Poly Haven CC0 材质与项目原创/生成资源不随本次公开源码快照分发。

项目自有源码尚未声明独立开源许可证，不应将第三方 MIT/Apache 许可误认为整个项目的许可证。

---

**Local first · 资料和身份留在自己的电脑，探索方式由自己定义。**
