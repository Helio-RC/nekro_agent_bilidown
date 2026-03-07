# Nekro Agent 插件开发接口
from nekro_agent.api.plugin import NekroPlugin, SandboxMethodType
from nekro_agent.api.schemas import AgentCtx
from nekro_agent.api import core
import aiohttp, asyncio, json, os, re, time, urllib.parse
from hashlib import md5
from pathlib import Path

# --- Bili23核心常量 ---
MIX=[46,47,18,2,53,8,23,32,15,50,10,31,58,3,45,35,27,43,5,49,33,9,42,19,29,28,14,39,12,38,41,13,37,48,7,16,24,55,40,61,26,17,0,1,60,51,30,4,22,25,54,21,56,59,6,63,57,62,11,36,20,34,44,52]
VQ=[127,126,125,120,116,112,100,80,64,32,16]
AQ=[30251,30250,30280,30232,30216]
CM={"auto":20,"avc":7,"h264":7,"hevc":12,"h265":12,"av1":13}
AE={30251:"flac",30250:"ec3",30280:"m4a",30232:"m4a",30216:"m4a"}
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"

class E(Exception): pass

def safe(n:str)->str:
    n=re.sub(r'[\\/:*?"<>|]','_',n)
    return re.sub(r'\s+',' ',n).strip()[:180] or 'untitled'

def fmt(template:str,ctx:dict)->str:
    try: return safe(template.format(**{k:safe(str(v)) for k,v in ctx.items()}))
    except: return safe(str(ctx.get('title','untitled')))

def qpick(av:list,req:str,pri:list)->int:
    av=sorted(set(int(x) for x in av),reverse=True)
    if not av: raise E('no available quality')
    if req=='auto':
        for x in pri:
            if x in av: return x
        return av[0]
    t=int(req)
    if t in av: return t
    lo=[x for x in av if x<=t]
    return lo[0] if lo else av[0]

class C:
    def __init__(self, cookie_str=''):
        self.sess = aiohttp.ClientSession(headers={'User-Agent': UA})
        self.k = None
        self.cookies = self._parse_cookies(cookie_str)   # 解析完整 Cookie 为字典

    def _parse_cookies(self, cookie_str: str) -> dict:
        """解析 'key1=value1; key2=value2' 格式的 Cookie 字符串为字典"""
        cookies = {}
        if not cookie_str:
            return cookies
        for part in cookie_str.split(';'):
            part = part.strip()
            if not part or '=' not in part:
                continue
            key, value = part.split('=', 1)
            cookies[key.strip()] = value.strip()
        return cookies

    async def close(self):
        await self.sess.close()

    async def _ensure_wbi_key(self):
        """异步获取 WBI 密钥（携带 Cookies 以保持登录态）"""
        if self.k:
            return
        async with self.sess.get(
            'https://api.bilibili.com/x/web-interface/nav',
            cookies=self.cookies or None
        ) as resp:
            data = await resp.json()
        nav = data.get('data', {})
        w = nav.get('wbi_img', {})
        a = w.get('img_url', '').rsplit('/', 1)[-1].split('.')[0]
        b = w.get('sub_url', '').rsplit('/', 1)[-1].split('.')[0]
        if not a or not b:
            raise E('cannot get wbi key')
        self.k = (a, b)

    async def sign(self, p):
        """异步签名"""
        await self._ensure_wbi_key()
        
        # 确保 self.k 已被赋值（不为 None）
        assert self.k is not None, "WBI key not initialized"
        s = self.k[0] + self.k[1]
        m = ''.join(s[i] for i in MIX)[:32]
        p['wts'] = int(time.time())
        q = {k: ''.join(ch for ch in str(v) if ch not in "!'()*") for k, v in sorted(p.items())}
        q['w_rid'] = md5((urllib.parse.urlencode(q) + m).encode()).hexdigest()
        return q

    async def r(self, m, u, **kw):
        h = {'User-Agent': UA}
        h.update(kw.pop('headers', {}) or {})
        async with self.sess.request(
            m, u,
            headers=h,
            timeout=20,
            cookies=self.cookies or None,   # 携带完整 Cookies
            **kw
        ) as resp:
            resp.raise_for_status()
            return resp

    async def j(self, u, p=None, h=None, sig=False, path=None):
        p = p or {}
        if sig:
            p = await self.sign(dict(p))
        async with self.sess.get(
            u,
            params=p,
            headers=h,
            timeout=20,
            cookies=self.cookies or None     # 携带完整 Cookies
        ) as resp:
            d = await resp.json()
        if d.get('code', 0) != 0:
            raise E(f"api error {d.get('code')}: {d.get('message') or d.get('msg')}")
        n = d
        for k in (path or []):
            n = n[k]
        return n

    async def expand(self, u: str) -> str:
        h = urllib.parse.urlparse(u).netloc.lower()
        if 'b23.tv' in h or 'bili2233.cn' in h:
            async with self.sess.get(u, allow_redirects=True, cookies=self.cookies or None) as resp:
                return str(resp.url)
        return u

async def parse_ctx(c:C,url:str):
    nu=await c.expand(url)
    ep=re.search(r'ep(\d+)',nu,re.I); ss=re.search(r'ss(\d+)',nu,re.I)
    bv=re.search(r'(BV[0-9A-Za-z]+)',nu); av=re.search(r'av(\d+)',nu,re.I)
    if ep or ss:
        p={'ep_id':int(ep.group(1))} if ep else {'season_id':int(ss.group(1))}
        d=await c.j('https://api.bilibili.com/pgc/view/web/season',p,path=['result'])
        eps=[]; di=0; te=int(ep.group(1)) if ep else 0
        for i,e in enumerate(d.get('episodes',[]),1):
            eid=int(e.get('id',0));
            if te and eid==te:di=i-1
            dur=int(e.get('duration',0)); dur=dur//1000 if dur>10000 else dur
            t=(f"E{i:02d}-{e.get('long_title') or e.get('title') or ''}").rstrip('-')
            eps.append({'type':'bangumi','bvid':e.get('bvid',''),'aid':int(e.get('aid',0)),'cid':int(e.get('cid',0)),'ep_id':eid,'title':t,'full':d.get('title',''),'dur':dur,'cover':e.get('cover') or d.get('cover',''),'ref':e.get('share_url') or e.get('link') or f"https://www.bilibili.com/bangumi/play/ep{eid}"})
        if not eps: raise E('no episodes from bangumi url')
        return {'stype':'bangumi','url':url,'norm':nu,'detail':d,'eps':eps,'defi':di}
    if not (bv or av): raise E('unsupported url')
    q=urllib.parse.parse_qs(urllib.parse.urlparse(nu).query); p=1
    try: p=max(1,int((q.get('p') or ['1'])[0]))
    except: pass
    d=await c.j('https://api.bilibili.com/x/web-interface/wbi/view',{'bvid':bv.group(1)} if bv else {'aid':int(av.group(1))},sig=True,path=['data'])
    pages=d.get('pages') or []
    if not pages: raise E('no pages from video url')
    eps=[]
    for i,x in enumerate(pages,1):
        t=d.get('title','untitled') if len(pages)==1 else f"P{i:02d}-{x.get('part') or d.get('title','untitled')}"
        r=f"https://www.bilibili.com/video/{d.get('bvid','')}"+(f"?p={i}" if len(pages)>1 else '')
        eps.append({'type':'video','bvid':d.get('bvid',''),'aid':int(d.get('aid',0)),'cid':int(x.get('cid',0)),'ep_id':0,'title':t,'full':d.get('title',''),'dur':int(x.get('duration',0)),'cover':d.get('pic',''),'ref':r})
    return {'stype':'video','url':url,'norm':nu,'detail':d,'eps':eps,'defi':min(p,len(eps))-1}

async def play(c:C,e:dict,qn:int):
    if e['type']=='video':
        return await c.j('https://api.bilibili.com/x/player/wbi/playurl',{'bvid':e['bvid'],'cid':e['cid'],'qn':qn,'fnver':0,'fnval':4048,'fourk':1},h={'Referer':e['ref']},sig=True,path=['data'])
    return await c.j('https://api.bilibili.com/pgc/player/web/playurl',{'bvid':e['bvid'],'cid':e['cid'],'qn':qn,'fnver':0,'fnval':12240,'fourk':1},h={'Referer':e['ref']},path=['result'])

def stype(d):
    if 'dash' in d: return 'DASH'
    if d.get('durl'): return 'FLV'
    if d.get('durls'): return 'MP4'
    return 'UNKNOWN'

def urls(n):
    r=[]
    for k in ('baseUrl','base_url','url'):
        if n.get(k): r.append(n[k])
    for k in ('backupUrl','backup_url'):
        r.extend(n.get(k,[]))
    return [x for x in r if x]

def audios(dash):
    a=[]; a.extend(dash.get('audio') or [])
    d=(dash.get('dolby') or {}).get('audio')
    if d:
        if isinstance(d,list):
            for x in d: y=dict(x); y['id']=y.get('id') or 30250; a.append(y)
        else:
            y=dict(d); y['id']=y.get('id') or 30250; a.append(y)
    f=(dash.get('flac') or {}).get('audio')
    if f:
        if isinstance(f,list):
            for x in f: y=dict(x); y['id']=y.get('id') or 30251; a.append(y)
        else:
            y=dict(f); y['id']=y.get('id') or 30251; a.append(y)
    return a

plugin = NekroPlugin(
    name="BiliDown",
    module_name="bilidown_plugin",
    description="Bilibili 资源解析与下载。",
    version="1.0.0",
    author="Helio_RC",
    url="https://github.com/Helio-RC/nekro_agent-bilidown"
)

# 插件配置项定义
from nekro_agent.api.plugin import ConfigBase, ExtraField
from pydantic import Field

@plugin.mount_config()
class BiliDownConfig(ConfigBase):
    """
    BiliDown插件配置项：支持文件名模板、默认分辨率、下载限流等。
    """
    filename_template: str = Field(
        default="{title}",
        title="文件名模板",
        description="下载文件的命名模板，可用变量如{title}、{bvid}、{index}等。",
        json_schema_extra=ExtraField(placeholder="{title}").model_dump()
    )
    cookies: str = Field(
        default="",
        title="B站登录凭证 (完整 Cookie)",
        description="从浏览器复制完整的 Cookie 字符串（包含 SESSDATA、buvid3、DedeUserID 等），用于登录账号获取更高清晰度。",
        json_schema_extra=ExtraField(
            is_secret=True,
            is_textarea=True,
            placeholder="粘贴完整的 Cookie 字符串"
        ).model_dump()
    )
    video_quality: str = Field(
        default="auto",
        title="默认视频分辨率",
        description="默认视频清晰度ID，如auto、127、120等。",
        json_schema_extra=ExtraField(placeholder="auto").model_dump()
    )
    audio_quality: str = Field(
        default="auto",
        title="默认音频分辨率",
        description="默认音频清晰度ID，如auto、30280等。",
        json_schema_extra=ExtraField(placeholder="auto").model_dump()
    )
    video_codec: str = Field(
        default="auto",
        title="默认视频编码",
        description="默认视频编码，如auto、avc、hevc、av1等。",
        json_schema_extra=ExtraField(placeholder="auto").model_dump()
    )
    enable_limit: bool = Field(
        default=True,
        title="启用下载限流",
        description="是否启用下载次数限制。",
        json_schema_extra=ExtraField().model_dump()
    )
    limit_mode: str = Field(
        default="both",
        title="限流模式",
        description="选择限流方式：仅每日、仅每时、每日+每时。可选值：'daily', 'hourly', 'both'",
        json_schema_extra=ExtraField(
            overridable=False
        ).model_dump(),
    )  # 可选值：'daily', 'hourly', 'both'
    max_daily_downloads: int = Field(
        default=15,
        title="每日最大下载次数",
        description="每个频道每日允许的最大下载次数。",
        json_schema_extra=ExtraField().model_dump()
    )
    max_hourly_downloads: int = Field(
        default=5,
        title="每小时最大下载次数",
        description="每个频道每小时允许的最大下载次数。",
        json_schema_extra=ExtraField().model_dump()
    )
    enable_merge_streams: bool = Field(
        default=False,
        title="启用音视频合并",
        description="是否使用ffmpeg将DASH流的视频和音频合并为一个MP4文件再发送。",
        json_schema_extra=ExtraField().model_dump()
    )
    enable_cleanup: bool = Field(
        default=True,
        title="启用自动清理",
        description="是否在下载完成后自动清理临时文件（m4a、m4s、mp4等）。",
        json_schema_extra=ExtraField().model_dump()
    )


from nekro_agent.api.plugin import SandboxMethodType
from nekro_agent.api.schemas import AgentCtx

@plugin.mount_sandbox_method(
    method_type=SandboxMethodType.TOOL,
    name="probe",
    description="探测B站资源信息，返回结构化媒体信息。"
)
async def probe(_ctx: AgentCtx, url: str) -> dict:
    """
    探测B站资源信息，返回结构化媒体信息。
    Args:
        url (str): B站视频/番剧/短链等URL
    Returns:
        dict: 结构化媒体信息，结构如下：
            {
                'source_type': str,           # 资源类型（如 'video', 'bangumi'）
                'normalized_url': str,        # 归一化后的URL
                'episode_count': int,         # 分集总数
                'default_episode': int,       # 默认分集序号（从1开始）
                'episodes': [                 # 分集列表
                    {
                        'index': int,        # 分集序号（从1开始）
                        'title': str,        # 分集标题
                        'cid': int,          # 分集cid
                        'ep_id': int,        # 番剧ep_id（普通视频为0）
                        'duration_sec': int  # 时长（秒）
                    }, ...
                ],
                'stream_type': str,           # 流类型（如 'DASH', 'FLV', 'MP4'）
                # DASH流时还包含：
                'video_quality_ids': [int],   # 可用视频清晰度ID列表
                'video_codec_ids': [int],     # 可用视频编码ID列表
                'audio_quality_ids': [int],   # 可用音频清晰度ID列表
                # 其他流类型包含：
                'accept_quality': [int]       # 可用清晰度ID列表
            }
        出错时返回：{'error': str}
    """
    core.logger.info(f"开始探测B站资源，URL: {url}, 频道: {_ctx.from_chat_key}")
    # ---------- 限流统计逻辑 ----------
    now = int(time.time())
    cfg = plugin.get_config()
    chat_key = str(_ctx.from_chat_key)

    # 获取当前统计（框架自动按 chat_key 隔离）
    daily_str = await plugin.store.get(chat_key=chat_key, store_key="limit:daily")
    hourly_str = await plugin.store.get(chat_key=chat_key, store_key="limit:hourly")
    daily_start_str = await plugin.store.get(chat_key=chat_key, store_key="limit:daily_start")
    hourly_start_str = await plugin.store.get(chat_key=chat_key, store_key="limit:hourly_start")

    daily_count = int(daily_str) if daily_str is not None else 0
    hourly_count = int(hourly_str) if hourly_str is not None else 0
    daily_start = int(daily_start_str) if daily_start_str is not None else 0
    hourly_start = int(hourly_start_str) if hourly_start_str is not None else 0

    # 计算当前时间段
    t_struct = time.localtime(now)
    day_start = int(time.mktime((t_struct.tm_year, t_struct.tm_mon, t_struct.tm_mday, 0, 0, 0, 0, 0, 0)))
    hour_start = int(time.mktime((t_struct.tm_year, t_struct.tm_mon, t_struct.tm_mday, t_struct.tm_hour, 0, 0, 0, 0, 0)))

    # 超过起止时间段则重置
    if daily_start != day_start:
        core.logger.debug(f"每日限流重置，旧起始时间: {daily_start}, 新起始时间: {day_start}")
        await plugin.store.set(chat_key=chat_key, store_key="limit:daily", value="0")
        await plugin.store.set(chat_key=chat_key, store_key="limit:daily_start", value=str(day_start))
        daily_count = 0
    if hourly_start != hour_start:
        core.logger.debug(f"每小时限流重置，旧起始时间: {hourly_start}, 新起始时间: {hour_start}")
        await plugin.store.set(chat_key=chat_key, store_key="limit:hourly", value="0")
        await plugin.store.set(chat_key=chat_key, store_key="limit:hourly_start", value=str(hour_start))
        hourly_count = 0

    # 限流判断（统一返回 error 键）
    if cfg.enable_limit:
        mode = getattr(cfg, 'limit_mode', 'both')
        if mode == 'daily':
            if daily_count >= cfg.max_daily_downloads:
                core.logger.warning(f"频道 {chat_key} 已达每日下载上限 {daily_count}/{cfg.max_daily_downloads}")
                return {"error": f"已达每日下载上限({cfg.max_daily_downloads})，请明天再试。"}
        elif mode == 'hourly':
            if hourly_count >= cfg.max_hourly_downloads:
                core.logger.warning(f"频道 {chat_key} 已达每小时下载上限 {hourly_count}/{cfg.max_hourly_downloads}")
                return {"error": f"已达每小时下载上限({cfg.max_hourly_downloads})，请稍后再试。"}
        else:  # both
            if daily_count >= cfg.max_daily_downloads:
                core.logger.warning(f"频道 {chat_key} 已达每日下载上限 {daily_count}/{cfg.max_daily_downloads}")
                return {"error": f"已达每日下载上限({cfg.max_daily_downloads})，请明天再试。"}
            if hourly_count >= cfg.max_hourly_downloads:
                core.logger.warning(f"频道 {chat_key} 已达每小时下载上限 {hourly_count}/{cfg.max_hourly_downloads}")
                return {"error": f"已达每小时下载上限({cfg.max_hourly_downloads})，请稍后再试。"}
    # ---------- 限流逻辑结束 ----------

    c = C(cookie_str=cfg.cookies)   # 限流通过后才创建会话

    try:
        core.logger.debug(f"开始解析URL: {url}")
        x = await parse_ctx(c, url)
        core.logger.debug(f"解析成功，资源类型: {x['stype']}, 分集数: {len(x['eps'])}")
        e = x['eps'][x['defi']]
        d = await play(c, e, 0)
        s = {'source_type': x['stype'], 'normalized_url': x['norm'], 'episode_count': len(x['eps']), 'default_episode': x['defi']+1, 'episodes': [
            {'index': i+1, 'title': k['title'], 'cid': k['cid'], 'ep_id': k['ep_id'], 'duration_sec': k['dur']} for i, k in enumerate(x['eps'])
        ]}
        t = stype(d); s['stream_type'] = t
        if t == 'DASH':
            v = d.get('dash', {}).get('video', []); au = audios(d.get('dash', {}))
            s['video_quality_ids'] = sorted(set(int(i.get('id', 0)) for i in v if i.get('id')), reverse=True)
            s['video_codec_ids'] = sorted(set(int(i.get('codecid', 0)) for i in v if i.get('codecid')))
            s['audio_quality_ids'] = sorted(set(int(i.get('id', 0)) for i in au if i.get('id')), reverse=True)
            core.logger.debug(f"DASH流，视频质量选项: {s['video_quality_ids']}, 音频质量选项: {s['audio_quality_ids']}")
        else:
            s['accept_quality'] = d.get('accept_quality', [])
            core.logger.debug(f"{t}流，可用质量: {s['accept_quality']}")
        await c.close()
        core.logger.info(f"探测成功，资源类型: {x['stype']}, 流类型: {t}, 分集数: {len(x['eps'])}")
        return s
    except Exception as ex:
        core.logger.error(f"探测B站资源失败，URL: {url}, 错误: {str(ex)}", exc_info=True)
        await c.close()
        return {"error": str(ex)}


import aiofiles
from nekro_agent.api import message

async def async_dl(c:C, ul:list, out:Path, ref:str, label:str):
    out.parent.mkdir(parents=True, exist_ok=True)
    last=None
    core.logger.debug(f"开始下载 {label}，输出路径: {out}，镜像数: {len(ul)}")
    for i, u in enumerate(ul, 1):
        try:
            core.logger.debug(f"尝试镜像 {i}/{len(ul)}: {u[:100]}...")
            async with c.sess.get(u, headers={'Referer': ref}) as r:
                r.raise_for_status()
                total_size = r.content_length
                if total_size:
                    core.logger.debug(f"文件大小: {total_size} 字节")
                async with aiofiles.open(out, 'wb') as f:
                    downloaded = 0
                    async for b in r.content.iter_chunked(1024*128):
                        if b:
                            await f.write(b)
                            downloaded += len(b)
                            if total_size and downloaded % (10*1024*1024) == 0:  # 每10MB记录一次
                                percent = (downloaded / total_size) * 100
                                core.logger.debug(f"下载进度 {label}: {downloaded}/{total_size} ({percent:.1f}%)")
            core.logger.info(f"下载成功 {label}: {out}，大小: {downloaded if 'downloaded' in locals() else '未知'} 字节")
            return str(out)
        except Exception as ex:
            core.logger.warning(f"镜像 {i} 下载失败 {label}: {str(ex)}")
            last = ex
    core.logger.error(f"所有镜像下载失败 {label}: {last}")
    raise E(f"all mirrors failed for {label}: {last}")

async def merge_with_ffmpeg(video_path: Path, audio_path: Path, output_path: Path) -> str:
    # 检查输入文件是否存在
    if not video_path.exists():
        raise E(f"视频文件不存在: {video_path}")
    if not audio_path.exists():
        raise E(f"音频文件不存在: {audio_path}")

    core.logger.info(f"开始合并: {video_path} + {audio_path} -> {output_path}")

    # 使用参数列表，避免 shell 注入
    cmd = [
        'ffmpeg',
        '-i', str(video_path),
        '-i', str(audio_path),
        '-c:v', 'copy',
        '-c:a', 'copy',
        '-map', '0:v:0',
        '-map', '1:a:0',
        '-y',
        str(output_path)
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await proc.communicate()

    if proc.returncode != 0:
        error_msg = stderr.decode('utf-8', errors='ignore') if stderr else ''
        core.logger.error(f"ffmpeg合并失败，返回码: {proc.returncode}, 错误: {error_msg[:500]}")
        raise E(f"ffmpeg合并失败: {error_msg[:200]}")

    if not output_path.exists():
        raise E(f"合并后输出文件未生成: {output_path}")

    output_size = output_path.stat().st_size
    core.logger.info(f"合并成功，输出文件: {output_path}, 大小: {output_size} 字节")
    return str(output_path)


async def clean_download_files(output_dir: Path, filename_prefix: str):
    """
    清理下载的临时文件，删除output_dir下面本次运行下载的同名的m4a,m4s,mp4文件。
    
    Args:
        output_dir: 下载目录
        filename_prefix: 文件名前缀（即bn）
    """
    # 检查是否启用自动清理
    cfg = plugin.get_config()
    if not cfg.enable_cleanup:
        core.logger.debug("自动清理已禁用，跳过清理临时文件")
        return
    
    import os
    extensions = ['.video.m4s', '.audio.m4a', '.mp4', '.flv', '.part1.flv', '.part1.mp4']
    files_to_delete = []
    for ext in extensions:
        file_path = output_dir / f"{filename_prefix}{ext}"
        if file_path.exists():
            try:
                os.remove(file_path)
                core.logger.debug(f"已删除临时文件: {file_path}")
                files_to_delete.append(file_path)
            except Exception as e:
                core.logger.warning(f"删除文件失败 {file_path}: {e}")
    
    # 同时检查可能的变体（如 .mp4 对应 FLV/MP4 流）
    for ext in ['.flv', '.mp4']:
        file_path = output_dir / f"{filename_prefix}{ext}"
        if file_path.exists():
            try:
                os.remove(file_path)
                core.logger.debug(f"已删除临时文件: {file_path}")
                files_to_delete.append(file_path)
            except Exception as e:
                core.logger.warning(f"删除文件失败 {file_path}: {e}")
    
    if files_to_delete:
        core.logger.info(f"清理完成，共删除 {len(files_to_delete)} 个临时文件")
    else:
        core.logger.debug("没有需要清理的临时文件")


# 下载B站视频并发送到当前频道，仅支持视频主文件。
# 所有下载文件强制存储在沙盒安全目录 _ctx.storage_path/downloads 下，output参数已废弃。
@plugin.mount_sandbox_method(
    method_type=SandboxMethodType.TOOL,
    name="download_video",
    description="下载B站视频(仅支持BV号)并自动发送到当前频道，支持音视频分片。所有下载文件存储在沙盒安全目录。"
)
async def download_video(
    _ctx: AgentCtx,
    url: str,
    episode: str = "current",
    video_quality: str = None,
    audio_quality: str = None,
    video_codec: str = None,
    filename_template: str = None
) -> dict:
    """
    下载B站视频并自动发送到当前频道，无需再次send_msg_file。
    所有下载文件强制存储在沙盒安全目录 _ctx.storage_path/downloads 下。
    Args:
        url (str): B站视频/番剧/短链等URL(仅支持BV号)
        episode (str): 分集选择(current/all/1,2,3)
        video_quality (str): 视频质量(auto/具体id)
        video_codec (str): 视频编码(auto/具体id)
        filename_template (str): 文件名模板
    Returns:
        dict: {"success": bool, "file": str, "msg": str}
    """
    core.logger.info(f"开始下载视频，URL: {url}, 频道: {_ctx.from_chat_key}, 分集: {episode}")
    # ---------- 限流统计逻辑 ----------
    now = int(time.time())
    cfg = plugin.get_config()
    chat_key = str(_ctx.from_chat_key)

    # 获取当前统计（框架自动按 chat_key 隔离）
    daily_str = await plugin.store.get(chat_key=chat_key, store_key="limit:daily")
    hourly_str = await plugin.store.get(chat_key=chat_key, store_key="limit:hourly")
    daily_start_str = await plugin.store.get(chat_key=chat_key, store_key="limit:daily_start")
    hourly_start_str = await plugin.store.get(chat_key=chat_key, store_key="limit:hourly_start")

    daily_count = int(daily_str) if daily_str is not None else 0
    hourly_count = int(hourly_str) if hourly_str is not None else 0
    daily_start = int(daily_start_str) if daily_start_str is not None else 0
    hourly_start = int(hourly_start_str) if hourly_start_str is not None else 0

    # 计算当前时间段
    t_struct = time.localtime(now)
    day_start = int(time.mktime((t_struct.tm_year, t_struct.tm_mon, t_struct.tm_mday, 0, 0, 0, 0, 0, 0)))
    hour_start = int(time.mktime((t_struct.tm_year, t_struct.tm_mon, t_struct.tm_mday, t_struct.tm_hour, 0, 0, 0, 0, 0)))

    # 超过起止时间段则重置
    if daily_start != day_start:
        core.logger.debug(f"每日限流重置，旧起始时间: {daily_start}, 新起始时间: {day_start}")
        await plugin.store.set(chat_key=chat_key, store_key="limit:daily", value="0")
        await plugin.store.set(chat_key=chat_key, store_key="limit:daily_start", value=str(day_start))
        daily_count = 0
    if hourly_start != hour_start:
        core.logger.debug(f"每小时限流重置，旧起始时间: {hourly_start}, 新起始时间: {hour_start}")
        await plugin.store.set(chat_key=chat_key, store_key="limit:hourly", value="0")
        await plugin.store.set(chat_key=chat_key, store_key="limit:hourly_start", value=str(hour_start))
        hourly_count = 0

    # 限流判断
    if cfg.enable_limit:
        mode = getattr(cfg, 'limit_mode', 'both')
        if mode == 'daily':
            if daily_count >= cfg.max_daily_downloads:
                core.logger.warning(f"频道 {chat_key} 已达每日下载上限 {daily_count}/{cfg.max_daily_downloads}")
                return {"success": False, "msg": f"已达每日下载上限({cfg.max_daily_downloads})，请明天再试。"}
        elif mode == 'hourly':
            if hourly_count >= cfg.max_hourly_downloads:
                core.logger.warning(f"频道 {chat_key} 已达每小时下载上限 {hourly_count}/{cfg.max_hourly_downloads}")
                return {"success": False, "msg": f"已达每小时下载上限({cfg.max_hourly_downloads})，请稍后再试。"}
        else:  # both
            if daily_count >= cfg.max_daily_downloads:
                core.logger.warning(f"频道 {chat_key} 已达每日下载上限 {daily_count}/{cfg.max_daily_downloads}")
                return {"success": False, "msg": f"已达每日下载上限({cfg.max_daily_downloads})，请明天再试。"}
            if hourly_count >= cfg.max_hourly_downloads:
                core.logger.warning(f"频道 {chat_key} 已达每小时下载上限 {hourly_count}/{cfg.max_hourly_downloads}")
                return {"success": False, "msg": f"已达每小时下载上限({cfg.max_hourly_downloads})，请稍后再试。"}
    # ---------- 限流逻辑结束 ----------

    c = C(cookie_str=cfg.cookies)   # 限流通过后才创建会话

    # 使用官方推荐的插件共享目录
    output_dir = _ctx.fs.shared_path / "downloads"
    output_dir.mkdir(parents=True, exist_ok=True)
    core.logger.debug(f"下载目录: {output_dir}")
    # 读取配置项，参数优先级：调用参数 > 配置项 > 默认
    filename_template = filename_template or cfg.filename_template
    video_quality = video_quality or cfg.video_quality
    audio_quality = audio_quality or cfg.audio_quality
    video_codec = video_codec or cfg.video_codec
    core.logger.debug(f"配置参数 - 文件名模板: {filename_template}, 视频质量: {video_quality}, 音频质量: {audio_quality}, 视频编码: {video_codec}")

    try:    
        core.logger.debug(f"开始解析URL: {url}")
        x = await parse_ctx(c, url)
        core.logger.debug(f"解析成功，资源类型: {x['stype']}, 分集数: {len(x['eps'])}")
        # 分集选择：仅支持单集下载
        if episode == 'current':
            idxs = [x['defi']]
        elif episode.isdigit() or (',' in episode and all(p.strip().isdigit() for p in episode.split(','))):
            idxs = []
            for p in episode.split(','):
                i = int(p.strip()) - 1
                if i < 0 or i >= len(x['eps']):
                    raise E(f'episode out of range: {p}')
                idxs.append(i)
            idxs = sorted(set(idxs))
        else:
            raise E("episode must be 'current' or a comma-separated list of numbers (only first will be used)")
        # 只取第一个分集
        i = idxs[0]
        e = x['eps'][i]
        # 如果 idxs 长度大于1，记录警告
        if len(idxs) > 1:
            core.logger.warning(f"多集下载暂不支持，仅下载第 {i+1} 集")
        bn = fmt(filename_template, {'title': e['title'], 'full_title': e['full'], 'bvid': e['bvid'], 'aid': e['aid'], 'cid': e['cid'], 'ep_id': e['ep_id'], 'index': 1, 'global_index': i+1})
        core.logger.debug(f"生成文件名: {bn}")

        # 先以 qn=0 获取完整流信息
        d = await play(c, e, 0)
        t = stype(d)
        core.logger.info(f"流类型: {t}, 视频标题: {e['title']}")

        if t == 'DASH':
            ds = d.get('dash', {})
            vn = ds.get('video', [])
            an = audios(ds)

            # 根据用户参数选择视频流
            vq = qpick([int(z.get('id', 0)) for z in vn if z.get('id')], video_quality, VQ)
            avail = [int(z.get('codecid', 0)) for z in vn if int(z.get('id', 0)) == vq]
            cset = sorted(set(avail))
            cc = CM.get(video_codec.lower()) if video_codec.lower() in CM else int(video_codec)
            if cc == 20:  # auto 映射为 20，需尝试具体编码
                for pr in (7, 12, 13):
                    if pr in cset:
                        cc = pr
                        break
            if cc not in cset and cset:
                cc = cset[0]
            v = next((z for z in vn if int(z.get('id', 0)) == vq and int(z.get('codecid', 0)) == cc), None)
            if not v:
                raise E('no matching video stream')
            core.logger.debug(f"选择视频流，质量ID: {vq}, 编码ID: {cc}")

            # 根据用户参数选择音频流
            aq = qpick([int(z.get('id', 0)) for z in an if z.get('id')], audio_quality, AQ)
            a = next((z for z in an if int(z.get('id', 0)) == aq), None)
            if not a:
                raise E('no matching audio stream')
            core.logger.debug(f"选择音频流，质量ID: {aq}")

            vf = output_dir / f"{bn}.video.m4s"
            core.logger.info(f"开始下载视频流到: {vf}")
            video_path = await async_dl(c, urls(v), vf, e['ref'], 'video')
            core.logger.info(f"视频下载完成: {video_path}")

            af = output_dir / f"{bn}.audio.{AE.get(aq, 'm4a')}"
            core.logger.info(f"开始下载音频流到: {af}")
            audio_path = await async_dl(c, urls(a), af, e['ref'], 'audio')
            core.logger.info(f"音频下载完成: {audio_path}")

            # 检查是否启用合并
            if cfg.enable_merge_streams:
                try:
                    merged_path = output_dir / f"{bn}.mp4"
                    core.logger.info(f"开始合并音视频流: {video_path} + {audio_path} -> {merged_path}")
                    merged_path_str = await merge_with_ffmpeg(Path(video_path), Path(audio_path), merged_path)
                    sandbox_merged = await _ctx.fs.mixed_forward_file(merged_path_str, file_name=merged_path.name)
                    await c.close()
                    core.logger.info(f"发送合并文件到频道: {sandbox_merged}")
                    await _ctx.send_file(sandbox_merged)
                    # 下载成功，更新统计
                    await plugin.store.set(chat_key=chat_key, store_key="limit:daily", value=str(daily_count+1))
                    await plugin.store.set(chat_key=chat_key, store_key="limit:hourly", value=str(hourly_count+1))
                    core.logger.info(f"下载成功，更新限流统计，每日: {daily_count+1}/{cfg.max_daily_downloads}, 每小时: {hourly_count+1}/{cfg.max_hourly_downloads}")
                    # 清理临时文件
                    await clean_download_files(output_dir, bn)
                    return {"success": True, "file": sandbox_merged, "msg": "合并视频已发送"}
                except Exception as merge_ex:
                    core.logger.error(f"合并失败，回退到单独发送: {str(merge_ex)}", exc_info=True)
                    # 继续执行单独发送逻辑（使用已下载的 video_path 和 audio_path）

            # 未启用合并或合并失败，发送单独的音视频文件
            sandbox_video = await _ctx.fs.mixed_forward_file(video_path, file_name=vf.name)
            sandbox_audio = await _ctx.fs.mixed_forward_file(audio_path, file_name=af.name)
            await c.close()
            core.logger.info(f"发送文件到频道，视频: {sandbox_video}, 音频: {sandbox_audio}")
            await _ctx.send_file(sandbox_video)
            await _ctx.send_file(sandbox_audio)
            # 下载成功，更新统计
            await plugin.store.set(chat_key=chat_key, store_key="limit:daily", value=str(daily_count+1))
            await plugin.store.set(chat_key=chat_key, store_key="limit:hourly", value=str(hourly_count+1))
            core.logger.info(f"下载成功，更新限流统计，每日: {daily_count+1}/{cfg.max_daily_downloads}, 每小时: {hourly_count+1}/{cfg.max_hourly_downloads}")
            # 清理临时文件
            await clean_download_files(output_dir, bn)
            return {"success": True, "file": sandbox_video, "video_file": sandbox_video, "audio_file": sandbox_audio, "msg": "视频和音频已发送"}

        elif t in ('FLV', 'MP4'):
            if video_quality != 'auto' and int(video_quality) != 0:
                d = await play(c, e, int(video_quality))
                # 验证返回的质量是否符合预期
                accept = d.get('accept_quality', [])
                if int(video_quality) not in accept:
                    core.logger.warning(f"请求的质量 {video_quality} 不可用，将使用返回的默认质量")
            durl = d.get('durl') or ([x.get('durl', [{}])[0] for x in d.get('durls', []) if x.get('durl')] if d.get('durls') else [])
            if not durl: raise E('no durl stream')
            ex = 'flv' if t == 'FLV' else 'mp4'
            if len(durl) == 1:
                video_path = output_dir / f"{bn}.{ex}"
                core.logger.info(f"开始下载{t}流到: {video_path}")
                await async_dl(c, urls(durl[0]), video_path, e['ref'], t.lower())
                sandbox_path = await _ctx.fs.mixed_forward_file(video_path, file_name=video_path.name)
                await c.close()
                core.logger.info(f"发送文件到频道: {sandbox_path}")
                await _ctx.send_file(sandbox_path)
                # 下载成功，更新统计
                await plugin.store.set(chat_key=chat_key, store_key="limit:daily", value=str(daily_count+1))
                await plugin.store.set(chat_key=chat_key, store_key="limit:hourly", value=str(hourly_count+1))
                core.logger.info(f"下载成功，更新限流统计，每日: {daily_count+1}/{cfg.max_daily_downloads}, 每小时: {hourly_count+1}/{cfg.max_hourly_downloads}")
                # 清理临时文件
                await clean_download_files(output_dir, bn)
                return {"success": True, "file": sandbox_path, "msg": "视频已发送"}
            else:
                video_path = output_dir / f"{bn}.part1.{ex}"
                core.logger.info(f"开始下载{t}流片1到: {video_path}")
                await async_dl(c, urls(durl[0]), video_path, e['ref'], f"{t.lower()}-part1")
                sandbox_path = await _ctx.fs.mixed_forward_file(video_path, file_name=video_path.name)
                await c.close()
                core.logger.info(f"发送文件到频道: {sandbox_path}")
                await _ctx.send_file(sandbox_path)
                # 下载成功，更新统计
                await plugin.store.set(chat_key=chat_key, store_key="limit:daily", value=str(daily_count+1))
                await plugin.store.set(chat_key=chat_key, store_key="limit:hourly", value=str(hourly_count+1))
                core.logger.info(f"下载成功，更新限流统计，每日: {daily_count+1}/{cfg.max_daily_downloads}, 每小时: {hourly_count+1}/{cfg.max_hourly_downloads}")
                # 清理临时文件
                await clean_download_files(output_dir, bn)
                return {"success": True, "file": sandbox_path, "msg": "视频分片1已发送"}
        else:
            core.logger.error(f"不支持的流类型: {t}")
            await c.close()
            return {"success": False, "msg": f"不支持的流类型: {t}"}
    except Exception as ex:
        core.logger.error(f"下载视频失败，URL: {url}, 错误: {str(ex)}", exc_info=True)
        await c.close()
        return {"success": False, "msg": str(ex)}