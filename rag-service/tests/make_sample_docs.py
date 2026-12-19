"""生成 RAG 验收用样例文档（WMS 制度），产物放在 tests/data/。

用法：
    .venv\\Scripts\\python.exe tests\\make_sample_docs.py

生成：
- wms_inbound.txt        入库管理制度（UTF-8）
- wms_outbound.md        出库管理制度（UTF-8）
- wms_inventory_gbk.txt  盘点管理制度（GBK 编码，验证中文编码兼容）
- wms_quality.docx       质检管理制度（docx）
- wms_temperature.pdf    温湿度管理制度（pdf，需本机存在中文字体 simhei.ttf）
"""

from __future__ import annotations

from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"

INBOUND = """WMS 入库管理制度

一、适用范围
本制度适用于华南中心仓所有供应商到货、调拨入库、退货入库与样品入库作业。

二、入库流程
1. 到货登记：货车到达后，收货员核对供应商送货单与采购订单，2 小时内完成收货登记并生成待检任务。
2. 质检抽样：按质检制度抽样，合格后系统放开上架权限；不合格品进入隔离区。
3. 数量核对：收货员逐箱清点数量，核对品名、规格、批次号与生产日期，发现短少或破损当场拍照并填写异常单。
4. 上架：系统按库位推荐规则生成上架任务，叉车司机在 24 小时内完成上架并回传库位。
5. 系统录入：收货员确认上架数量后，库存状态由“在途”变更为“可用”，并同步更新库存台账。

三、异常处理
- 破损：单箱破损率超过 5% 时整批拒收；未超过 5% 的按实际合格数量入库，破损品放入待处理区。
- 短少：短缺数量超过送货单数量的 2% 时，收货员提交差异报告，由采购部与供应商确认后调整入库数量。
- 无单到货：一律拒收，紧急情况需仓库主管与采购主管双签审批。

四、时限要求
- 待检任务须在到货后 2 小时内创建。
- 当日到货原则上当日完成上架，最迟不超过到货后 24 小时。
- 异常单须在发现后 4 小时内提交，24 小时内关闭或升级。
"""

OUTBOUND = """# WMS 出库管理制度

## 一、适用范围
本制度适用于销售出库、调拨出库、领用出库与退货出库等全部出库作业。

## 二、出库流程
1. 出库单审核：销售订单生成出库单后，由仓库主管审核库存与客户信用，审核通过后下发波次。
2. 拣货：拣货员按波次拣货，使用 PDA 扫描库位条码与商品条码，系统强制校验批次。
3. 复核：复核员核对商品、数量、批次与出库单是否一致，复核不通过退回拣货区重新处理。
4. 打包与装车：按商品特性选择包材，冷链商品使用保温箱并放置冰袋；装车时核对车牌与配送路线。
5. 签收与回单：客户签收后，回单在 48 小时内上传系统，超期未回单的订单进入跟催列表。

## 三、先进先出要求
- 出库必须遵循先进先出（FIFO）原则，系统按批次生产日期升序推荐拣货库位。
- 同一 SKU 存在多批次时，禁止跨批次拣货；因特殊原因需要指定批次出库的，须仓库主管审批。
- 临近保质期商品（剩余保质期不足三分之一）优先出库，并单独标记。

## 四、紧急出库
- 紧急出库需填写紧急出库申请单，经仓库主管审批后执行，优先使用预留库存。
- 紧急出库不得绕过复核环节，复核记录必须完整可追溯。
"""

INVENTORY = """WMS 盘点管理制度

一、盘点类型与周期
1. 月度全盘：每月最后一个工作日对全部库区进行盘点，盘点期间暂停出入库作业。
2. 循环盘点：按库区轮换，每天盘点一个库区，确保每月覆盖全部库位。
3. 专项盘点：贵重品、临期品、差异频发品类每周专项盘点一次。

二、盘点流程
1. 盘点准备：冻结对应库位库存，导出盘点任务单，打印盘点标签并培训盘点人员。
2. 初盘：两人一组，一人读码一人记录，使用 PDA 扫描库位与商品条码，禁止凭记忆填写。
3. 复盘：初盘差异超过 1% 的库位必须由第三方人员复盘，复盘结果与初盘不一致时以复盘为准并重新核对。
4. 差异处理：差异确认后，由仓库主管填写差异说明，报财务与仓储经理审批后调整系统库存。
5. 盘点报告：盘点结束后 3 个工作日内出具盘点报告，说明差异金额、原因分析与改进措施。

三、盘点纪律
- 盘点期间库位处于禁动状态，任何出入库操作必须经盘点负责人书面授权。
- 盘点数据不得人为修改，发现弄虚作假按公司制度处理。
- 盘盈盘亏金额超过 5000 元的，须提交总经理审批。
"""

QUALITY = """WMS 质检管理制度

一、质检范围
所有入库商品到货后须执行来料质检，包括外观、数量、批次、保质期与包装完整性检查；冷链商品增加温度记录核验。

二、抽样规则
- 一般商品按到货箱数的 5% 抽样，且不少于 3 箱；
- 批量大于 500 箱的按 3% 抽样；贵重商品 100% 全检；
- 抽样合格判定采用 AQL 2.5 标准，致命缺陷（如变质、污染）零容忍。

三、不合格处理
- 轻微不合格：挑选使用，合格品入库，不合格品退回供应商或报废。
- 严重不合格：整批拒收，填写不合格品报告，4 小时内通知采购部与供应商。
- 不合格品须放入隔离区并挂红色标识，未经质检员确认不得移出隔离区。

四、供应商管理
- 质检结果计入供应商月度评分，连续两个月评分低于 80 分的供应商进入观察名单。
- 同批次连续两次质检不合格的供应商，暂停收货并启动整改约谈。

五、复检
- 供应商对判定有异议的，可在 3 个工作日内申请复检，复检由质检主管指定第三方人员执行，复检结果为最终结论。
"""

TEMPERATURE = """WMS 温湿度管理制度

一、温区划分
1. 常温库：温度 10 至 30 摄氏度，相对湿度 45% 至 75%。
2. 阴凉库：温度不高于 20 摄氏度，相对湿度 35% 至 75%。
3. 冷藏库：温度 2 至 8 摄氏度，相对湿度 45% 至 75%。
4. 冷冻库：温度零下 18 摄氏度以下，温度波动不超过正负 2 摄氏度。

二、监测与记录
- 每个库区安装温湿度自动监测设备，每 2 小时自动记录一次数据，数据保存不少于 3 年。
- 仓库管理员每天上午 9 点与下午 3 点各人工复核一次，与系统记录差值超过 1 摄氏度时立即报修。

三、超标处理
1. 温度超出范围 30 分钟内未恢复的，立即启动应急预案：转移商品至备用库区，并通知仓储经理。
2. 冷藏库温度高于 8 摄氏度超过 2 小时的，该批次商品暂停发货，由质检员评估是否可继续销售。
3. 冷冻库出现断链的，须记录断链时长与最高温度，评估合格后方可出库。

四、设备维护
- 制冷设备每季度保养一次，温湿度记录仪每年校准一次。
- 备用发电机组每月试运行一次，确保停电时冷库温度稳定。
"""


def write_text_docs() -> None:
    (DATA_DIR / "wms_inbound.txt").write_text(INBOUND, encoding="utf-8")
    (DATA_DIR / "wms_outbound.md").write_text(OUTBOUND, encoding="utf-8")
    # GBK 编码样例：验证 parser 的 GBK 兼容
    (DATA_DIR / "wms_inventory_gbk.txt").write_bytes(INVENTORY.encode("gbk"))


def write_docx() -> None:
    from docx import Document

    document = Document()
    document.add_heading("WMS 质检管理制度", level=1)
    skip_first = True
    for paragraph in QUALITY.split("\n"):
        text = paragraph.strip()
        if not text:
            continue
        if skip_first:
            skip_first = False
            if text == "WMS 质检管理制度":
                continue
        if text[0] in "一二三四五" and text[1:2] == "、":
            document.add_heading(text, level=2)
        else:
            document.add_paragraph(text)
    document.save(str(DATA_DIR / "wms_quality.docx"))


def write_pdf() -> None:
    from fpdf import FPDF

    font_path = Path("C:/Windows/Fonts/simhei.ttf")
    if not font_path.exists():
        raise SystemExit("未找到 C:/Windows/Fonts/simhei.ttf，无法生成中文 PDF 样例")
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.add_font("simhei", "", str(font_path))
    pdf.set_font("simhei", size=11)
    for line in TEMPERATURE.split("\n"):
        text = line.strip()
        if not text:
            pdf.ln(3)
            continue
        pdf.multi_cell(pdf.epw, 7, text)
    pdf.output(str(DATA_DIR / "wms_temperature.pdf"))


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    write_text_docs()
    write_docx()
    write_pdf()
    for path in sorted(DATA_DIR.iterdir()):
        print(str(path.name).ljust(28) + str(path.stat().st_size).rjust(8) + " bytes")


if __name__ == "__main__":
    main()
