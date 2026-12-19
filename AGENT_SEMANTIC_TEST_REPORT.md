# Agent 语义理解回归矩阵（扩展）

时间：2026-11-27 01:25:59

| 用例 | 结果 | 细节 |
|---|---|---|
| Q&A 仓库B中有什么货物？ | PASS | 仓库「仓库B」（ID 2）当前有 3 种货物：
· 大米（UPC003）：库存 10袋，锁定 0，可用 10，分布 1 个库位，批次 1 个
· 茶香鸡（UPC004）：库存 40盒，锁定 0，可用  |
| Q&A 仓库B中鸡肉 | PASS | 仓库「仓库B」（ID 2）当前有 1 种货物：
· 鸡肉（UPC001）：库存 70箱，锁定 0，可用 70，分布 7 个库位，批次 1 个
 |
| Q&A 仓库B中鸡肉和大米 | PASS | 仓库「仓库B」（ID 2）当前有 2 种货物：
· 大米（UPC003）：库存 10袋，锁定 0，可用 10，分布 1 个库位，批次 1 个
· 鸡肉（UPC001）：库存 70箱，锁定 0，可用 7 |
| Q&A 仓库B中鸡肉的批次 | PASS | 仓库「仓库B」（ID 2）当前有 1 个批次：
· B20260717002：库存 70，货物 鸡肉，分布 7 个库位
 |
| Q&A 仓库B中鸡肉在哪个库位？ | PASS | 货物「鸡肉」的库位：
· 仓库B-2-1：批次 B20260717002，数量 10（可用 10）
· 仓库B-2-2：批次 B20260717002，数量 10（可用 10）
· 仓库B-2-4：批 |
| Q&A 仓库B还有多少空位？ | PASS | 仓库「仓库B」（ID 2）：
· 总库位：64 个
· 已占用：12 个
· 可用空位：52 个
· 使用率：19% |
| Q&A 仓库B还剩多少库位 | PASS | 仓库「仓库B」（ID 2）：
· 总库位：64 个
· 已占用：12 个
· 可用空位：52 个
· 使用率：19% |
| Q&A 鸡肉还有多少库存？ | PASS | 货物「鸡肉」库存：总量 590，锁定 0，可用 590。
· 批次 B20260717002：可用 70
· 批次 B20261111001：可用 20
· 批次 B20261127001：可用 40 |
| Q&A 我的待办任务有哪些？ | PASS | 你当前有 5 个待办任务：
1. 库存盘点（优先级 中，批次 B20260715002）
2. 库存盘点（优先级 中，批次 B20260715003）
3. 库存盘点（优先级 中，批次 B202607 |
| Q&A 仓库B的货物分别是什么 | PASS | 仓库「仓库B」（ID 2）当前有 3 种货物：
· 大米（UPC003）：库存 10袋，锁定 0，可用 10，分布 1 个库位，批次 1 个
· 茶香鸡（UPC004）：库存 40盒，锁定 0，可用  |
| 批次卡片 | PASS | {'status': 'ready', 'fields': {'goods': '鸡肉（UPC001）', 'productionDate': '2026-11-27', 'expiryDate': '2026-12-31', 'initialQuantity': 100}} |
| 入库卡片 | PASS | {'status': 'ready', 'fields': {'batch': 'B20261127001（鸡肉）', 'inboundType': '采购入库', 'priority': '中', 'deadline': '2026-11-30'}} |
| 出库卡片 | PASS | {'status': 'ready', 'fields': {'goods': '鸡肉（UPC001）', 'quantity': 10, 'priority': '中', 'deadline': '2026-11-30'}} |
| 质检卡片 | PASS | {'status': 'ready', 'fields': {'batch': 'B20261127001（鸡肉）', 'checkType': '来料检', 'inspector': '李静', 'priority': '中', 'deadline': '2026-11-30'}} |
| 盘点卡片 | PASS | {'status': 'ready', 'fields': {'checkType': '按批次盘点', 'scopeValue': 'B20260715002', 'priority': '中', 'deadline': '2026-11-30'}} |
| 温湿度卡片 | PASS | {'status': 'ready', 'fields': {'warehouse': '仓库A', 'temperature': '-18', 'humidity': '65'}} |
| 调整-鸡肉 | PASS | {'status': 'ready', 'fields': {'goods': '鸡肉（UPC001）', 'fromWarehouse': '仓库B', 'toWarehouse': '仓库A', 'adjustMode': '仅「鸡肉」，目标空库位自动分配', 'priority': '中', 'deadline': '2026-11-30'}} |
| 调整-只鸡肉范围 | PASS | {'goods': '鸡肉（UPC001）', 'fromWarehouse': '仓库B', 'toWarehouse': '仓库A', 'adjustMode': '仅「鸡肉」，目标空库位自动分配', 'priority': '中', 'deadline': '2026-11-30'} |
| 调整-多货物 | PASS | {'status': 'ready', 'fields': {'goods': '鸡肉、大米', 'fromWarehouse': '仓库B', 'toWarehouse': '仓库A', 'adjustMode': '仅「鸡肉、大米」，目标空库位自动分配', 'priority': '中', 'deadline': '2026-11-30'}} |
| 调整-多货物范围 | PASS | {'goods': '鸡肉、大米', 'fromWarehouse': '仓库B', 'toWarehouse': '仓库A', 'adjustMode': '仅「鸡肉、大米」，目标空库位自动分配', 'priority': '中', 'deadline': '2026-11-30'} |
| 调整-数量 | PASS | {'status': 'ready', 'fields': {'goods': '鸡肉（UPC001）', 'fromWarehouse': '仓库B', 'toWarehouse': '仓库A', 'quantity': 50, 'adjustMode': '仅「鸡肉」，数量 50，目标空库位自动分配', 'priority': '中', 'deadline': '2026-11-30'}} |
| 调整-数量 | PASS | {'goods': '鸡肉（UPC001）', 'fromWarehouse': '仓库B', 'toWarehouse': '仓库A', 'quantity': 50, 'adjustMode': '仅「鸡肉」，数量 50，目标空库位自动分配', 'priority': '中', 'deadline': '2026-11-30'} |
| 调整-整仓 | PASS | {'status': 'ready', 'fields': {'fromWarehouse': '仓库B', 'toWarehouse': '仓库A', 'adjustMode': '全部可用库存，目标空库位自动分配', 'priority': '中', 'deadline': '2026-11-30'}} |
| 调整-整仓无货物范围 | PASS | {'fromWarehouse': '仓库B', 'toWarehouse': '仓库A', 'adjustMode': '全部可用库存，目标空库位自动分配', 'priority': '中', 'deadline': '2026-11-30'} |
| 出库-仓库全部 | PASS | {'status': 'ready', 'fields': {'warehouse': '仓库B', 'priority': '中', 'deadline': '2026-11-30'}} |
| 出库-仓库全部数量全部 | PASS | 创建出库任务：仓库「仓库B」全部货物，全部可用库存。 |
| 出库-仓库鸡肉全部 | PASS | {'status': 'ready', 'fields': {'goods': '鸡肉（UPC001）', 'warehouse': '仓库B', 'priority': '中', 'deadline': '2026-11-30'}} |
| 出库-仓库鸡肉范围 | PASS | {'goods': '鸡肉（UPC001）', 'warehouse': '仓库B', 'priority': '中', 'deadline': '2026-11-30'} |
| QC-四批次 | PASS | {'status': 'ready', 'fields': {'checkType': '日常抽检', 'batchScope': '4 个批次：B20260715002、B20260715003、B20260717002、B20260717004', 'inspector': '李静', 'priority': '中', 'deadline': '2026-11-30'}, 'summary' |
| 入库-四批次 | PASS | {'status': 'ready', 'fields': {'inboundType': '采购入库', 'batchScope': '4 个批次：B20260715002、B20260715003、B20260717002、B20260717004', 'priority': '中', 'deadline': '2026-11-30'}, 'summary': '为 4 个批次（B202607 |
| 次品-四批次 | PASS | {'status': 'ready', 'fields': {'batchScope': '4 个批次：B20260715002、B20260715003、B20260717002、B20260717004', 'priority': '中', 'deadline': '2026-11-30'}, 'summary': '为 4 个批次（B20260715002、B20260715003、B202 |
| 盘点-四批次 | PASS | {'status': 'ready', 'fields': {'checkType': '按批次盘点', 'batchScope': '4 个批次：B20260715002、B20260715003、B20260717002、B20260717004', 'priority': '中', 'deadline': '2026-11-30'}, 'summary': '创建盘点任务：按批次盘点，范围  |
| 调整-卡片细化只鸡肉 | PASS | {'fields': {'goods': '鸡肉（UPC001）', 'fromWarehouse': '仓库B', 'toWarehouse': '仓库A', 'adjustMode': '仅「鸡肉」，目标空库位自动分配', 'priority': '中', 'deadline': '2026-11-30'}, 'summary': '将仓库「仓库B」的「鸡肉」的全部可用库存移动到仓库「仓库A」 |

**总计：33/33 PASS**

## UI 模式/新建任务验证（2026-11-27）

| 用例 | 结果 |
|---|---|
| AI 助手默认模式 | PASS：进入 /ai 直接显示 Agent 任务；模式下拉无“普通问答” |
| 一键执行后新建任务按钮 | PASS：执行成功卡片出现“＋ 新建任务”，点击后任务清空、可重新对话 |
| 执行后直接输入新内容 | PASS：自动开启新任务，不再卡在已执行任务 |
| 普通问答继承 | PASS：“你好，你能做什么？”“今天入库情况怎么样？”由原 AI 助手回答 |


## 任务进行中插问/填槽回归（2026-11-28 补充）

真实 API 流程：新增批次 → 连续插问货物 → 继续填字段。

| 用例 | 结果 |
|---|---|
| “有什么货物” | PASS：返回 4 种货物，任务仍 collecting |
| “货物有什么” | PASS：返回货物列表，槽位不丢 |
| “给我货物信息” | PASS：返回货物列表，槽位不丢 |
| “货物是鸡肉” | PASS：写入货物，继续问日期/数量 |
| “生产日期是今天” | PASS：写入生产日期 |
| “到期日期是2026-12-31” | PASS：写入到期日期 |
| “数量100” | PASS：生成 ready 任务卡片（鸡肉/今天/2026-12-31/100） |

**新增插问回归：7/7 PASS。**
