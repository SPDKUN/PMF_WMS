"""实体抽取单元测试（不依赖 Neo4j）。"""
from app import extractor


TEXT = (
    "WMS仓储管理系统规定：仓库管理员在入库前必须核对采购订单与供应商送货单，确认商品数量和质量。"
    "质检员对到货商品进行质量检验，不合格商品放入退货区。"
    "库存盘点每月一次，盘点差异需上报仓储主管；冷库温度应保持在2-8摄氏度，湿度不超过75%。"
)


def test_extract_entities_contains_wms_terms():
    entities = extractor.extract_entities(TEXT)
    names = {entity.name for entity in entities}
    for expected in ("WMS", "仓储", "入库", "库存", "盘点", "质检员", "质量检验", "冷库", "温度", "湿度"):
        assert expected in names, f"缺少实体 {expected}，实际：{sorted(names)}"
    assert all(len(name) >= 2 for name in names)


def test_extract_entities_filters_stopwords_numbers_punctuation():
    entities = extractor.extract_entities(TEXT)
    names = {entity.name for entity in entities}
    for bad in ("的", "进行", "每月", "2", "8", "75", "2-8", "。", "：", "必须"):
        assert bad not in names, f"不应抽取出 {bad}"
    # 所有实体都必须带合法词性
    for entity in entities:
        assert entity.type in extractor.ALLOWED_POS


def test_entity_id_is_stable_and_kb_scoped():
    id_a1 = extractor.make_entity_id(1, "库存")
    id_a2 = extractor.make_entity_id(1, "库存")
    id_b = extractor.make_entity_id(2, "库存")
    assert id_a1 == id_a2
    assert id_a1 != id_b
    assert id_a1.startswith("e") and len(id_a1) == 17


def test_split_units():
    units = extractor.split_units("第一句。第二句！第三句？第四句；第五句\n第六句")
    assert units == ["第一句", "第二句", "第三句", "第四句", "第五句", "第六句"]


def test_cooccurrence_within_sentence():
    chunks = [
        {"chunk_id": "1-c0", "index": 0, "text": "库存盘点需要仓库主管确认。"},
        {"chunk_id": "1-c1", "index": 1, "text": "冷库温度由温湿度记录仪监控。"},
    ]
    result = extractor.extract_document(chunks)
    assert result.total_units == 2
    assert len(result.entities) >= 5
    assert len(result.pair_weights) >= 2
    # 同一句内实体两两成边，权重至少 1，且 key 有序（无方向）
    for (a, b), weight in result.pair_weights.items():
        assert a <= b
        assert weight >= 1
    entity_rows, pair_rows = result.rows(7)
    assert all(row["kb_id"] == 7 for row in entity_rows)
    assert {row["source"] for row in pair_rows} <= {row["entity_id"] for row in entity_rows}


def test_cooccurrence_weight_accumulates_across_sentences():
    text = "库存盘点由仓库主管组织。库存盘点后需要上报。"
    result = extractor.extract_document([{"chunk_id": "1-c0", "index": 0, "text": text}])
    # 两个句子都会产生 库存-盘点、库存-仓库 等共现，权重累计 > 1
    assert any(weight >= 2 for weight in result.pair_weights.values()), result.pair_weights


def test_query_terms_include_entities():
    terms = extractor.query_terms("入库流程和质量检验要求是什么")
    for expected in ("入库", "流程", "质量检验"):
        assert expected in terms, f"缺少查询词 {expected}：{terms}"
    assert all(" " not in term for term in terms)


def test_query_terms_filters_stopwords():
    terms = extractor.query_terms("这个和那个是什么")
    assert "这个" not in terms
    assert "什么" not in terms


def test_pos_label_mapping():
    assert extractor.pos_label("n") == "名词"
    assert extractor.pos_label("eng") == "英文"
    assert extractor.pos_label("unknown") == extractor.DEFAULT_POS_LABEL
