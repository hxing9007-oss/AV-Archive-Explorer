# 映藏 · YingCang｜AV 智能资料库与沉浸式探索平台

简体中文 | [English](README.en.md) | [日本語](README.ja.md)

**映藏是一款面向 Windows 的本地 AV 智能资料库与沉浸式探索平台，整合检索、档案、收藏、资料补全和三维空间浏览。**  
它支持番号检索、演员与厂商档案、收藏分类、资料自动补全，以及三维星系、城市漫游和电影展厅等浏览方式。

## 功能与特点

| 功能 | 特点 |
| --- | --- |
| 番号与作品检索 | 支持番号、作品名和关键词检索，识别番号别名，按厂商、演员、发行日期等条件筛选。 |
| 演员中心 | 管理演员资料、头像、艺名与作品关系，按时间线浏览作品。 |
| 厂商档案 | 识别厂商与番号前缀，建立厂商、演员和作品之间的关联。 |
| 收藏与资料管理 | 管理个人收藏、作品标签、资料状态、数据库和本地缓存。 |
| 星穹 | 用三维星系、星团、作品星轨和关系线展示演员及作品之间的联系。 |
| 时城 | 将厂商档案融入三维城市，支持街区漫游、建筑与空间展示；S1 样板建筑加入四层内部导览（品牌大厅、作品厅、演员厅、系列与年表），支持本地档案筛选、交互展板与楼层通行。 |
| 电影模式 | 通过演员展厅、作品画廊和时间线浏览档案；包含播放相关源码。 |
| 智能资料补全 | 按番号识别及来源字段能力查询资料，通过身份核验、来源路由、缓存、错误恢复及质量检测辅助补全。 |
| 本地化与隐私 | 应用数据库和 R18 原库分离，个人收藏、配置、头像缓存与资料原件保存在本地。 |

## 数据来源

- **R18 本地数据库**：利用 SQLite 只读连接查询番号、作品名称、演员、发行时间、厂商及封面地址等字段。应用数据库独立保存收藏和自定义资料，不向 R18 原库写入用户数据。
- **R18.dev**：结构化资料适配器，同时实现版本识别、数据库结构验证及可恢复更新流程。原始数据库不随仓库分发。
- **Gfriends**：演员头像索引、艺名和别名匹配、身份核验与候选缓存；另使用 Wikipedia 的公开人物资料作为补充。
- **厂商官方资料**：利用已验证厂商与番号前缀匹配对应来源，补充作品介绍等字段。
- **其他资料适配器**：Jav321、JAV123、AVGood、JAVINFO、DMM/FANZA、MGStage、AV-Wiki、FC2、MOODYZ、LibreDMM、Seesaa 等。部分 API（如 DMM、JAVINFO）需要使用者自行取得合法授权与凭据。
- **Javinizer 相关适配器**：源码参考并整理其多来源配置。JavLibrary、JavDB、JavBus 等历史或可选适配器的存在不代表当前可用，也不保证所有网站仍可访问。

资料检索优先匹配本地记录和 R18 离线库，随后按厂商及番号分组匹配已验证来源，根据缺失字段、来源健康状态和请求时限选择是否补充。具体启用状态由实际配置决定。统一请求管理支持缓存、限流、状态检测和 robots 规则；使用者应遵守相应来源的使用条款、版权及访问限制。

## 技术栈

- **Python / FastAPI / SQLite / Pydantic**：后端、档案管理、字段验证与任务管理。
- **curl_cffi / HTTPX / requests / BeautifulSoup4**：网络请求、资料爬取与 HTML 解析。
- **HTML / CSS / JavaScript / Three.js**：交互界面、三维星系、时城和展厅。
- **PyWebView / WebView2 / PyInstaller**：Windows 桌面外壳及打包。
- **Blender Python / glTF**：三维建筑与场景建模、导出工作流。
- **Pillow / OpenCC**：图像处理和中日文字规范化相关模块。

```text
app/          后端、资料来源与工作流
config/       默认配置和番号归一化规则
templates/    页面模板
static/       交互与三维场景源码
tools/        场景建模与导出脚本
tests/        筛选后的开发测试
desktop.py   Windows 桌面入口
```

## 开发启动

面向 Windows 11，建议 Python 3.12 和 Microsoft Edge WebView2 Runtime：

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

当前仓库是**公开源码快照，不是完整发行版**。未附带 R18 数据包、个人数据库、AV 视频、作品封面、演员头像、缓存、三维场景 GLB 和贴图、程序图标、Blender 工程及打包产物。完整场景、测试或打包可能需要自行合法补齐相应资源后再运行；未进行完整运行验收。请勿将本地开发服务暴露到公网。

## 第三方许可

- Three.js r170、GLTFLoader、BufferGeometryUtils：MIT（`static/quarter/LICENSE`）。
- hls.js：Apache 2.0（`static/vendor/hls.LICENSE`）。
- Javinizer contributors：MIT（`third_party/javinizer-go.LICENSE`）。
- 城市场景资产来源记载于 `static/quarter/CREDITS.md`，包括 Poly Haven CC0 材质与原创资源；本次公开源码不分发这些二进制素材。

项目自有源码尚未声明独立开源许可证。第三方许可证不自动适用于整个仓库。
