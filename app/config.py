from __future__ import annotations

from project_runtime import PROJECT_ROOT, DEFAULT_DATA_DIR, within_project, core_location

import json
import os
import sys
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit
from urllib.request import getproxies_environment, proxy_bypass_environment

from dotenv import load_dotenv

ROOT = Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent.parent))
load_dotenv(PROJECT_ROOT / '.env')
DATA_ROOT = within_project(os.environ.get('AV_DATA_DIR') or DEFAULT_DATA_DIR)


def normalize_proxy(value: str) -> str:
    value = value.strip()
    if not value:
        return ''
    if value.isdigit():
        if not 1 <= int(value) <= 65535:
            raise ValueError('代理端口应为 1～65535')
        return f'http://127.0.0.1:{int(value)}'
    if '://' not in value:
        value = 'http://' + value
    parts = urlsplit(value)
    if parts.scheme not in {'http', 'https', 'socks5', 'socks5h'} or not parts.hostname:
        raise ValueError('请输入端口或有效的 HTTP / SOCKS5 代理地址')
    try:
        parts.port
    except ValueError as error:
        raise ValueError('代理端口无效') from error
    return value


def validate_base(value: str) -> str:
    value = value.strip().rstrip('/')
    parts = urlsplit(value)
    if parts.scheme not in {'http', 'https'} or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError('资料源地址必须是有效的 HTTP(S) 地址，不含账号、查询参数或片段')
    return value


@dataclass(frozen=True)
class Settings:
    sources: tuple[str, ...] = tuple(x.strip() for x in os.getenv('SOURCES', 'javdb').split(',') if x.strip())
    javbus_base_url: str = os.getenv('JAVBUS_BASE_URL', 'https://www.javbus.com')
    javdb_base_url: str = os.getenv('JAVDB_BASE_URL', 'https://javdb.com')
    proxy: str = os.getenv('PROXY', '')
    request_timeout: float = float(os.getenv('REQUEST_TIMEOUT', '25'))
    request_retries: int = int(os.getenv('REQUEST_RETRIES', '2'))
    delay_min: float = float(os.getenv('DELAY_MIN', '0.08'))
    delay_max: float = float(os.getenv('DELAY_MAX', '0.22'))
    detail_workers: int = int(os.getenv('DETAIL_WORKERS', '8'))
    max_pages: int = int(os.getenv('MAX_PAGES', '10000'))
    online_name_lookup: bool = os.getenv('ONLINE_NAME_LOOKUP', '1').lower() in {'1','true','yes'}
    translation_provider: str = os.getenv('TRANSLATION_PROVIDER', 'bing')
    translation_url: str = os.getenv('TRANSLATION_URL', 'http://127.0.0.1:5000/translate')
    translation_api_key: str = os.getenv('TRANSLATION_API_KEY', '')
    translation_model: str = os.getenv('TRANSLATION_MODEL', 'hy-mt2:1.8b')
    translation_timeout: float = float(os.getenv('TRANSLATION_TIMEOUT', '60'))
    translation_workers: int = int(os.getenv('TRANSLATION_WORKERS','6'))
    translation_interval: float = float(os.getenv('TRANSLATION_INTERVAL','0.12'))
    translation_batch_size: int = int(os.getenv('TRANSLATION_BATCH_SIZE','4'))
    download_images: bool = os.getenv('DOWNLOAD_IMAGES','1').lower() in {'1','true','yes'}
    image_workers: int = int(os.getenv('IMAGE_WORKERS','8'))
    auto_confirm_rules: bool = os.getenv('AUTO_CONFIRM_RULES','0').lower() in {'1','true','yes'}
    timeline_mode: str = 'depth'

    def validated(self) -> 'Settings':
        sources = tuple(dict.fromkeys(self.sources))
        if not sources or any(source not in {'javbus', 'javdb'} for source in sources):
            raise ValueError('至少选择 JavBus 或 JavDB 一个资料源')
        if not 3 <= self.request_timeout <= 120 or not 0 <= self.request_retries <= 5:
            raise ValueError('超时应为 3～120 秒，重试次数应为 0～5')
        if not 0 <= self.delay_min <= self.delay_max <= 10:
            raise ValueError('随机请求间隔应满足 0 ≤ 最小值 ≤ 最大值 ≤ 10 秒')
        if not 1 <= self.detail_workers <= 8 or not 1 <= self.max_pages <= 100000:
            raise ValueError('详情并发应为 1～8，翻页上限应为 1～100000')
        if self.translation_provider not in {'bing','libretranslate','ollama','off'}:
            raise ValueError('请选择本地 Ollama、Bing、LibreTranslate 或关闭翻译')
        if not self.translation_model.strip() or len(self.translation_model)>200 or not 3<=self.translation_timeout<=90:
            raise ValueError('本地翻译模型或超时设置无效')
        if not 1<=self.translation_workers<=12 or not 0.05<=self.translation_interval<=5 or not 1<=self.translation_batch_size<=8:
            raise ValueError('翻译并发应为 1～12，请求间隔为 0.05～5 秒，每批为 1～8 部')
        if not 1<=self.image_workers<=16:
            raise ValueError('图片并发应为 1～16')
        if self.timeline_mode not in {'depth', 'compact'}:
            raise ValueError('时间轴模式无效')
        translation_url=validate_base(self.translation_url)
        if self.translation_provider=='ollama':
            from .local_translation import local_endpoint
            translation_url=local_endpoint(translation_url)
        return replace(self, sources=sources, proxy=normalize_proxy(self.proxy),
                       javbus_base_url=validate_base(self.javbus_base_url), javdb_base_url=validate_base(self.javdb_base_url),
                       translation_url=translation_url)

    def base_url(self, source: str) -> str:
        return self.javbus_base_url if source == 'javbus' else self.javdb_base_url


class SettingsStore:
    def __init__(self, directory: Path):
        self.path = directory / 'settings.json'
        self.lock = RLock()
        values = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {}
        if 'request_delay' in values:
            values.setdefault('delay_min', values['request_delay'])
            values.setdefault('delay_max', max(0.9, values['request_delay']))
        allowed = {f.name for f in fields(Settings)}
        self.value = replace(Settings(), **{k: v for k, v in values.items() if k in allowed}).validated()

    def get(self) -> Settings:
        with self.lock:
            return self.value

    def save(self, values: dict) -> Settings:
        with self.lock:
            value = replace(self.value, **values).validated()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix('.tmp')
            temporary.write_text(json.dumps(asdict(value), ensure_ascii=False, indent=2), encoding='utf-8')
            temporary.replace(self.path)
            self.value = value
            return value


def database_path() -> Path:
    configured=os.getenv('DATABASE_PATH') if not os.getenv('AV_DATA_DIR') else None
    primary=core_location(DATA_ROOT,'library.sqlite3')
    if not configured and primary.parent!=DATA_ROOT and not primary.is_file():
        raise FileNotFoundError('固态硬盘上的正式资料库无法读取，请检查存储路径')
    if DATA_ROOT==DEFAULT_DATA_DIR and not primary.exists() and not configured:
        from storage_migration import ensure_default_storage
        ensure_default_storage()
    if not configured:return primary
    return within_project(configured)


def connection_info(settings: Settings) -> dict[str, str]:
    proxy = settings.proxy
    mode = 'configured'
    if not proxy:
        environment = getproxies_environment()
        target = urlsplit(settings.base_url(settings.sources[0]))
        if proxy_bypass_environment(target.hostname or '', environment):
            return {'mode': 'direct', 'label': '直连（NO_PROXY 匹配）'}
        proxy = environment.get(target.scheme) or environment.get('all') or ''
        mode = 'environment'
    if not proxy:
        return {'mode': 'direct', 'label': '直连（未配置代理）'}
    try:
        parts = urlsplit(proxy if '://' in proxy else 'http://' + proxy)
        host = parts.hostname or '无效地址'
        host = f'[{host}]' if ':' in host else host
        address = f'{parts.scheme}://{host}' + (f':{parts.port}' if parts.port else '')
    except ValueError:
        address = '无效地址'
    return {'mode': mode, 'label': ('配置代理 ' if mode == 'configured' else '环境代理 ') + address}
