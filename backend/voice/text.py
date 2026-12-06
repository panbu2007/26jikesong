"""Normalize the speaker's command vocabulary while preserving arbitrary song titles."""
import re
from unicodedata import normalize


COMMAND_CHARS = str.maketrans({
    "現": "现", "臨": "临", "時": "时", "後": "后", "書": "书", "給": "给", "鄧": "邓",
    "騎": "骑", "傑": "杰", "倫": "伦", "純": "纯", "樂": "乐", "專": "专", "計": "计",
    "關": "关", "閉": "闭", "調": "调", "換": "换", "剛": "刚", "歡": "欢", "會": "会",
    "無": "无", "聽": "听", "聲": "声", "開": "开", "繼": "继", "續": "续", "暫": "暂",
    "靜": "静", "點": "点", "鐘": "钟", "習": "习", "學": "学", "讀": "读", "寫": "写",
    "鋼": "钢", "請": "请", "這": "这", "節": "节", "輕": "轻", "層": "层", "疊": "叠",
    "詞": "词", "風": "风", "間": "间", "燈": "灯", "電": "电", "遊": "游", "戲": "戏",
    "搖": "摇", "滾": "滚", "隊": "队", "謠": "谣", "說": "说", "饒": "饶", "靈": "灵",
    "藍": "蓝", "趙": "赵", "陳": "陈", "愛": "爱", "龍": "龙", "讓": "让", "碼": "码", "來": "来",
    "買": "买", "適": "适", "鬆": "松", "緩": "缓",
})

SONG_CLASSIFIER = re.compile(r"《[^》]*》|(?P<verb>播放|[换下来放点听])(?P<count>一?)[手首]|点播|播放")
REQUEST_PREFIX = r"^(?P<prefix>(?:(?:麻烦|请|给我|帮我|我想|现在|临时|再))*)"


def normalize_utterance(text: str) -> str:
    text = normalize("NFKC", text).translate(COMMAND_CHARS).strip()
    # Some audio completions space out every Han character, including those inside title brackets.
    text = re.sub(r"(?<=[\u3400-\u9fff《》])\s+(?=[\u3400-\u9fff《》。、,.!?])", "", text)
    text = text.replace("关掉", "关闭")
    text = re.sub(r"邓子棋|凳子[骑起]", "邓紫棋", text)
    # The first song selector introduces the title. Leave subsequent 手 characters in the name alone.
    selector = SONG_CLASSIFIER.search(text)
    if selector and selector["verb"] and selector[0].endswith("手"):
        count = "一" if selector["verb"] in "换下" else selector["count"]
        text = text[:selector.start()] + selector["verb"] + count + "首" + text[selector.end():]
    text = re.sub(REQUEST_PREFIX + r"[买拿](?=一?首)", r"\g<prefix>来", text)
    text = re.sub(REQUEST_PREFIX + r"[那哪](?=一?首(?:适合|好听|安静|温柔|轻快|放松|助眠|深夜|夜晚|晚上|提神|舒缓))",
                  r"\g<prefix>来", text)
    return re.sub(r"(放一?首\s*)情天(?=$|[\s,.。!?！？]|听听|吧)", r"\1晴天", text)
