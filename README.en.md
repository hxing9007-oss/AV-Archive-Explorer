# 映藏 · YingCang | Intelligent AV Archive and Immersive Exploration Platform

[简体中文](README.md) | English | [日本語](README.ja.md)

**YingCang is a local-first intelligent AV archive and immersive exploration platform for Windows, combining search, cataloging, collections, metadata enrichment and 3D browsing.**  
It supports catalog-code search, performer and studio profiles, categorized collections, automatic metadata enrichment, and multiple browsing experiences, including a 3D galaxy, city exploration and a cinema exhibition hall.

## Features

| Feature | Highlights |
| --- | --- |
| Catalog-code and title search | Search by catalog code, title or keyword, recognize code aliases, and filter by studio, performer, release date and more. |
| Performer center | Manage performer profiles, portraits, stage names and title relationships, and browse works chronologically. |
| Studio archives | Recognize studios and catalog-code prefixes, linking studios, performers and titles. |
| Collections and archive management | Manage personal collections, title tags, metadata status, databases and local caches. |
| Starfield (星穹) | Discover connections between performers and titles through 3D galaxies, star clusters, orbital paths and relationship lines. |
| Chrono City (时城) | Explore studio archives in a 3D city with navigable districts, architecture and spatial displays. The S1 pilot building adds four interior floors (brand lobby, title hall, performer gallery, and series and timeline hall), with local archive filtering, interactive exhibits and floor navigation. |
| Cinema mode | Browse archives through performer exhibition halls, title galleries and timelines; the repository also contains playback-related source code. |
| Intelligent metadata enrichment | Identify catalog codes and query sources according to their supported fields, using identity verification, source routing, caching, error recovery and quality checks to help complete records. |
| Local-first privacy | The application database is separate from the original R18 database. Personal collections, settings, portraits cached locally and original archive materials remain on the local device. |

## Data sources

- **Local R18 database:** Queries catalog codes, titles, performers, release dates, studios and cover-image addresses through a read-only SQLite connection. The separate application database stores collections and custom metadata without writing user data to the original R18 database.
- **R18.dev:** A structured metadata adapter, with version detection, database schema validation and a recoverable update workflow. The original database is not distributed with this repository.
- **Gfriends:** Performer portrait indexing, stage-name and alias matching, identity verification and candidate caching. Public biographical information from Wikipedia provides supplementary metadata.
- **Official studio sources:** Matches verified studios and catalog-code prefixes to their corresponding sources to supplement fields such as title descriptions.
- **Other metadata adapters:** Jav321, JAV123, AVGood, JAVINFO, DMM/FANZA, MGStage, AV-Wiki, FC2, MOODYZ, LibreDMM, Seesaa and others. Some APIs, including DMM and JAVINFO, require users to obtain their own lawful authorization and credentials.
- **Javinizer-related adapters:** The source code references and organizes its multi-source configuration. The presence of historical or optional adapters such as JavLibrary, JavDB and JavBus does not mean they are currently operational or guarantee that all websites remain accessible.

Metadata retrieval prioritizes matching local records and the offline R18 database. It then selects verified sources by studio and catalog-code group, deciding whether enrichment is needed based on missing fields, source health and request time limits. Actual enabled sources depend on configuration. Unified request management supports caching, rate limiting, health checks and robots rules. Users must comply with each source's terms of use, copyright and access restrictions.

## Technology stack

- **Python / FastAPI / SQLite / Pydantic:** Backend, archive management, field validation and task management.
- **curl_cffi / HTTPX / requests / BeautifulSoup4:** Network requests, metadata scraping and HTML parsing.
- **HTML / CSS / JavaScript / Three.js:** Interactive interface, 3D galaxy, Chrono City and exhibition halls.
- **PyWebView / WebView2 / PyInstaller:** Windows desktop shell and packaging.
- **Blender Python / glTF:** 3D architecture and scene modeling and export workflows.
- **Pillow / OpenCC:** Image processing and Chinese/Japanese text normalization components.

```text
app/          Backend, metadata sources and workflows
config/       Default configuration and catalog-code normalization rules
templates/    Page templates
static/       Interaction and 3D scene source code
tools/        Scene modeling and export scripts
tests/        Selected development tests
desktop.py   Windows desktop entry point
```

## Development setup

Designed for Windows 11, with Python 3.12 and Microsoft Edge WebView2 Runtime recommended:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

This repository is a **public source-code snapshot, not a complete release**. It does not include the R18 data package, personal databases, AV videos, title covers, performer portraits, caches, 3D scene GLB files and textures, program icons, Blender project files or packaged builds. Complete scenes, tests and packaging may require you to lawfully obtain the corresponding resources before running them. Full runtime acceptance testing has not been performed. Do not expose the local development service to the public internet.

## Third-party licenses

- Three.js r170, GLTFLoader, BufferGeometryUtils: MIT (`static/quarter/LICENSE`).
- hls.js: Apache 2.0 (`static/vendor/hls.LICENSE`).
- Javinizer contributors: MIT (`third_party/javinizer-go.LICENSE`).
- City-scene asset provenance is documented in `static/quarter/CREDITS.md`, including Poly Haven CC0 materials and original assets. These binary assets are not distributed with this public source snapshot.

The project's own source code has not yet declared an independent open-source license. Third-party licenses do not automatically apply to the whole repository.
