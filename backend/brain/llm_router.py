"""The cloud and offline parsers share one validated acoustic command vocabulary."""
import asyncio
import json
import re
from collections.abc import Callable
from enum import StrEnum
from typing import Literal

import httpx
from pydantic import Field, model_validator

from .. import schemas as s
from ..config import Settings
from ..voice.text import normalize_utterance
from .chat_gateway import chat_object

MAX_SAFE_INTEGER = 2**53 - 1  # Counters travel through JavaScript numbers in state snapshots.


class Intent(StrEnum):
    LONG_TERM_PREF = "LONG_TERM_PREF"
    ONE_SHOT_PLAY = "ONE_SHOT_PLAY"
    TUNE_DIMENSION = "TUNE_DIMENSION"
    AMBIENT_CONTROL = "AMBIENT_CONTROL"
    HISTORY_RECALL = "HISTORY_RECALL"
    FOCUS_TIMER = "FOCUS_TIMER"
    QUIET_DUCKING_MODE = "QUIET_DUCKING_MODE"
    PLAYBACK_CONTROL = "PLAYBACK_CONTROL"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"


class RouteDecision(s.Contract):
    intent: Intent
    context_activity: s.Activity | None = None
    light: s.LightLevel | Literal["ANY"] = "ANY"
    persistence: Literal["long_term", "one_shot"] | None = None
    profile: s.SoundTarget | None = None
    track: str | None = Field(default=None, max_length=512)
    custom_query: str | None = Field(default=None, min_length=1, max_length=512, pattern=r"\S")
    track_count: int = Field(default=1, ge=1, le=MAX_SAFE_INTEGER)
    dimension: Literal["ENERGY_UP", "ENERGY_DOWN", "VOCAL_ON", "VOCAL_OFF"] | None = None
    ambient_layer: s.AmbientId | None = None
    enabled: bool | None = None
    action: Literal["PAUSE", "RESUME", "NEXT", "VOLUME_UP", "VOLUME_DOWN", "START", "CANCEL"] | None = None
    seconds: int | None = Field(default=None, gt=0, le=MAX_SAFE_INTEGER)
    reply_tts: str = ""

    @model_validator(mode="after")
    def validate_command(self):
        intent = self.intent
        if intent == Intent.LONG_TERM_PREF:
            if self.custom_query:
                genre = exact_genre(self.custom_query)
                if genre:
                    self.profile, self.custom_query = genre, None
                elif self.profile is None:
                    self.profile = exact_profile(self.custom_query) or "upbeat_pop"
            if self.profile is None:
                raise ValueError("长期偏好需要声场")
            self.persistence = "long_term"
        elif intent == Intent.ONE_SHOT_PLAY:
            if self.profile == "SILENCE" or not (self.profile or self.track or "track_count" in self.model_fields_set):
                raise ValueError("点播需要曲目或声场")
            self.persistence = "one_shot"
        elif intent == Intent.TUNE_DIMENSION and not self.dimension:
            raise ValueError("缺少调音方向")
        elif intent == Intent.AMBIENT_CONTROL:
            if self.enabled is None or (self.enabled and not self.ambient_layer):
                raise ValueError("缺少环境音操作")
        elif intent == Intent.FOCUS_TIMER:
            if self.action not in ("START", "CANCEL") or (self.action == "START" and not self.seconds):
                raise ValueError("缺少计时操作或时长")
        elif intent == Intent.QUIET_DUCKING_MODE and self.enabled is None:
            raise ValueError("缺少模式开关")
        elif intent == Intent.PLAYBACK_CONTROL and self.action not in (
                "PAUSE", "RESUME", "NEXT", "VOLUME_UP", "VOLUME_DOWN"):
            raise ValueError("缺少播控操作")
        self.reply_tts = "" if intent == Intent.OUT_OF_SCOPE else self.reply_tts.strip()[:15]
        return self


ENGLISH_CONTEXT = r"\b(?:when(?:ever)?|while)\s+(?:I(?:'m|\s+am)?\s+)?"
SCENES = (
    (s.Activity.STUDY, rf"看书|读书|阅读|学习|我(?:先)?学|写字|书写|自习|复习|写作业|做题|{ENGLISH_CONTEXT}(?:study|studying|reading|read)\b"),
    (s.Activity.GAMING, rf"游戏|手柄|电竞|{ENGLISH_CONTEXT}(?:gaming|playing games)\b"),
    (s.Activity.CODING, rf"代码|编程|编码|办公|键盘|工作|{ENGLISH_CONTEXT}(?:code|coding|work|working|programming)\b"),
    (s.Activity.RELAX, rf"休息|放松|靠椅|休闲|{ENGLISH_CONTEXT}relax(?:ing)?\b"),
)
# Genre requests play the whole profile. Artist names and titles keep their original search text.
_PROFILE_TERMS = (
    ("rock_band", r"摇滚乐?|乐队|rock", r"邓紫棋|g\.?e\.?m\.?|光年之外|泡沫|五月天"),
    ("folk_acoustic", r"民谣|不插电|原声弹唱|木吉他弹唱|弹唱|folk", r"赵雷|陈粒|宋冬野|喜欢你|后会无期|成都"),
    ("rnb_soul", r"r\s*(?:&|and|n)?\s*b|rhythm and blues|节奏布鲁斯|灵魂乐|soul", r"陶喆|方大同|普通朋友|爱爱爱|特别的人|模特"),
    ("hiphop_rap", r"说唱|饶舌|嘻哈|hip[-‐‑–\s]?hop|rap", r"蛋堡|夏之禹|gai周延"),
    ("upbeat_pop", r"流行(?:音乐|乐)?|pop", r"林俊杰|孙燕姿|李荣浩|陈奕迅|江南|遇见|年少有为|十年"),
    ("piano_calm", r"古典(?:钢琴|音乐)?|钢琴|纯音乐|纯器乐|轻音乐|classical(?: piano)?|piano", r"肖邦|久石让|坂本龙一"),
    ("epic_battle", r"电子(?:音乐|乐)?|电音|edm|synth|electronic|战斗配乐", ""),
    ("acoustic_jazz", r"爵士乐?|蓝调|指弹|木吉他|原声吉他|jazz|blues", ""),
    ("lofi_beats", r"lo[-‐‑–\s]?fi|低保真|chillhop|轻节拍", ""),
    ("SILENCE", r"安静|静音|无声|不要放歌|不放音乐|别放音乐", ""),
)
PROFILES = tuple((profile, f"{genre}|{names}" if names else genre) for profile, genre, names in _PROFILE_TERMS)
PROFILE_PATTERN = re.compile(r"(?<![a-z])(?:" + "|".join(
    f"(?P<{profile}>{pattern})" for profile, pattern in PROFILES
) + r")(?![a-z])", re.I)
DIGITS = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"〇": 0, "两": 2}
NUMBER = r"(?:\d+|[零〇一二两三四五六七八九十百千万]+)"
# Specific listening goals take priority over a time of day, e.g. 深夜助眠.
MOOD_PROFILES = (
    ("piano_calm", r"助眠|冥想|安静|治愈|清晨|舒缓"),
    ("rnb_soul", r"慵懒|微醺|浪漫|律动"),
    ("rock_band", r"提神|振奋|运动|燃一点|带劲"),
    ("upbeat_pop", r"开心|阳光|轻快"),
    ("lofi_beats", r"放松"),
    ("folk_acoustic", r"夜晚|晚上|深夜|夜间|夜里|睡前|温柔|晚风"),
)
MOOD_WORDS = "|".join(words for _, words in MOOD_PROFILES)
MOOD_DESCRIPTION = re.compile(rf"《[^》]*》|(?:最?适合(?:在)?|比较|让人)?(?:{MOOD_WORDS})"
                              r"(?:一点|一些|点)?(?:看书|阅读|学习|写代码|编程|工作)?(?:的时候|时)?(?:听听?)?的?")
SONG_QUESTION = re.compile(r"哪一?首|(?:哪[些个]|什么|有(?:什么|没有)|有(?=适合))(?=[^。！？!?]*(?:歌|音乐|曲))")
MUSIC_VERB = re.compile(rf"(?:播放|点播|换成|换到|放(?!松|慢)|听|来|[点换](?={NUMBER}首|首)|"
                        rf"(?:推荐|挑|选)(?=[^。！？!?]*(?:首|歌|曲|音乐))|{SONG_QUESTION.pattern})(?:上|一曲|{NUMBER}首|首|点儿?)?"
                        r"|\b(?:play|put on|listen to|switch to)\s+(?:some\s+)?", re.I)
HABIT = re.compile(r"以后|今后|每次|总是|习惯|默认|记住|往后|\balways\b|\bfrom now on\b|\bby default\b", re.I)
NAMED_REQUEST = re.compile(rf"^(?:请|给我|帮我|我想|先|临时|现在|这次)*(?:点播|(?:播放|点|放|听|来)(?:一曲|{NUMBER}首|首))")
MUSIC_REQUEST = re.compile(rf"(?:[来放听换选挑](?:{NUMBER}首|首|点)|点播|播放《|推荐(?:首|{NUMBER}首))")
TIME = re.compile(rf"({NUMBER}|半)(个?小时|分钟|分(?!钟)|秒钟?)")
TITLES = r"光年之外|泡沫|江南|遇见|年少有为|特别的人|喜欢你|后会无期"
OFF = r"关掉|关闭|取消|停止|停掉|不要|去掉|撤掉|关了|关上|关.{0,2}声"
BOUNDARY = re.compile(r"天气|气温|百科|新闻|股票|股价|笑话|算术|计算一下|聊聊天|陪我聊|下雨了?[吗没]|会下雨|下不下雨|"
                      r"(?:今天|明天|后天|外面).{0,10}(?:是|会是|是不是)(?:晴天|阴天|多云)|"
                      r"是谁|是什么|什么是|为什么|多大了|几岁|哪年|出生|的历史|多少钱|发明|介绍一下|讲讲|起源于|"
                      r"(?:\d+|[一二三四五六七八九十]+)[加减乘除+\-*/×÷](?:\d+|[一二三四五六七八九十]+)")


def number(value: str) -> int:
    if value.isdecimal():
        return int(value)
    if all(c in DIGITS for c in value):
        return int("".join(str(DIGITS[c]) for c in value))
    total = group = digit = 0
    for c in value:
        if c in DIGITS:
            digit = DIGITS[c]
        elif c == "万":
            total += (group + digit) * 10000
            group = digit = 0
        else:
            group += (digit or 1) * {"十": 10, "百": 100, "千": 1000}[c]
            digit = 0
    return total + group + digit


def activity(text: str) -> s.Activity | None:
    return next((scene for scene, pattern in SCENES if re.search(pattern, text, re.I)), None)


def exact_profile(text: str) -> s.SoundTarget | None:
    match = PROFILE_PATTERN.fullmatch(text.strip())
    return match.lastgroup if match else None


def exact_genre(text: str) -> s.SoundTarget | None:
    return next((p for p, genre, _ in _PROFILE_TERMS
                 if re.fullmatch(rf"(?:{genre})(?:音乐|歌曲|\s+music)?", text.strip(), re.I)), None)


def music_query(subject: str) -> str | None:
    # Keep Latin names, spaces and title punctuation intact for catalogue searches.
    query = subject.strip(" ,，。.!?！、")
    condition = re.search(r"\s+(?:when(?:ever)?|while)\s+", query, re.I)
    if condition and activity(query[condition.start():]):
        query = query[:condition.start()]
    query = re.sub(r"(?:听听|吧)$", "", query).strip()
    query = re.sub(r"的(?:歌曲|歌|音乐)$", "", query).strip(" 《》“”")
    if re.fullmatch(r"(?:什么|哪一?首|哪些|一?首|点)?(?:歌曲?|音乐|曲子)?(?:吗|呢)?", query):
        return None
    return query or None


def selection_mood(request: str, subject: str, has_selector: bool) -> s.ProfileId | None:
    # Without a command or question, accept just a music description such as “安静的音乐”.
    if not has_selector and MOOD_DESCRIPTION.sub("", request).strip(" 。.!?") not in ("歌", "歌曲", "音乐", "曲子"):
        return None
    # An unqualified name immediately following 放首/点播 can itself be a title, e.g. 安静.
    if NAMED_REQUEST.match(request) and not re.search(r"适合|[的听]$|歌|音乐|曲子", subject):
        return None
    description = re.sub(r"《[^》]*》", "", request)
    return next((profile for profile, words in MOOD_PROFILES if re.search(words, description)), None)


def local_route(utterance: str) -> RouteDecision:
    utterance = normalize_utterance(utterance)
    text = re.sub(r"\s+", "", utterance.lower())
    reject = RouteDecision(intent=Intent.OUT_OF_SCOPE)
    habit = HABIT.search(utterance)
    # A correction may mention the previous music before “以后”; search for the requested replacement.
    selector = MUSIC_VERB.search(utterance, habit.end()) if habit else None
    request = utterance[habit.end():] if selector else utterance
    selector = selector or MUSIC_VERB.search(utterance)
    subject = (utterance[selector.end():] if selector else request).strip(" ,，。.!?！、")
    mood = selection_mood(request, subject, selector is not None)
    if mood:
        subject = MOOD_DESCRIPTION.sub(lambda m: m[0] if m[0].startswith("《") else "", subject)
    query = music_query(subject) if selector or mood else None
    matches = [m.lastgroup for m in PROFILE_PATTERN.finditer(request) if not (mood and m.lastgroup == "SILENCE")]
    profile = matches[-1] if matches else mood
    if query and "《" not in utterance and exact_genre(query) not in (None, "SILENCE"):
        query = None
    count = re.search(rf"({NUMBER})首", text)
    requested_count = number(count[1]) if count else 1
    if not 0 < requested_count <= MAX_SAFE_INTEGER:
        return reject
    if not habit and NAMED_REQUEST.match(text) and query and not re.match(r"刚才|刚刚|之前|上一回", query):
        return RouteDecision(intent=Intent.ONE_SHOT_PLAY, profile=None if profile == "SILENCE" else profile,
                             track=query, track_count=requested_count, reply_tts="好，临时点播")
    if BOUNDARY.search(text) and not MUSIC_REQUEST.search(text):
        return reject

    scene = activity(utterance)
    closing = bool(re.search(OFF, text))
    if re.search(r"安静书房|交谈闪避|书房模式|对话闪避", text):
        return RouteDecision(intent=Intent.QUIET_DUCKING_MODE, enabled=not closing,
                             reply_tts="已关闭交谈闪避" if closing else "已开启交谈闪避")
    durations = TIME.findall(text)
    if re.search(r"专注|计时|倒计时|番茄钟", text) or (durations and re.search(r"提醒|叫我|喊我|后休息", text)):
        if closing:
            return RouteDecision(intent=Intent.FOCUS_TIMER, action="CANCEL", reply_tts="计时已取消")
        seconds = 0
        for amount, unit in durations:
            scale = 3600 if "小时" in unit else 60 if "分" in unit else 1
            seconds += scale // 2 if amount == "半" else number(amount) * scale
        if not durations and re.search(r"开启|开始|打开|启动", text):
            seconds = 25 * 60
        if 0 < seconds <= MAX_SAFE_INTEGER:
            work = re.split(r"(?:到点|然后|后)?(?:提醒|叫我|喊我)|后休息", text)[0]
            return RouteDecision(intent=Intent.FOCUS_TIMER, action="START", seconds=seconds,
                                 context_activity=activity(work), reply_tts="专注计时开始")
        return reject
    if re.search(r"刚才|刚刚|之前|方才|上一回|换回", text) and re.search(r"放|听|歌|那首|那曲|换回", text):
        return RouteDecision(intent=Intent.HISTORY_RECALL, context_activity=scene, reply_tts="换回刚才那首")
    layers = list(re.finditer(r"雨声|下雨|篝火|营火|柴火|壁炉|白噪[声音]|环境音|背景音效", text))
    if layers:
        name = layers[-1].group()
        layer = "rain" if name in ("雨声", "下雨") else "campfire"
        if closing and len(layers) > 1 and re.search(r"换成|切到|改成|开启|打开", text[layers[-2].end():]):
            closing = False
        if closing or name not in ("环境音", "背景音效"):
            return RouteDecision(intent=Intent.AMBIENT_CONTROL, enabled=not closing, ambient_layer=None if closing else layer,
                                 reply_tts="环境音已关闭" if closing else ("已叠加雨声" if layer == "rain" else "已点起壁炉"))

    # Only conditions preceding a mood selection bind a preference. A scene inside the
    # description (“来首适合晚上看书的歌”) qualifies the song.
    context = utterance[:selector.start()] if mood and selector else text
    dark = re.search(r"暗光|夜晚|晚上|夜间|夜里|深夜|关灯|黑暗", context)
    bright = re.search(r"亮光|明亮|白天|开灯|亮灯", context)
    light = "DARK" if dark else "BRIGHT" if bright else "ANY"
    temporary = re.search(r"临时|现在|这次|先放|先来|只听", text)
    conditional = scene or dark or bright
    if mood:
        scene = activity(context)
        conditional = (scene or dark or bright) and "时" in context and not SONG_QUESTION.search(request)
    if not profile and re.search(r"不要歌词|无人声", text) and (habit or scene):
        profile = "lofi_beats" if scene == s.Activity.CODING else "piano_calm"
    if (profile or query) and (habit or (conditional and not temporary)):
        return RouteDecision(intent=Intent.LONG_TERM_PREF, context_activity=scene, light=light,
                             profile=profile, custom_query=query if profile != "SILENCE" else None,
                             reply_tts="记住了，保持安静" if profile == "SILENCE" else "已记住听歌偏好")
    if mood:
        return RouteDecision(intent=Intent.ONE_SHOT_PLAY, profile=profile, track=query,
                             track_count=requested_count, reply_tts="好，临时点播")

    for dimension, pattern, reply in (
        ("VOCAL_OFF", r"没人声|无人声|不要.*(?:人声|歌词)|去掉.*(?:人声|歌词)|人声太吵|纯器乐|换成纯音乐", "换成纯器乐"),
        ("VOCAL_ON", r"(?:来|要|加|带|有|换).{0,4}人声", "加一点人声"),
        ("ENERGY_UP", r"轻快|欢快|燃一点|燃些|更燃|高燃|鼓点|节奏.*(?:快|强)|能量.*(?:高|提)", "节奏轻快一点"),
        ("ENERGY_DOWN", r"舒缓|慢一点|慢些|柔和|[轻温]柔一点|放慢|能量.*(?:低|降)", "节奏放缓一点"),
    ):
        if re.search(pattern, text):
            return RouteDecision(intent=Intent.TUNE_DIMENSION, dimension=dimension, reply_tts=reply)

    for action, pattern, reply in (
        ("VOLUME_UP", r"(?:音量|声音).*(?:高|大|加|升)|大声[点些]|调高音量", "音量已调高"),
        ("VOLUME_DOWN", r"(?:音量|声音).*(?:低|小|减|降)|小声[点些]|小点声|轻一点|调低音量", "音量已调低"),
        ("NEXT", r"[下换]一?首|切歌", "换下一首"),
        ("PAUSE", r"暂停|停一下|停播|嘘|别放了|不要放了|静音|安静", "已暂停"),
    ):
        if re.search(pattern, text):
            return RouteDecision(intent=Intent.PLAYBACK_CONTROL, action=action, reply_tts=reply)
    title = re.search(r"《([^》]+)》", utterance) or re.search(TITLES, text)
    track = (title.group(1) if title.lastindex else title.group()) if title else None
    track = query or track
    standalone = exact_genre(utterance) or exact_profile(utterance)
    requested_music = re.search(r"放|播放|点播|听|来|给我|我要|换成|换到|^点|临时", text) or MUSIC_VERB.search(utterance)
    if (profile or track or count) and (standalone or requested_music or text.startswith("《")):
        return RouteDecision(intent=Intent.ONE_SHOT_PLAY, profile=profile, track=track,
                             track_count=requested_count, reply_tts="好，临时点播")
    if re.search(r"播放|继续|恢复|开始放歌", text) or re.fullmatch(
            r"(?:请|给我|帮我|现在|临时)*(?:放|听|来)首?(?:歌|音乐)吧?[。,.!?]*", text):
        return RouteDecision(intent=Intent.PLAYBACK_CONTROL, action="RESUME", reply_tts="继续播放")
    return reject


SYSTEM_PROMPT = (
    "你是桌面音箱的声学路由器。只输出符合下面 schema 的单个 JSON 对象。"
    "根据整句话的目的理解自然口语和听写错字。示例只说明意图，不限制用户的措辞。"
    "播控、环境音、声场调节和专注钟都在你的范围内。“换一手”即换一首，“买一首/拿一首”即来一首。"
    "听歌、选歌、推荐曲目以及按氛围、时段或心情找歌都属于桌面声场，即使没有歌名或歌手，"
    "或问“哪首适合…”“什么歌适合…”，也严禁判为 OUT_OF_SCOPE。"
    "只有脱离音乐和桌面声场的请求，如天气、气温、新闻、百科、算术、讲笑话、日常闲聊问答，才用 OUT_OF_SCOPE，"
    "reply_tts 为空。其余回复为至多15字中文短句。"
    "长期习惯、看书时保持安静等有条件的偏好用 LONG_TERM_PREF，未限定光照用 ANY。"
    "context_activity 只填用户指定的活动，提醒休息中的休息不是指定活动。"
    "按中英文流派选 profile。古典钢琴/classical piano=piano_calm，爵士/jazz=acoustic_jazz，"
    "Lo-Fi/轻节拍=lofi_beats，民谣/folk/不插电=folk_acoustic，R&B/soul=rnb_soul，流行/pop=upbeat_pop，"
    "说唱/hip-hop/rap=hiphop_rap，摇滚/rock=rock_band，电子/EDM=epic_battle，安静偏好=SILENCE。"
    "只指定标准流派时只填 profile。长期点名歌手、歌名或细分风格时，用 custom_query 保留检索词。"
    "例如以后看书给我放邓紫棋用 LONG_TERM_PREF、STUDY、rock_band、custom_query=邓紫棋。"
    "赵雷或喜欢你用 folk_acoustic，陶喆或方大同用 rnb_soul，林俊杰、孙燕姿、江南或遇见用 upbeat_pop。"
    "看书时放王菲的歌用 LONG_TERM_PREF、STUDY、custom_query=王菲，未知流派可用 upbeat_pop。"
    "临时按氛围、时段或心情选歌用 ONE_SHOT_PLAY，直接填最契合的 profile。只有同时点名歌手或曲目才填 track。"
    "夜晚/深夜/睡前/温柔/晚风选 folk_acoustic 或 acoustic_jazz，助眠/冥想/安静/治愈/清晨选 piano_calm，"
    "慵懒/微醺/浪漫/律动选 rnb_soul 或 lofi_beats，提神/振奋/运动/燃一点选 rock_band 或 epic_battle，"
    "开心/阳光/轻快选 upbeat_pop。例如“来首适合夜晚的歌”选 folk_acoustic，“放点深夜助眠的音乐”选 piano_calm，"
    "“有什么适合放松微醺的歌”选 rnb_soul，“写代码太困了来点带劲的”或“来首提神的歌”选 rock_band。"
    "这些都是单次点播，当下的活动和心情可以帮助你选歌。"
    "单说来一首或再来一首可用 ONE_SHOT_PLAY、track_count=1，沿用当前声场。"
    "播放或继续用 PLAYBACK_CONTROL、RESUME，暂停用 PAUSE，下一首或换首用 NEXT。"
    "“声音轻一点”“轻一点”“小点声”用 PLAYBACK_CONTROL、VOLUME_DOWN。"
    "连续调节能量或人声用 TUNE_DIMENSION，“轻柔一点”“温柔一点”用 ENERGY_DOWN。"
    "雨声用 rain，柴火白噪音用 campfire，关闭环境音用 enabled=false。历史回播用 HISTORY_RECALL。"
    "专注计时单位为秒。安静书房交谈闪避开关用 QUIET_DUCKING_MODE。"
    + json.dumps(RouteDecision.model_json_schema(), ensure_ascii=False)
)


class LlmRouter:
    def __init__(self, settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.settings, self.transport = settings or Settings(), transport

    @property
    def remote_enabled(self) -> bool:
        return bool(self.settings.LLM_API_KEY.get_secret_value().strip())

    async def route(self, text: str, on_fallback: Callable[[], None] | None = None) -> RouteDecision:
        if not self.remote_enabled:
            return local_route(text)
        text = normalize_utterance(text)
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}]
        normalized = re.sub(r"\s+", "", text)
        boundary = BOUNDARY.search(normalized)
        local_decision = None
        async with httpx.AsyncClient(timeout=6, transport=self.transport) as client:
            for model in self.settings.llm_model_chain():
                try:
                    async with asyncio.timeout(6):
                        obj = await chat_object(client, self.settings, model, messages)
                    decision = RouteDecision.model_validate(obj)
                except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError, TypeError, IndexError, KeyError) as exc:
                    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (401, 403):
                        break
                    continue
                if boundary and not (NAMED_REQUEST.match(normalized) or MUSIC_REQUEST.search(normalized)):
                    return RouteDecision(intent=Intent.OUT_OF_SCOPE)
                if not boundary and decision.intent == Intent.OUT_OF_SCOPE:
                    local_decision = local_decision or local_route(text)
                    if local_decision.intent != Intent.OUT_OF_SCOPE:
                        continue
                if decision.intent == Intent.LONG_TERM_PREF and not decision.custom_query:
                    decision.custom_query = (local_decision or local_route(text)).custom_query
                return decision
        if on_fallback:
            on_fallback()
        return local_decision or local_route(text)
