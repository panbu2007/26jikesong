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
})


def normalize_utterance(text: str) -> str:
    text = normalize("NFKC", text).translate(COMMAND_CHARS).strip()
    # Some audio completions space out every Han character, including those inside title brackets.
    text = re.sub(r"(?<=[\u3400-\u9fff《》])\s+(?=[\u3400-\u9fff《》。、,.!?])", "", text)
    text = text.replace("关掉", "关闭")
    text = re.sub(r"邓子棋|凳子[骑起]", "邓紫棋", text)
    text = re.sub(r"(放一?[首手]\s*)情天(?=$|[\s,.。!?！？]|听听|吧)", r"\1晴天", text)
    return re.sub(r"放手(?=\s*(?:晴天|稻香|泡沫|光年|喜欢你|后会无期|歌|音乐|一首|《))", "放首", text)
