"""实体抽取：jieba 词性标注 + 停用词过滤 + 句子/窗口内共现统计。

抽取规则（契约 v1 第 2 节）：
1. 使用 jieba.posseg 分词并标注词性；
2. 只保留名词性词性与英文：n / nr / ns / nt / nz / ng / nrt / nrfg / vn / eng / j / an；
3. 过滤停用词、纯数字、无中英文的 token，长度必须 >= 2 且 <= MAX_ENTITY_LEN；
4. 按句号/叹号/问号/分号/换行切句；超长句再按逗号/顿号切窗口，窗口内实体两两共现、权重累计；
5. 实体 ID = "e" + sha1(f"{kb_id}|{归一化名称}")[:16]，只由 kb_id + 名称决定，跨文档稳定。
"""
import hashlib
import logging
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import jieba
import jieba.posseg as pseg

from . import config

logger = logging.getLogger(__name__)

# 屏蔽 jieba 首次加载词库的日志噪音
try:
    jieba.setLogLevel(logging.WARNING)
except Exception:  # pragma: no cover - 极老版本 jieba 兼容
    pass

# 允许的 jieba 词性：名词类 + 动名词 + 英文 + 简称 + 名形词
ALLOWED_POS = frozenset(
    {"n", "nr", "ns", "nt", "nz", "ng", "nrt", "nrfg", "vn", "eng", "j", "an"}
)

# 词性 -> 前端展示类别（契约 /v1/graph 示例 category: "名词"）
POS_LABELS = {
    "n": "名词",
    "nr": "人名",
    "ns": "地名",
    "nt": "机构名",
    "nz": "专有名词",
    "ng": "名词性语素",
    "nrt": "音译人名",
    "nrfg": "人名",
    "vn": "动名词",
    "eng": "英文",
    "j": "简称",
    "an": "名形词",
}
DEFAULT_POS_LABEL = "词汇"

# 中文停用词（功能词 + 极高频泛化词，不含仓储业务词）
STOPWORDS = frozenset(
    """
    的 了 和 与 及 或 在 是 有 我 你 他 她 它 我们 你们 他们 她们 它们 这 那 这个 那个 这些 那些
    一个 一些 什么 怎么 怎样 如何 可以 需要 应该 进行 通过 使用 以及 并且 但是 因为 所以 如果 然后
    已经 没有 不是 就是 还是 可能 相关 方面 情况 问题 时候 地方 东西 内容 方式 方法 过程 工作 自己
    大家 其中 其他 其它 以上 以下 之内 之外 之前 之后 同时 此外 另外 例如 比如 主要 重要 一般
    不同 相同 有关 对于 关于 由于 根据 按照 为了 只要 只有 而且 或者 不过 因此 时候 目前 现在
    各项 各类 各种 每个 每天 每月 每年 一律 必须 应当 应该 予以 加以 予以 落实 确保 做好
    """.split()
)

# 英文停用词（eng 词性）
EN_STOPWORDS = frozenset(
    """
    the a an and or of to in on for with is are was were be been being this that these those it its
    as at by from not no yes you your we our they their he she his her i me my do does did done have
    has had will would can could should may might must about into over under than then there here
    what which who whom whose when where why how all any both each few more most other some such
    only own same so too very just also etc via per using used use within without
    """.split()
)

# 句子切分：中文/英文句末标点 + 分号 + 换行
SENTENCE_SPLIT_RE = re.compile(r"[。！？；!?;\n\r]+")
# 超长句窗口切分：逗号、顿号
CLAUSE_SPLIT_RE = re.compile(r"[，,、]+")
# 包含中文或英文字母才算有意义
_MEANINGFUL_RE = re.compile(r"[\u4e00-\u9fffA-Za-z]")
# 纯数字/金额/百分比/区间，如 75、75%、2-8
_NUMBER_RE = re.compile(r"^[0-9０-９.,，%％+\-~/：:]+$")
# 用于查询扩展的连续中文/英文/数字片段
_QUERY_RUN_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]{2,}")


@dataclass
class Entity:
    """一个抽取出的实体（文档内聚合）。"""

    name: str          # 展示名
    type: str          # jieba 词性
    key: str           # 归一化 key（英文小写），用于实体去重/稳定 ID
    count: int = 0     # 在本文档中的出现次数


@dataclass
class ExtractionResult:
    """整篇文档的抽取结果。"""

    entities: Dict[str, Entity] = field(default_factory=OrderedDict)
    pair_weights: Dict[Tuple[str, str], int] = field(default_factory=dict)
    total_units: int = 0   # 参与统计的句子/窗口数

    def rows(self, kb_id: int) -> Tuple[List[dict], List[dict]]:
        """转换为写图数据库的行：实体行 + 共现行（pairs 方向按 entity_id 排序固定）。"""
        entity_rows: List[dict] = []
        key_to_id: Dict[str, str] = {}
        for key, ent in self.entities.items():
            eid = make_entity_id(kb_id, key)
            key_to_id[key] = eid
            entity_rows.append(
                {
                    "entity_id": eid,
                    "name": ent.name,
                    "type": ent.type,
                    "count": int(ent.count),
                    "kb_id": int(kb_id),
                }
            )
        pair_rows: List[dict] = []
        for (key_a, key_b), weight in self.pair_weights.items():
            id_a, id_b = key_to_id[key_a], key_to_id[key_b]
            # 共现无方向：用 entity_id 字典序固定方向，保证重复写入不会产生反向重复边
            source, target = (id_a, id_b) if id_a <= id_b else (id_b, id_a)
            pair_rows.append({"source": source, "target": target, "weight": int(weight)})
        return entity_rows, pair_rows


def pos_label(pos: str) -> str:
    """词性 -> 中文类别（供前端 ECharts 使用）。"""
    return POS_LABELS.get((pos or "").strip(), DEFAULT_POS_LABEL)


def entity_key(name: str, flag: str) -> str:
    """实体归一化 key：英文小写，中文保持原样。"""
    name = (name or "").strip()
    if flag == "eng":
        return name.casefold()
    return name


def make_entity_id(kb_id: int, key: str) -> str:
    """kb_id + 归一化名称 的稳定哈希 ID（跨文档、跨进程稳定）。"""
    digest = hashlib.sha1(f"{int(kb_id)}|{key}".encode("utf-8")).hexdigest()
    return "e" + digest[:16]


def is_valid_token(word: str, flag: str) -> bool:
    """判断 jieba token 是否可作为图谱实体。"""
    if flag not in ALLOWED_POS:
        return False
    w = (word or "").strip()
    if len(w) < config.MIN_ENTITY_LEN or len(w) > config.MAX_ENTITY_LEN:
        return False
    if not _MEANINGFUL_RE.search(w):
        return False
    if _NUMBER_RE.match(w):
        return False
    low = w.casefold()
    if w in STOPWORDS or low in STOPWORDS:
        return False
    if flag == "eng" and low in EN_STOPWORDS:
        return False
    return True


def split_units(text: str) -> List[str]:
    """按句子切分；超长句再按逗号/顿号切窗口。"""
    if not text:
        return []
    units: List[str] = []
    for sentence in SENTENCE_SPLIT_RE.split(text):
        s = sentence.strip()
        if not s:
            continue
        if len(s) > config.SENTENCE_WINDOW_CHARS:
            for clause in CLAUSE_SPLIT_RE.split(s):
                c = clause.strip()
                if c:
                    units.append(c)
        else:
            units.append(s)
    return units


def extract_entities(text: str) -> List[Entity]:
    """从一段文本抽取实体并统计全文出现次数（不做共现）。"""
    merged: "OrderedDict[str, Entity]" = OrderedDict()
    for word, flag in pseg.cut(text or ""):
        if not is_valid_token(word, flag):
            continue
        name = word.strip()
        key = entity_key(name, flag)
        ent = merged.get(key)
        if ent is None:
            merged[key] = Entity(name=name, type=flag, key=key, count=1)
        else:
            ent.count += 1
    return list(merged.values())


def extract_document(chunks: Sequence[dict]) -> ExtractionResult:
    """对文档所有 chunk 做实体抽取与窗口内共现统计。"""
    result = ExtractionResult()
    for chunk in chunks or []:
        text = str((chunk or {}).get("text") or "")
        if not text.strip():
            continue
        for unit in split_units(text):
            result.total_units += 1
            unit_entities: "OrderedDict[str, Entity]" = OrderedDict()
            for word, flag in pseg.cut(unit):
                if not is_valid_token(word, flag):
                    continue
                name = word.strip()
                key = entity_key(name, flag)
                ent = result.entities.get(key)
                if ent is None:
                    ent = Entity(name=name, type=flag, key=key, count=0)
                    result.entities[key] = ent
                ent.count += 1
                if key not in unit_entities:
                    unit_entities[key] = ent
            keys = list(unit_entities.keys())[: config.MAX_ENTITIES_PER_WINDOW]
            if len(keys) < 2:
                continue
            for i in range(len(keys)):
                for j in range(i + 1, len(keys)):
                    a, b = keys[i], keys[j]
                    if a == b:
                        continue
                    pair = (a, b) if a <= b else (b, a)
                    result.pair_weights[pair] = result.pair_weights.get(pair, 0) + 1
    return result


def query_terms(query: str, limit: Optional[int] = None) -> List[str]:
    """把查询文本转成实体匹配候选词（jieba 分词 + 2~6 字滑窗），全部小写。

    滑窗用于兜底 jieba 未成词或领域词切分不一致的情况；匹配时再做包含判断。
    """
    limit = max(1, int(limit or config.MAX_QUERY_TERMS))
    q = (query or "").strip()
    if not q:
        return []
    terms: "OrderedDict[str, str]" = OrderedDict()

    def add(word: str) -> None:
        w = (word or "").strip()
        if len(w) < config.MIN_ENTITY_LEN or len(w) > config.MAX_ENTITY_LEN:
            return
        low = w.casefold()
        if w in STOPWORDS or low in STOPWORDS or low in EN_STOPWORDS:
            return
        if _NUMBER_RE.match(w) or not _MEANINGFUL_RE.search(w):
            return
        terms.setdefault(low, low)

    # 1) jieba 分词（不限词性，避免查询句中的动词性/简称实体漏召回）
    for word, _flag in pseg.cut(q):
        add(word)
    # 2) 连续片段 2~6 字滑窗
    for run in _QUERY_RUN_RE.findall(q):
        length = len(run)
        max_n = min(config.MAX_QUERY_NGRAM, length)
        for n in range(config.MIN_ENTITY_LEN, max_n + 1):
            for i in range(0, length - n + 1):
                add(run[i : i + n])
    return list(terms.values())[:limit]
