package com.neuedu.pmf.service.impl;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.entity.AgentTask;
import com.neuedu.pmf.entity.User;
import com.neuedu.pmf.exception.BusinessException;
import com.neuedu.pmf.mapper.AgentTaskMapper;
import com.neuedu.pmf.mapper.UserMapper;
import com.neuedu.pmf.service.AgentService;
import com.neuedu.pmf.service.AiService;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 任务型 Agent v2：
 * - Q&A：先查货物/库存/批次/仓库/待办，再决定怎么布置任务；
 * - 任务：支持任务中心所有创建类操作（批次/入库/出库/质检/盘点/调整/次品/温湿度）；
 * - 任务卡片：人工确认后，通过 AgentBackendClient 调用现有 REST 接口执行；
 * - 安全：动作白名单 + 角色权限 + 任务归属 + 执行前校验。
 */
@Service
public class AgentServiceImpl implements AgentService {

    private static final String CHAT = "CHAT";
    private static final String CREATE_BATCH = "CREATE_BATCH";
    private static final String CREATE_INBOUND = "CREATE_INBOUND";
    private static final String CREATE_OUTBOUND = "CREATE_OUTBOUND";
    private static final String CREATE_QC = "CREATE_QC";
    private static final String CREATE_INVENTORY_CHECK = "CREATE_INVENTORY_CHECK";
    private static final String CREATE_ADJUSTMENT = "CREATE_ADJUSTMENT";
    private static final String CREATE_DEFECTIVE = "CREATE_DEFECTIVE";
    private static final String UPLOAD_TEMP_HUMIDITY = "UPLOAD_TEMP_HUMIDITY";

    private static final DateTimeFormatter DATE_FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd");
    private static final DateTimeFormatter TIME_FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    @Autowired private AgentTaskMapper agentTaskMapper;
    @Autowired private UserMapper userMapper;
    @Autowired private AgentBackendClient backend;
    @Autowired private ObjectMapper objectMapper;
    @Autowired private AiService aiService;

    // ============================ 对外接口 ============================

    @Override
    public ResultData createTask(Integer userId, String message) {
        String msg = safe(message);
        String action = detectAction(msg);
        AgentTask task = new AgentTask();
        task.setUserId(userId);
        task.setAction(action == null ? CHAT : action);
        task.setTitle(actionLabel(task.getAction()));
        task.setStatus(action == null ? "chatting" : "collecting");

        List<Map<String, Object>> messages = new ArrayList<>();
        Map<String, Object> slots = new LinkedHashMap<>();
        String reply;
        if (msg.isEmpty()) {
            reply = "您好，我是 AI 助手。你可以直接问库存/批次/货物，也可以让我布置任务，例如：新增批次、入库、出库、质检、盘点、库存调整、处理次品、上传温湿度。";
        } else {
            appendMessage(messages, "user", msg);
            if (action == null) {
                reply = answerQuery(userId, msg);
            } else {
                String note = parseSlots(userId, action, msg, slots);
                ensureDefaults(userId, action, slots);
                reply = buildReply(action, slots, note);
                task.setStatus(missingFields(action, slots).isEmpty() ? "ready" : "collecting");
            }
        }
        appendMessage(messages, "assistant", reply);
        task.setSlotsJson(writeJson(slots));
        task.setMessagesJson(writeJson(messages));
        agentTaskMapper.insert(task);
        return ResultData.success(buildView(task));
    }

    @Override
    public ResultData sendMessage(Integer userId, Long taskId, String message) {
        AgentTask task = loadOwned(taskId, userId);
        if ("cancelled".equals(task.getStatus())) return ResultData.success(buildView(task));
        if ("executed".equals(task.getStatus())) return ResultData.success(buildView(task));

        String msg = safe(message);
        if (msg.isEmpty()) throw new BusinessException(1301, "消息不能为空");
        List<Map<String, Object>> messages = loadMessages(task);
        appendMessage(messages, "user", msg);

        if (msg.contains("取消") || msg.contains("算了")) {
            task.setStatus("cancelled");
            appendMessage(messages, "assistant", "好的，本次任务已取消，不会执行任何操作。");
            task.setMessagesJson(writeJson(messages));
            agentTaskMapper.update(task);
            return ResultData.success(buildView(task));
        }

        Map<String, Object> slots = loadSlots(task);
        String action = task.getAction();
        String newAction = detectAction(msg);
        injectContext(slots, messages, msg, action);

        // 处于问答模式：如果用户开始布置任务，切换到任务
        if (CHAT.equals(action)) {
            if (newAction != null) {
                action = newAction;
                slots = new LinkedHashMap<>();
                injectContext(slots, messages, msg, action);
                task.setAction(action);
                task.setTitle(actionLabel(action));
                task.setResultJson(null);
                String note = parseSlots(userId, action, msg, slots);
                ensureDefaults(userId, action, slots);
                String reply = buildReply(action, slots, note);
                appendMessage(messages, "assistant", reply);
                task.setSlotsJson(writeJson(slots));
                task.setMessagesJson(writeJson(messages));
                task.setStatus(missingFields(action, slots).isEmpty() ? "ready" : "collecting");
                agentTaskMapper.update(task);
                return ResultData.success(buildView(task));
            }
            String answer = answerQuery(userId, msg);
            appendMessage(messages, "assistant", answer);
            task.setMessagesJson(writeJson(messages));
            agentTaskMapper.update(task);
            return ResultData.success(buildView(task));
        }

        // 库存调整任务中：用户说“全部移动/空库位随便选/按仓库”等指令时，先按任务解析，不当作问答
        if (CREATE_ADJUSTMENT.equals(action) && isAdjustmentInstruction(msg)) {
            Map<String, Object> slots2 = loadSlots(task);
            String note = parseSlots(userId, action, msg, slots2);
            ensureDefaults(userId, action, slots2);
            appendMessage(messages, "assistant", buildReply(action, slots2, note));
            task.setSlotsJson(writeJson(slots2));
            task.setMessagesJson(writeJson(messages));
            task.setStatus(missingFields(action, slots2).isEmpty() ? "ready" : "collecting");
            agentTaskMapper.update(task);
            return ResultData.success(buildView(task));
        }

        // 任务进行中：允许先问库存/批次，再继续回答
        if (looksLikeQuery(msg) && newAction == null) {
            String answer = answerQuery(userId, msg);
            appendMessage(messages, "assistant", answer);
            task.setMessagesJson(writeJson(messages));
            agentTaskMapper.update(task);
            return ResultData.success(buildView(task));
        }

        String note = parseSlots(userId, action, msg, slots);
        ensureDefaults(userId, action, slots);
        String reply = buildReply(action, slots, note);
        appendMessage(messages, "assistant", reply);
        task.setSlotsJson(writeJson(slots));
        task.setMessagesJson(writeJson(messages));
        task.setStatus(missingFields(action, slots).isEmpty() ? "ready" : "collecting");
        agentTaskMapper.update(task);
        return ResultData.success(buildView(task));
    }

    @Override
    public ResultData getTask(Integer userId, Long taskId) {
        return ResultData.success(buildView(loadOwned(taskId, userId)));
    }

    @Override
    public ResultData execute(Integer userId, Long taskId) {
        AgentTask task = loadOwned(taskId, userId);
        if ("executed".equals(task.getStatus())) return ResultData.success(buildView(task));
        if ("cancelled".equals(task.getStatus())) throw new BusinessException(1302, "任务已取消，不能执行");
        if (CHAT.equals(task.getAction())) throw new BusinessException(1302, "当前是问答，没有可执行任务卡片");
        User user = userMapper.findById(userId);
        if (!permissionAllowed(task.getAction(), user)) {
            throw new BusinessException(1303, permissionMessage(task.getAction()));
        }
        Map<String, Object> slots = loadSlots(task);
        ensureDefaults(userId, task.getAction(), slots);
        List<Map<String, String>> missing = missingFields(task.getAction(), slots);
        if (!missing.isEmpty()) {
            List<Map<String, Object>> messages = loadMessages(task);
            appendMessage(messages, "assistant", "执行前检查：还缺 " + joinMissing(missing) + "，请补充。");
            task.setStatus("collecting");
            task.setMessagesJson(writeJson(messages));
            task.setSlotsJson(writeJson(slots));
            agentTaskMapper.update(task);
            return ResultData.success(buildView(task));
        }
        try {
            Map<String, Object> result = executeAction(userId, task.getAction(), slots);
            task.setStatus("executed");
            task.setResultJson(writeJson(result));
            List<Map<String, Object>> messages = loadMessages(task);
            appendMessage(messages, "assistant", String.valueOf(result.getOrDefault("summary", "任务已执行完成。")));
            task.setMessagesJson(writeJson(messages));
            task.setSlotsJson(writeJson(slots));
            agentTaskMapper.update(task);
            return ResultData.success(buildView(task));
        } catch (BusinessException e) {
            throw e;
        } catch (Exception e) {
            throw new BusinessException(1304, "执行失败：" + e.getMessage());
        }
    }

    @Override
    public ResultData cancel(Integer userId, Long taskId) {
        AgentTask task = loadOwned(taskId, userId);
        if ("executed".equals(task.getStatus())) throw new BusinessException(1302, "任务已执行，不能取消");
        task.setStatus("cancelled");
        List<Map<String, Object>> messages = loadMessages(task);
        appendMessage(messages, "assistant", "好的，本次任务已取消，不会执行任何操作。");
        task.setMessagesJson(writeJson(messages));
        agentTaskMapper.update(task);
        return ResultData.success(buildView(task));
    }

    // ============================ 动作定义 ============================

    private String actionLabel(String action) {
        switch (action == null ? "" : action) {
            case CREATE_BATCH: return "新增批次";
            case CREATE_INBOUND: return "创建入库任务";
            case CREATE_OUTBOUND: return "创建出库任务";
            case CREATE_QC: return "创建质检任务";
            case CREATE_INVENTORY_CHECK: return "创建盘点任务";
            case CREATE_ADJUSTMENT: return "创建库存调整任务";
            case CREATE_DEFECTIVE: return "创建次品处理任务";
            case UPLOAD_TEMP_HUMIDITY: return "上传温湿度";
            default: return "问答";
        }
    }

    private List<Slot> actionSlots(String action) {
        List<Slot> list = new ArrayList<>();
        if (CREATE_BATCH.equals(action)) {
            list.add(new Slot("goods", "货物", "鸡肉 / UPC001"));
            list.add(new Slot("productionDate", "生产日期", "2026-11-20 或 今天"));
            list.add(new Slot("expiryDate", "到期日期", "2026-12-31"));
            list.add(new Slot("initialQuantity", "初始入库数量", "400"));
        } else if (CREATE_INBOUND.equals(action)) {
            list.add(new Slot("batch", "批次", "B20261127001 或 鸡肉的待入库批次"));
            list.add(new Slot("inboundType", "入库类型", "采购入库 / 退货入库 / 生产入库"));
        } else if (CREATE_QC.equals(action)) {
            list.add(new Slot("batch", "批次", "B20261127001"));
            list.add(new Slot("checkType", "质检类型", "来料检 / 成品检 / 日常抽检"));
        } else if (CREATE_INVENTORY_CHECK.equals(action)) {
            list.add(new Slot("checkType", "盘点类型", "按仓库盘点 / 按商品盘点 / 按批次盘点"));
            list.add(new Slot("scopeValue", "盘点范围", "例如 1号冷冻库 / 鸡肉 / B20261127001"));
        } else if (CREATE_OUTBOUND.equals(action)) {
            list.add(new Slot("goods", "货物", "鸡肉（不填则仓库全部货物）"));
            list.add(new Slot("warehouse", "出库仓库", "仓库B"));
            list.add(new Slot("quantity", "出库数量", "100 或 全部"));
        } else if (CREATE_ADJUSTMENT.equals(action)) {
            list.add(new Slot("goods", "货物范围", "鸡肉（只移动指定货物；不填则整仓）"));
            list.add(new Slot("fromWarehouse", "源仓库", "仓库B"));
            list.add(new Slot("toWarehouse", "目标仓库", "仓库A"));
            list.add(new Slot("batch", "批次（单批次调整）", "B20261127001"));
            list.add(new Slot("fromLocation", "原库位（单批次）", "A1-01"));
            list.add(new Slot("toLocation", "目标库位（单批次）", "A1-02"));
            list.add(new Slot("quantity", "调整数量（单批次）", "50"));
        } else if (CREATE_DEFECTIVE.equals(action)) {
            list.add(new Slot("batch", "批次", "B20261127001"));
        } else if (UPLOAD_TEMP_HUMIDITY.equals(action)) {
            list.add(new Slot("warehouse", "库房", "1号冷冻库"));
            list.add(new Slot("temperature", "温度", "-18"));
            list.add(new Slot("humidity", "湿度", "65"));
        }
        return list;
    }

    private List<String> defaultSlotKeys(String action) {
        List<String> keys = new ArrayList<>();
        if (CREATE_BATCH.equals(action) || UPLOAD_TEMP_HUMIDITY.equals(action)) return keys;
        keys.add("priority");
        keys.add("deadline");
        return keys;
    }

    private void ensureDefaults(Integer userId, String action, Map<String, Object> slots) {
        if (action == null || CHAT.equals(action)) return;
        if (!CREATE_BATCH.equals(action) && !UPLOAD_TEMP_HUMIDITY.equals(action)) {
            if (slots.get("priority") == null) slots.put("priority", "中");
            if (slots.get("deadline") == null) slots.put("deadline", LocalDate.now().plusDays(3).format(DATE_FMT));
        }
        if (CREATE_QC.equals(action) && slots.get("inspectorId") == null) {
            List<Map<String, Object>> inspectors = backend.getList(userId, "/user/inspectors");
            if (!inspectors.isEmpty()) {
                Map<String, Object> first = inspectors.get(0);
                slots.put("inspectorId", first.get("user_id"));
                slots.put("inspectorName", first.get("real_name") == null ? first.get("username") : first.get("real_name"));
            }
        }
    }

    private List<Map<String, String>> missingFields(String action, Map<String, Object> slots) {
        List<Map<String, String>> list = new ArrayList<>();
        if (action == null || CHAT.equals(action)) return list;
        if (CREATE_ADJUSTMENT.equals(action)) return adjustmentMissing(slots);
        if (CREATE_QC.equals(action)) return qcMissing(slots);
        if (CREATE_OUTBOUND.equals(action)) {
            boolean hasScope = hasSlot("goods", slots) || hasSlot("warehouse", slots);
            if (!hasScope) list.add(field("goods", "货物或仓库", "例如 鸡肉，或 仓库B 全部出库"));
            if (!hasSlot("quantity", slots) && !Boolean.TRUE.equals(slots.get("allQuantity"))) {
                list.add(field("quantity", "出库数量", "例如 10，或说“全部”"));
            }
            return list;
        }
        if (CREATE_INBOUND.equals(action) && !batchIdsOf(slots).isEmpty()) {
            if (!hasSlot("inboundType", slots)) list.add(field("inboundType", "入库类型", "采购入库 / 退货入库 / 生产入库"));
            return list;
        }
        if (CREATE_DEFECTIVE.equals(action) && !batchIdsOf(slots).isEmpty()) return list;
        if (CREATE_INVENTORY_CHECK.equals(action) && !batchIdsOf(slots).isEmpty()) {
            if (!hasSlot("checkType", slots)) list.add(field("checkType", "盘点类型", "按批次盘点"));
            return list;
        }
        for (Slot slot : actionSlots(action)) {
            if (!hasSlot(slot.key, slots)) {
                list.add(field(slot.key, slot.label, slot.example));
            }
        }
        if (CREATE_QC.equals(action) && slots.get("inspectorId") == null) {
            list.add(field("inspector", "质检员", "例如 张三 / 李四"));
        }
        return list;
    }

    private List<Map<String, String>> qcMissing(Map<String, Object> slots) {
        List<Map<String, String>> list = new ArrayList<>();
        List<String> ids = batchIdsOf(slots);
        if (ids.isEmpty() && !hasSlot("batch", slots)) list.add(field("batch", "批次", "例如 B20261127001，或说“这些批次全部”"));
        if (!hasSlot("checkType", slots)) list.add(field("checkType", "质检类型", "来料检 / 成品检 / 日常抽检"));
        if (!hasSlot("inspector", slots)) list.add(field("inspector", "质检员", "例如 李静"));
        return list;
    }

    @SuppressWarnings("unchecked")
    private List<String> batchIdsOf(Map<String, Object> slots) {
        Object ids = slots.get("batchIds");
        if (ids instanceof List) {
            List<String> result = new ArrayList<>();
            for (Object id : (List<?>) ids) if (id != null) result.add(String.valueOf(id));
            return result;
        }
        return new ArrayList<>();
    }

    private List<Map<String, String>> adjustmentMissing(Map<String, Object> slots) {
        List<Map<String, String>> list = new ArrayList<>();
        boolean fromWh = hasSlot("fromWarehouse", slots);
        boolean toWh = hasSlot("toWarehouse", slots);
        boolean fromLoc = hasSlot("fromLocation", slots);
        boolean toLoc = hasSlot("toLocation", slots);
        boolean hasBatch = hasSlot("batch", slots);
        boolean hasQty = hasSlot("quantity", slots);
        // 仓库级批量：源仓库 + 目标仓库，数量默认全部，目标空库位自动选
        if (fromWh && (toWh || toLoc)) return list;
        // 单批次：批次 + 原库位 + 目标库位 + 数量
        if (hasBatch && fromLoc && toLoc) {
            if (!hasQty) list.add(field("quantity", "调整数量", "例如 50，或说“全部”"));
            return list;
        }
        if (!fromWh && !fromLoc) list.add(field("fromWarehouse", "源仓库/原库位", "例如 仓库B，或 B20261127001 的仓库A-2-2"));
        if (!toWh && !toLoc) list.add(field("toWarehouse", "目标仓库/目标库位", "例如 仓库A，或空库位"));
        if (fromLoc && !toLoc) list.add(field("toLocation", "目标库位", "例如 A1-04"));
        if (!fromWh && !fromLoc) {
            // 已收集部分时仍然提示两种方式
        }
        return list;
    }

    // ============================ 意图/槽位解析 ============================

    private String detectAction(String msg) {
        String text = safe(msg);
        if (text.isEmpty()) return null;
        boolean taskVerb = text.matches("(?s).*(帮我|给我|请|需要|新增|创建|新建|发起|安排|申请|处理|上传|录入|调整|移库|移动|移到|搬到|转移到|挪到|调拨|将|把|全部|所有|都|清空|做一个|建一个|加一个).*");
        if (!taskVerb) {
            // 单独说"新增批次"也算任务
            if (text.contains("新增批次") || text.contains("创建批次") || text.contains("新建批次")) return CREATE_BATCH;
            return null;
        }
        if (text.contains("温湿度") || text.contains("温度湿度")) return UPLOAD_TEMP_HUMIDITY;
        if (text.contains("入库") && (Pattern.compile("任务|新增|创建|新建|安排|申请|全部|所有|将|把|都").matcher(text).find())) return CREATE_INBOUND;
        if (text.contains("出库") && (Pattern.compile("任务|新增|创建|新建|安排|申请|全部|所有|将|把|都").matcher(text).find())) return CREATE_OUTBOUND;
        if (text.contains("质检") && (Pattern.compile("任务|新增|创建|新建|安排|申请|全部|所有|将|把|都").matcher(text).find())) return CREATE_QC;
        if (text.contains("盘点") && (Pattern.compile("任务|新增|创建|新建|安排|申请|全部|所有|将|把|都").matcher(text).find())) return CREATE_INVENTORY_CHECK;
        if (Pattern.compile("调整|移库|移动|移到|搬到|转移到|挪到|调拨").matcher(text).find()) return CREATE_ADJUSTMENT;
        if ((text.contains("次品") || text.contains("报废") || text.contains("不合格")) && (Pattern.compile("处理|任务|创建|安排|全部|所有|将|把|都").matcher(text).find())) return CREATE_DEFECTIVE;
        if (text.contains("批次") && (text.contains("新增") || text.contains("创建") || text.contains("新建") || text.contains("建一个") || text.contains("加一个"))) return CREATE_BATCH;
        return null;
    }

    private String parseSlots(Integer userId, String action, String message, Map<String, Object> slots) {
        String text = safe(message);
        StringBuilder notes = new StringBuilder();

        // 通用：货物
        if (needsGoods(action) && slots.get("goodsId") == null) {
            Map<String, Object> goods = findGoods(userId, text);
            if (goods != null) {
                slots.put("goodsId", goods.get("goods_id"));
                slots.put("goodsName", goods.get("goods_name"));
                slots.put("goodsCode", goods.get("goods_code"));
            }
        }

        // 批次
        if (needsBatch(action) && slots.get("batchId") == null) {
            Map<String, Object> batch = findBatch(userId, text, slots.get("goodsId"));
            if (batch != null) {
                slots.put("batchId", batch.get("batch_id"));
                if (slots.get("goodsId") == null && batch.get("goods_id") != null) {
                    slots.put("goodsId", batch.get("goods_id"));
                    Map<String, Object> goods = findGoodsById(userId, toInt(batch.get("goods_id")));
                    if (goods != null) {
                        slots.put("goodsName", goods.get("goods_name"));
                        slots.put("goodsCode", goods.get("goods_code"));
                    }
                }
            }
        }

        // 数量
        if (needsQuantity(action) && slots.get("quantity") == null && slots.get("initialQuantity") == null) {
            Integer qty = extractQuantity(text);
            if (qty != null) {
                if (CREATE_BATCH.equals(action)) slots.put("initialQuantity", qty);
                else slots.put("quantity", qty);
            }
        }

        // 日期
        if (CREATE_BATCH.equals(action)) {
            if (slots.get("productionDate") == null) {
                LocalDate d = extractDate(text, new String[]{"生产日期", "生产时间", "生产于", "生产"});
                if (d == null) d = extractDateBeforeKeywords(text, new String[]{"生产日期", "生产时间", "生产"});
                if (d != null) slots.put("productionDate", d.format(DATE_FMT));
            }
            if (slots.get("expiryDate") == null) {
                LocalDate d = extractDate(text, new String[]{"保质期至", "保质期到", "保质期", "到期日期", "到期时间", "到期", "有效期至", "有效期"});
                if (d == null) d = extractDateBeforeKeywords(text, new String[]{"到期日期", "到期时间", "到期", "保质期至", "保质期到", "保质期", "有效期至", "有效期"});
                if (d != null) slots.put("expiryDate", d.format(DATE_FMT));
            }
        } else if (!UPLOAD_TEMP_HUMIDITY.equals(action)) {
            LocalDate d = extractDate(text, new String[]{"截止时间", "截止日期", "截止", "最晚", "完成时间"});
            if (d == null && containsDateLike(text)) d = extractFirstDate(text);
            if (d != null) slots.put("deadline", d.format(DATE_FMT));
        }

        // 优先级
        Matcher pm = Pattern.compile("(?:优先级|优先)\\s*[:：]?\\s*(高|中|低)").matcher(text);
        if (pm.find()) slots.put("priority", pm.group(1));

        // 备注
        Matcher rm = Pattern.compile("备注\\s*[:：]?\\s*(.+)$").matcher(text);
        if (rm.find()) slots.put("remark", rm.group(1).trim());

        // 动作专属
        if (CREATE_INBOUND.equals(action)) {
            for (String type : new String[]{"采购入库", "退货入库", "生产入库"}) {
                if (text.contains(type)) slots.put("inboundType", type);
            }
            List<String> ids = resolveBatchIds(userId, text, slots);
            if (!ids.isEmpty()) {
                if (ids.size() > 1 || Pattern.compile("全部|所有|这些|上述|以上").matcher(text).find()) {
                    slots.put("batchIds", ids);
                    slots.remove("batchId");
                } else {
                    slots.put("batchId", ids.get(0));
                }
            }
        } else if (CREATE_OUTBOUND.equals(action)) {
            Map<String, Object> wh = findWarehouse(userId, text);
            if (wh != null) {
                slots.put("warehouseId", wh.get("warehouse_id"));
                slots.put("warehouseName", wh.get("warehouse_name"));
            }
            if (Pattern.compile("全部|所有|都|清空|整仓").matcher(text).find()) {
                slots.put("allQuantity", true);
                slots.remove("quantity");
            }
        } else if (CREATE_QC.equals(action)) {
            for (String type : new String[]{"来料检", "成品检", "日常抽检"}) {
                if (text.contains(type)) slots.put("checkType", type);
            }
            // 多批次质检：支持“这些批次/仓库B全部批次/明确多个B号”
            Set<String> batchIds = new LinkedHashSet<>();
            Matcher bm = Pattern.compile("B[0-9]{9,}").matcher(text.toUpperCase());
            while (bm.find()) batchIds.add(bm.group());
            Object ctx = slots.get("contextBatchIds");
            if (batchIds.isEmpty() && ctx instanceof List) {
                for (Object id : (List<?>) ctx) if (id != null) batchIds.add(String.valueOf(id));
            }
            if (batchIds.isEmpty() && Pattern.compile("全部|所有|这些|上述|以上").matcher(text).find()) {
                Map<String, Object> wh = findWarehouse(userId, text);
                if (wh != null) batchIds.addAll(batchesInWarehouse(userId, toInt(wh.get("warehouse_id"))));
            }
            if (batchIds.isEmpty() && slots.get("batchId") != null) {
                batchIds.add(String.valueOf(slots.get("batchId")));
            }
            if (batchIds.size() > 1 || (batchIds.size() == 1 && Pattern.compile("全部|所有|这些|上述|以上").matcher(text).find())) {
                slots.put("batchIds", new ArrayList<>(batchIds));
                slots.remove("batchId");
            } else if (batchIds.size() == 1) {
                slots.put("batchId", batchIds.iterator().next());
                slots.remove("batchIds");
            }
            if (slots.get("inspectorId") == null) {
                Map<String, Object> inspector = findUser(userId, text, "/user/inspectors");
                if (inspector != null) {
                    slots.put("inspectorId", inspector.get("user_id"));
                    slots.put("inspectorName", inspector.get("real_name") == null ? inspector.get("username") : inspector.get("real_name"));
                }
            }
        } else if (CREATE_INVENTORY_CHECK.equals(action)) {
            for (String type : new String[]{"按仓库盘点", "按商品盘点", "按批次盘点"}) {
                if (text.contains(type)) slots.put("checkType", type);
            }
            if (slots.get("checkType") == null) {
                if (text.contains("按仓库")) slots.put("checkType", "按仓库盘点");
                else if (text.contains("按商品")) slots.put("checkType", "按商品盘点");
                else if (text.contains("按批次")) slots.put("checkType", "按批次盘点");
            }
            if (String.valueOf(slots.getOrDefault("checkType", "")).contains("批次")) {
                List<String> batchList = resolveBatchIds(userId, text, slots);
                if (!batchList.isEmpty() && (batchList.size() > 1 || Pattern.compile("全部|所有|这些|上述|以上").matcher(text).find())) {
                    slots.put("batchIds", batchList);
                    slots.remove("scopeValue");
                }
            }
            if (slots.get("scopeValue") == null) {
                String type = String.valueOf(slots.getOrDefault("checkType", ""));
                if (type.contains("仓库")) {
                    Map<String, Object> w = findWarehouse(userId, text);
                    if (w != null) slots.put("scopeValue", w.get("warehouse_id"));
                } else if (type.contains("商品")) {
                    Map<String, Object> g = findGoods(userId, text);
                    if (g != null) slots.put("scopeValue", g.get("goods_id"));
                } else if (type.contains("批次")) {
                    Map<String, Object> b = findBatch(userId, text, null);
                    if (b != null) slots.put("scopeValue", b.get("batch_id"));
                }
            }
        } else if (CREATE_ADJUSTMENT.equals(action)) {
            if (slots.get("goodsId") == null) {
                List<Map<String, Object>> goodsMatches = findGoodsList(userId, text);
                if (!goodsMatches.isEmpty()) {
                    List<Integer> ids = new ArrayList<>();
                    List<String> names = new ArrayList<>();
                    for (Map<String, Object> g : goodsMatches) {
                        ids.add(toInt(g.get("goods_id")));
                        names.add(String.valueOf(g.get("goods_name")));
                    }
                    slots.put("goodsIds", ids);
                    slots.put("goodsId", ids.get(0));
                    slots.put("goodsName", String.join("、", names));
                    slots.put("goodsCode", goodsMatches.get(0).get("goods_code"));
                }
            }
            // 单批次调整：只有明确说“批次/B...”时才解析，不在整仓调整时自动挑第一个批次
            if (slots.get("batchId") == null && (text.contains("批次") || Pattern.compile("B[0-9]{9,}").matcher(text).find())) {
                Map<String, Object> batch = findBatch(userId, text, slots.get("goodsId"));
                if (batch != null) {
                    slots.put("batchId", batch.get("batch_id"));
                    if (slots.get("goodsId") == null && batch.get("goods_id") != null) {
                        slots.put("goodsId", batch.get("goods_id"));
                        Map<String, Object> goods = findGoodsById(userId, toInt(batch.get("goods_id")));
                        if (goods != null) {
                            slots.put("goodsName", goods.get("goods_name"));
                            slots.put("goodsCode", goods.get("goods_code"));
                        }
                    }
                }
            }
            // 仓库级批量调整：自动识别“仓库B / ID 2”等
            List<Map<String, Object>> mentioned = warehousesInText(userId, text);
            if (mentioned.size() >= 2) {
                Map<String, Object> from = mentioned.get(0);
                Map<String, Object> to = mentioned.get(1);
                slots.put("fromWarehouseId", from.get("warehouse_id"));
                slots.put("fromWarehouseName", from.get("warehouse_name"));
                slots.put("toWarehouseId", to.get("warehouse_id"));
                slots.put("toWarehouseName", to.get("warehouse_name"));
            } else if (mentioned.size() == 1) {
                Map<String, Object> w = mentioned.get(0);
                boolean toHint = text.contains("目标") || text.contains("移到") || text.contains("到");
                boolean fromHint = text.contains("从") || text.contains("源仓库") || text.contains("原仓库");
                Integer wid = toInt(w.get("warehouse_id"));
                Integer existingFrom = toInt(slots.get("fromWarehouseId"));
                Integer existingTo = toInt(slots.get("toWarehouseId"));
                if (toHint && !fromHint) {
                    slots.put("toWarehouseId", wid);
                    slots.put("toWarehouseName", w.get("warehouse_name"));
                } else if (fromHint && !toHint) {
                    slots.put("fromWarehouseId", wid);
                    slots.put("fromWarehouseName", w.get("warehouse_name"));
                } else if (existingTo != null && !Objects.equals(existingTo, wid)) {
                    slots.put("fromWarehouseId", wid);
                    slots.put("fromWarehouseName", w.get("warehouse_name"));
                } else if (existingFrom != null && !Objects.equals(existingFrom, wid)) {
                    slots.put("toWarehouseId", wid);
                    slots.put("toWarehouseName", w.get("warehouse_name"));
                } else {
                    slots.put("fromWarehouseId", wid);
                    slots.put("fromWarehouseName", w.get("warehouse_name"));
                }
            }
            if (Pattern.compile("全部|所有|都|统统|整仓|全移|有多少货物就移动多少").matcher(text).find()) {
                slots.put("allQuantity", true);
            }
            if (Pattern.compile("空库位|空位|随便|你帮我安排|自动|任选|随便选择").matcher(text).find()) {
                slots.put("autoTarget", true);
            }
            if (slots.get("fromWarehouseId") != null && slots.get("toWarehouseId") != null) {
                slots.put("bulkMove", true);
            }
            // 单批次模式仍支持原库位/目标库位/数量
            if (slots.get("fromWarehouseId") == null && slots.get("fromLocation") == null) {
                Map<String, Object> loc = findLocation(userId, text, true);
                if (loc != null) {
                    slots.put("fromLocation", loc.get("location_name"));
                    slots.put("fromLocationId", loc.get("location_id"));
                    slots.put("fromZoneId", loc.get("zone_id"));
                }
            }
            if (slots.get("toWarehouseId") == null && slots.get("toLocation") == null) {
                Map<String, Object> loc = findLocation(userId, text, false);
                if (loc != null) {
                    slots.put("toLocation", loc.get("location_name"));
                    slots.put("toLocationId", loc.get("location_id"));
                    slots.put("toZoneId", loc.get("zone_id"));
                }
            }
        } else if (CREATE_DEFECTIVE.equals(action)) {
            List<String> ids = resolveBatchIds(userId, text, slots);
            if (!ids.isEmpty()) {
                if (ids.size() > 1 || Pattern.compile("全部|所有|这些|上述|以上").matcher(text).find()) {
                    slots.put("batchIds", ids);
                    slots.remove("batchId");
                } else {
                    slots.put("batchId", ids.get(0));
                }
            }
        } else if (UPLOAD_TEMP_HUMIDITY.equals(action)) {
            if (slots.get("warehouseId") == null) {
                Map<String, Object> w = findWarehouse(userId, text);
                if (w != null) {
                    slots.put("warehouseId", w.get("warehouse_id"));
                    slots.put("warehouseName", w.get("warehouse_name"));
                }
            }
            Matcher tm = Pattern.compile("温度\\s*[:：]?\\s*(-?\\d+(?:\\.\\d+)?)").matcher(text);
            if (tm.find()) slots.put("temperature", tm.group(1));
            Matcher hm = Pattern.compile("湿度\\s*[:：]?\\s*(\\d+(?:\\.\\d+)?)").matcher(text);
            if (hm.find()) slots.put("humidity", hm.group(1));
        }

        return notes.toString();
    }

    private void injectContext(Map<String, Object> slots, List<Map<String, Object>> messages, String text, String action) {
        if (text == null || !Pattern.compile("这些|上述|以上|它们|全部|所有|都|安排").matcher(text).find()) return;
        if (!(CREATE_QC.equals(action) || CREATE_DEFECTIVE.equals(action)
                || CREATE_INVENTORY_CHECK.equals(action) || CREATE_INBOUND.equals(action))) return;
        List<String> ids = extractBatchIdsFromMessages(messages);
        if (!ids.isEmpty()) slots.put("contextBatchIds", ids);
    }

    private List<String> extractBatchIdsFromMessages(List<Map<String, Object>> messages) {
        Pattern bm = Pattern.compile("B[0-9]{9,}");
        for (int i = messages.size() - 1; i >= 0; i--) {
            Map<String, Object> m = messages.get(i);
            if (!"assistant".equals(m.get("role"))) continue;
            String content = String.valueOf(m.get("content") == null ? "" : m.get("content"));
            // 跳过“还需要确认/也可以先问我”这类模板追问，里面的 B 号只是示例
            if (content.contains("还需要确认") || content.contains("也可以先问我")) continue;
            Set<String> ids = new LinkedHashSet<>();
            Matcher matcher = bm.matcher(content);
            while (matcher.find()) ids.add(matcher.group());
            if (!ids.isEmpty()) return new ArrayList<>(ids);
        }
        return new ArrayList<>();
    }

    private List<String> batchesInWarehouse(Integer userId, Integer warehouseId) {
        Set<String> ids = new LinkedHashSet<>();
        if (warehouseId == null) return new ArrayList<>();
        for (Map<String, Object> inv : backend.getList(userId, "/inventory/list")) {
            if (!Objects.equals(toInt(inv.get("warehouse_id")), warehouseId)) continue;
            if (inv.get("batch_id") != null && !String.valueOf(inv.get("batch_id")).isEmpty()) {
                ids.add(String.valueOf(inv.get("batch_id")));
            }
        }
        return new ArrayList<>(ids);
    }

    private List<String> resolveBatchIds(Integer userId, String text, Map<String, Object> slots) {
        Set<String> ids = new LinkedHashSet<>();
        Matcher bm = Pattern.compile("B[0-9]{9,}").matcher(text.toUpperCase());
        while (bm.find()) ids.add(bm.group());
        Object ctx = slots.get("contextBatchIds");
        if (ids.isEmpty() && ctx instanceof List) {
            for (Object id : (List<?>) ctx) if (id != null) ids.add(String.valueOf(id));
        }
        if (ids.isEmpty() && Pattern.compile("全部|所有|这些|上述|以上").matcher(text).find()) {
            Map<String, Object> wh = findWarehouse(userId, text);
            if (wh != null) ids.addAll(batchesInWarehouse(userId, toInt(wh.get("warehouse_id"))));
        }
        if (ids.isEmpty() && slots.get("batchId") != null) ids.add(String.valueOf(slots.get("batchId")));
        return new ArrayList<>(ids);
    }

    private boolean needsGoods(String action) {
        return CREATE_BATCH.equals(action) || CREATE_OUTBOUND.equals(action);
    }

    private boolean needsBatch(String action) {
        return CREATE_INBOUND.equals(action) || CREATE_QC.equals(action)
                || CREATE_DEFECTIVE.equals(action) || CREATE_INVENTORY_CHECK.equals(action);
    }

    private boolean needsQuantity(String action) {
        return CREATE_BATCH.equals(action) || CREATE_OUTBOUND.equals(action) || CREATE_ADJUSTMENT.equals(action);
    }

    // ============================ 查询 ============================

    private String answerQuery(Integer userId, String message) {
        String text = safe(message);
        List<Map<String, Object>> goodsList = backend.getList(userId, "/goods/list");
        List<Map<String, Object>> batchList = backend.getList(userId, "/batch/list");
        List<Map<String, Object>> inventoryList = backend.getList(userId, "/inventory/list");
        List<Map<String, Object>> warehouseList = backend.getList(userId, "/warehouse/list");

        Map<String, Object> askedWarehouse = findWarehouseFromText(warehouseList, text);
        if (askedWarehouse != null && asksWarehouseSlots(text)) {
            return warehouseSlotsAnswer(askedWarehouse);
        }
        if (askedWarehouse != null && asksGoodsInWarehouse(text)) {
            return warehouseGoodsAnswer(askedWarehouse, inventoryList, goodsList, text);
        }
        if (askedWarehouse != null && text.contains("批次")) {
            return warehouseBatchAnswer(askedWarehouse, inventoryList, goodsList, text);
        }
        if (Pattern.compile("库位|在哪|哪里|什么位置|哪个位置|放在哪").matcher(text).find()) {
            return locationAnswer(userId, text, inventoryList, goodsList, askedWarehouse);
        }
        if (askedWarehouse != null && !findGoodsListFromList(goodsList, text).isEmpty()) {
            return warehouseGoodsAnswer(askedWarehouse, inventoryList, goodsList, text);
        }

        if (text.contains("待办") || text.contains("我的任务") || (text.contains("任务") && text.contains("什么"))) {
            List<Map<String, Object>> tasks = backend.getList(userId, "/workTask/myTasks?assigneeId=" + userId);
            StringBuilder sb = new StringBuilder("你当前有 " + tasks.size() + " 个待办任务：\n");
            int i = 1;
            for (Map<String, Object> t : tasks) {
                if (i > 8) break;
                sb.append(i++).append(". ").append(t.get("task_type")).append("（优先级 ")
                        .append(t.get("priority")).append("，批次 ").append(t.get("related_batch_id")).append("）\n");
            }
            if (tasks.isEmpty()) sb.append("暂无待办。");
            return sb.toString();
        }
        if (text.contains("仓库") || text.contains("库房")) {
            StringBuilder sb = new StringBuilder("当前仓库/库房：\n");
            for (Map<String, Object> w : warehouseList) {
                sb.append("· ").append(w.get("warehouse_name")).append("（ID ").append(w.get("warehouse_id")).append("）\n");
            }
            return sb.toString();
        }
        if (text.contains("批次")) {
            Map<String, Object> goods = findGoodsFromList(goodsList, text);
            StringBuilder sb = new StringBuilder();
            if (goods != null) sb.append("货物「").append(goods.get("goods_name")).append("」的批次：\n");
            else sb.append("当前批次：\n");
            int i = 0;
            for (Map<String, Object> b : batchList) {
                if (goods != null && !Objects.equals(toInt(b.get("goods_id")), toInt(goods.get("goods_id")))) continue;
                if (i++ >= 12) break;
                sb.append("· ").append(b.get("batch_id")).append("（货物 ID ").append(b.get("goods_id"))
                        .append("，状态 ").append(b.get("batch_status")).append("，剩余 ").append(b.get("remaining_quantity")).append("）\n");
            }
            if (i == 0) sb.append("没有匹配批次。");
            return sb.toString();
        }
        if (text.contains("库存") || text.contains("多少") || text.contains("剩余") || text.contains("可用")) {
            Map<String, Object> goods = findGoodsFromList(goodsList, text);
            if (goods == null) {
                StringBuilder sb = new StringBuilder("当前货物库存概况：\n");
                for (Map<String, Object> g : goodsList) {
                    sb.append("· ").append(g.get("goods_name")).append("（").append(g.get("goods_code")).append("）：")
                            .append(g.get("quantity")).append(" ").append(g.get("unit")).append("\n");
                }
                return sb.toString();
            }
            int total = 0, locked = 0;
            Map<String, Integer> byBatch = new LinkedHashMap<>();
            for (Map<String, Object> inv : inventoryList) {
                if (!Objects.equals(toInt(inv.get("goods_id")), toInt(goods.get("goods_id")))) continue;
                int q = intValue(inv.get("quantity"));
                int l = intValue(inv.get("locked_quantity"));
                total += q;
                locked += l;
                String batch = String.valueOf(inv.get("batch_id"));
                byBatch.merge(batch, q - l, Integer::sum);
            }
            StringBuilder sb = new StringBuilder("货物「").append(goods.get("goods_name")).append("」库存：总量 ")
                    .append(total).append("，锁定 ").append(locked).append("，可用 ").append(total - locked).append("。\n");
            int i = 0;
            for (Map.Entry<String, Integer> e : byBatch.entrySet()) {
                if (i++ >= 6) break;
                sb.append("· 批次 ").append(e.getKey()).append("：可用 ").append(e.getValue()).append("\n");
            }
            return sb.toString();
        }
        if (text.contains("货物") || text.contains("商品")) {
            StringBuilder sb = new StringBuilder("当前货物：\n");
            for (Map<String, Object> g : goodsList) {
                sb.append("· ").append(g.get("goods_name")).append("（").append(g.get("goods_code")).append("，")
                        .append(g.get("category")).append("，库存 ").append(g.get("quantity")).append(" ").append(g.get("unit")).append("）\n");
            }
            return sb.toString();
        }
        // 模糊匹配货物名 + 库存
        Map<String, Object> fuzzy = findGoodsFromList(goodsList, text);
        if (fuzzy != null) {
            int total = 0, locked = 0;
            for (Map<String, Object> inv : inventoryList) {
                if (Objects.equals(toInt(inv.get("goods_id")), toInt(fuzzy.get("goods_id")))) {
                    total += intValue(inv.get("quantity"));
                    locked += intValue(inv.get("locked_quantity"));
                }
            }
            return "货物「" + fuzzy.get("goods_name") + "」库存：总量 " + total + "，锁定 " + locked + "，可用 " + (total - locked) + "。";
        }
        // 普通问答兜底：复用原 AI 助手的数据上下文/本地模型，Agent 模式继承普通问答能力
        try {
            String general = aiService.chat(message, new ArrayList<>());
            if (general != null && !general.isBlank()
                    && !general.contains("AI服务暂时不可用")
                    && !general.contains("本地大模型回退失败")) {
                return general;
            }
        } catch (Exception ignored) {
        }
        return "我可以帮你查询：货物列表、某货物库存/批次、仓库列表、我的待办任务；也可以布置新增批次、入库、出库、质检、盘点、库存调整、次品处理、温湿度上传等任务。请说得具体一点，例如：鸡肉还有多少库存？";
    }

    // ============================ 执行 ============================

    private Map<String, Object> executeAction(Integer userId, String action, Map<String, Object> slots) {
        switch (action) {
            case CREATE_BATCH: return executeBatch(userId, slots);
            case CREATE_INBOUND: return executeInbound(userId, slots);
            case CREATE_QC: return executeQc(userId, slots);
            case CREATE_INVENTORY_CHECK: return executeInventoryCheck(userId, slots);
            case CREATE_OUTBOUND: return executeOutbound(userId, slots);
            case CREATE_DEFECTIVE: return executeDefective(userId, slots);
            case CREATE_ADJUSTMENT: return executeAdjustment(userId, slots);
            case UPLOAD_TEMP_HUMIDITY: return executeTempHumidity(userId, slots);
            default: throw new BusinessException(1302, "不支持的任务类型");
        }
    }

    private Map<String, Object> executeBatch(Integer userId, Map<String, Object> slots) {
        Set<String> before = batchIds(userId);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("goods_id", toInt(slots.get("goodsId")));
        payload.put("production_date", slots.get("productionDate"));
        payload.put("expiry_date", slots.get("expiryDate"));
        payload.put("initial_quantity", toInt(slots.get("initialQuantity")));
        backend.post(userId, "/batch", payload);
        Set<String> after = batchIds(userId);
        after.removeAll(before);
        String batchId = after.isEmpty() ? null : after.iterator().next();
        Map<String, Object> result = baseResult("已创建批次" + (batchId == null ? "" : " " + batchId) + "（" + slots.get("goodsName") + "），状态待检。");
        result.put("batchId", batchId);
        result.put("goodsName", slots.get("goodsName"));
        result.put("initialQuantity", slots.get("initialQuantity"));
        return result;
    }

    private Map<String, Object> executeInbound(Integer userId, Map<String, Object> slots) {
        List<String> batches = batchIdsOf(slots);
        if (batches.isEmpty() && slots.get("batchId") != null) batches.add(String.valueOf(slots.get("batchId")));
        if (batches.isEmpty()) throw new BusinessException(1304, "没有可入库的批次");
        List<String> orderNos = new ArrayList<>();
        List<Object> taskIds = new ArrayList<>();
        for (String batchId : batches) {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("inboundType", slots.get("inboundType"));
            payload.put("batchId", batchId);
            payload.put("operatorId", userId);
            payload.put("priority", slots.get("priority"));
            payload.put("deadline", slots.get("deadline"));
            payload.put("remark", slots.getOrDefault("remark", "AI 任务助手创建"));
            Map<String, Object> data = backend.post(userId, "/inbound/create", payload);
            if (data != null) {
                if (data.get("related_order_no") != null) orderNos.add(String.valueOf(data.get("related_order_no")));
                if (data.get("task_id") != null) taskIds.add(data.get("task_id"));
            }
        }
        Map<String, Object> result = baseResult("已为 " + batches.size() + " 个批次创建入库任务（" + slots.get("inboundType") + "）。");
        result.put("batchCount", batches.size());
        result.put("batchIds", batches);
        result.put("orderNos", orderNos);
        result.put("taskIds", taskIds);
        return result;
    }

    private Map<String, Object> executeQc(Integer userId, Map<String, Object> slots) {
        List<String> batchIds = batchIdsOf(slots);
        if (batchIds.isEmpty() && slots.get("batchId") != null) batchIds.add(String.valueOf(slots.get("batchId")));
        if (batchIds.isEmpty()) throw new BusinessException(1304, "没有可质检的批次");
        List<String> orderNos = new ArrayList<>();
        List<Object> taskIds = new ArrayList<>();
        for (String batchId : batchIds) {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("checkType", slots.get("checkType"));
            payload.put("batchId", batchId);
            payload.put("inspectorId", toInt(slots.get("inspectorId")));
            payload.put("operatorId", userId);
            payload.put("priority", slots.get("priority"));
            payload.put("deadline", slots.get("deadline"));
            payload.put("remark", slots.getOrDefault("remark", "AI 任务助手创建"));
            Map<String, Object> data = backend.post(userId, "/qualityCheck/create", payload);
            if (data != null) {
                if (data.get("related_order_no") != null) orderNos.add(String.valueOf(data.get("related_order_no")));
                if (data.get("task_id") != null) taskIds.add(data.get("task_id"));
            }
        }
        Map<String, Object> result = baseResult("已为 " + batchIds.size() + " 个批次创建质检任务（"
                + slots.get("checkType") + "，质检员 " + slots.get("inspectorName") + "）。");
        result.put("batchCount", batchIds.size());
        result.put("batchIds", batchIds);
        result.put("orderNos", orderNos);
        result.put("taskIds", taskIds);
        return result;
    }

    private Map<String, Object> executeInventoryCheck(Integer userId, Map<String, Object> slots) {
        String checkType = String.valueOf(slots.get("checkType"));
        List<String> batches = batchIdsOf(slots);
        if (!batches.isEmpty()) {
            List<String> orderNos = new ArrayList<>();
            List<Object> taskIds = new ArrayList<>();
            for (String batchId : batches) {
                Map<String, Object> payload = new LinkedHashMap<>();
                payload.put("checkType", checkType);
                payload.put("scopeType", "batch");
                payload.put("scopeValue", batchId);
                payload.put("operatorId", userId);
                payload.put("priority", slots.get("priority"));
                payload.put("deadline", slots.get("deadline"));
                payload.put("remark", slots.getOrDefault("remark", "AI 任务助手创建"));
                Map<String, Object> data = backend.post(userId, "/inventoryCheck/create", payload);
                if (data != null) {
                    if (data.get("related_order_no") != null) orderNos.add(String.valueOf(data.get("related_order_no")));
                    if (data.get("task_id") != null) taskIds.add(data.get("task_id"));
                }
            }
            Map<String, Object> result = baseResult("已为 " + batches.size() + " 个批次创建盘点任务（" + checkType + "）。");
            result.put("batchCount", batches.size());
            result.put("batchIds", batches);
            result.put("orderNos", orderNos);
            result.put("taskIds", taskIds);
            return result;
        }
        String scopeType;
        if (checkType.contains("仓库")) scopeType = "warehouse";
        else if (checkType.contains("商品")) scopeType = "goods";
        else scopeType = "batch";
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("checkType", checkType);
        payload.put("scopeType", scopeType);
        payload.put("scopeValue", String.valueOf(slots.get("scopeValue")));
        payload.put("operatorId", userId);
        payload.put("priority", slots.get("priority"));
        payload.put("deadline", slots.get("deadline"));
        payload.put("remark", slots.getOrDefault("remark", "AI 任务助手创建"));
        Map<String, Object> data = backend.post(userId, "/inventoryCheck/create", payload);
        return taskResult(data, "已创建盘点任务（" + checkType + "，范围 " + slots.get("scopeValue") + "）。");
    }

    private Map<String, Object> executeOutbound(Integer userId, Map<String, Object> slots) {
        Integer goodsId = toInt(slots.get("goodsId"));
        Integer warehouseId = toInt(slots.get("warehouseId"));
        boolean all = Boolean.TRUE.equals(slots.get("allQuantity")) || intValue(slots.get("quantity")) <= 0;
        int requested = intValue(slots.get("quantity"));
        List<Map<String, Object>> inventory = backend.getList(userId, "/inventory/list");
        List<Map<String, Object>> plans = new ArrayList<>();
        int total = 0;
        int remaining = all ? Integer.MAX_VALUE : requested;
        for (Map<String, Object> row : inventory) {
            if (warehouseId != null && !Objects.equals(toInt(row.get("warehouse_id")), warehouseId)) continue;
            if (goodsId != null && !Objects.equals(toInt(row.get("goods_id")), goodsId)) continue;
            int available = Math.max(0, intValue(row.get("quantity")) - intValue(row.get("locked_quantity")));
            if (available <= 0 || row.get("location_id") == null) continue;
            int move = all ? available : Math.min(available, remaining);
            if (move <= 0) break;
            Map<String, Object> plan = new LinkedHashMap<>(row);
            plan.put("moveQty", move);
            plans.add(plan);
            total += move;
            if (!all) {
                remaining -= move;
                if (remaining <= 0) break;
            }
        }
        if (plans.isEmpty()) throw new BusinessException(1304, "没有可出库的库存");
        if (!all && remaining > 0) throw new BusinessException(1304, "可用库存不足，还差 " + remaining);
        List<Map<String, Object>> items = new ArrayList<>();
        Set<Integer> goodsSet = new LinkedHashSet<>();
        for (Map<String, Object> plan : plans) {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("goodsId", plan.get("goods_id"));
            item.put("batchId", plan.get("batch_id"));
            item.put("quantity", intValue(plan.get("moveQty")));
            item.put("warehouseId", plan.get("warehouse_id"));
            item.put("zoneId", plan.get("zone_id"));
            item.put("locationId", plan.get("location_id"));
            items.add(item);
            goodsSet.add(toInt(plan.get("goods_id")));
        }
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("items", items);
        payload.put("assigneeId", userId);
        payload.put("operatorId", userId);
        payload.put("priority", slots.get("priority"));
        payload.put("deadline", slots.get("deadline"));
        Map<String, Object> data = backend.post(userId, "/outbound/create", payload);
        String scope = hasSlot("warehouse", slots) ? ("仓库「" + slots.get("warehouseName") + "」") : "";
        scope += hasSlot("goods", slots) ? ("货物「" + slots.get("goodsName") + "」") : "全部货物";
        Map<String, Object> result = taskResult(data, "已创建出库任务：" + scope + "，共 " + total + " 件。");
        result.put("itemCount", items.size());
        result.put("totalQuantity", total);
        result.put("goodsCount", goodsSet.size());
        return result;
    }

    private Map<String, Object> executeDefective(Integer userId, Map<String, Object> slots) {
        List<String> batches = batchIdsOf(slots);
        if (batches.isEmpty() && slots.get("batchId") != null) batches.add(String.valueOf(slots.get("batchId")));
        if (batches.isEmpty()) throw new BusinessException(1304, "没有可处理的批次");
        List<Map<String, Object>> items = new ArrayList<>();
        for (String batchId : batches) {
            List<Map<String, Object>> rows = backend.getList(userId, "/inventory/listWithDetails?batchId=" + batchId);
            for (Map<String, Object> row : rows) {
                if (row.get("location_id") == null) continue;
                Map<String, Object> item = new LinkedHashMap<>();
                item.put("batchId", batchId);
                item.put("goodsId", row.get("goods_id"));
                item.put("quantity", row.get("quantity"));
                item.put("sourceLocationId", row.get("location_id"));
                item.put("warehouseId", row.get("warehouse_id"));
                item.put("zoneId", row.get("zone_id"));
                items.add(item);
            }
        }
        if (items.isEmpty()) throw new BusinessException(1304, "所选批次没有已上架库存，无法创建次品处理任务");
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("items", items);
        payload.put("assigneeId", userId);
        payload.put("operatorId", userId);
        payload.put("priority", slots.get("priority"));
        payload.put("deadline", slots.get("deadline"));
        Map<String, Object> data = backend.post(userId, "/defective/create", payload);
        Map<String, Object> result = taskResult(data, "已为 " + batches.size() + " 个批次创建次品处理任务。");
        result.put("batchCount", batches.size());
        result.put("batchIds", batches);
        return result;
    }

    private Map<String, Object> executeAdjustment(Integer userId, Map<String, Object> slots) {
        if (hasSlot("fromWarehouse", slots) && hasSlot("toWarehouse", slots)
                && !hasSlot("fromLocation", slots) && !hasSlot("toLocation", slots)) {
            return executeBulkAdjustment(userId, slots);
        }
        String batchId = String.valueOf(slots.get("batchId"));
        Integer fromLocationId = toInt(slots.get("fromLocationId"));
        Integer toLocationId = toInt(slots.get("toLocationId"));
        if (fromLocationId == null || toLocationId == null) throw new BusinessException(1304, "原库位/目标库位未识别");
        List<Map<String, Object>> inventory = backend.getList(userId, "/inventory/list");
        Map<String, Object> sourceInv = null;
        for (Map<String, Object> row : inventory) {
            if (Objects.equals(String.valueOf(row.get("batch_id")), batchId)
                    && Objects.equals(toInt(row.get("location_id")), fromLocationId)) {
                sourceInv = row;
                break;
            }
        }
        if (sourceInv == null) throw new BusinessException(1304, "原库位没有该批次库存，无法移库");
        List<Map<String, Object>> locations = backend.getList(userId, "/location/list");
        Map<String, Object> target = null;
        for (Map<String, Object> loc : locations) {
            if (Objects.equals(toInt(loc.get("location_id")), toLocationId)) {
                target = loc;
                break;
            }
        }
        if (target == null) throw new BusinessException(1304, "目标库位不存在");
        List<Map<String, Object>> zones = backend.getList(userId, "/zone/list");
        Integer targetZone = toInt(target.get("zone_id"));
        Integer targetWarehouse = null;
        for (Map<String, Object> z : zones) {
            if (Objects.equals(toInt(z.get("zone_id")), targetZone)) {
                targetWarehouse = toInt(z.get("warehouse_id"));
                break;
            }
        }
        int available = Math.max(0, intValue(sourceInv.get("quantity")) - intValue(sourceInv.get("locked_quantity")));
        int requested = intValue(slots.get("quantity"));
        if (requested <= 0) requested = available;
        if (requested > available) throw new BusinessException(1304, "原库位可用库存不足，当前可用 " + available);
        int qty = requested;
        Map<String, Object> item = new LinkedHashMap<>();
        item.put("goodsId", sourceInv.get("goods_id"));
        item.put("batchId", batchId);
        item.put("quantity", qty);
        item.put("fromWarehouseId", sourceInv.get("warehouse_id"));
        item.put("fromZoneId", sourceInv.get("zone_id"));
        item.put("fromLocationId", fromLocationId);
        item.put("toWarehouseId", targetWarehouse);
        item.put("toZoneId", targetZone);
        item.put("toLocationId", toLocationId);
        List<Map<String, Object>> items = new ArrayList<>();
        items.add(item);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("items", items);
        payload.put("assigneeId", userId);
        payload.put("operatorId", userId);
        payload.put("priority", slots.get("priority"));
        payload.put("deadline", slots.get("deadline"));
        Map<String, Object> data = backend.post(userId, "/adjustment/create", payload);
        return taskResult(data, "已创建库存调整任务（批次 " + batchId + "，" + slots.get("fromLocation") + " → " + slots.get("toLocation") + "）。");
    }

    private Map<String, Object> executeBulkAdjustment(Integer userId, Map<String, Object> slots) {
        Integer fromWarehouseId = toInt(slots.get("fromWarehouseId"));
        Integer toWarehouseId = toInt(slots.get("toWarehouseId"));
        if (fromWarehouseId == null || toWarehouseId == null) throw new BusinessException(1304, "仓库未识别");
        Integer goodsFilter = toInt(slots.get("goodsId"));
        Set<Integer> goodsFilterSet = new LinkedHashSet<>();
        Object goodsIdsObj = slots.get("goodsIds");
        if (goodsIdsObj instanceof List) {
            for (Object id : (List<?>) goodsIdsObj) {
                Integer gid = toInt(id);
                if (gid != null) goodsFilterSet.add(gid);
            }
        }
        if (goodsFilterSet.isEmpty() && goodsFilter != null) goodsFilterSet.add(goodsFilter);
        int requested = intValue(slots.get("quantity"));
        List<Map<String, Object>> inventory = backend.getList(userId, "/inventory/list");
        List<Map<String, Object>> sources = new ArrayList<>();
        Set<Integer> goodsSet = new LinkedHashSet<>();
        int totalQty = 0;
        int remaining = requested > 0 ? requested : Integer.MAX_VALUE;
        for (Map<String, Object> row : inventory) {
            if (!Objects.equals(toInt(row.get("warehouse_id")), fromWarehouseId)) continue;
            if (!goodsFilterSet.isEmpty() && !goodsFilterSet.contains(toInt(row.get("goods_id")))) continue;
            int available = Math.max(0, intValue(row.get("quantity")) - intValue(row.get("locked_quantity")));
            if (available <= 0 || row.get("location_id") == null) continue;
            int moveQty = requested > 0 ? Math.min(available, remaining) : available;
            if (moveQty <= 0) break;
            Map<String, Object> plan = new LinkedHashMap<>(row);
            plan.put("moveQty", moveQty);
            sources.add(plan);
            goodsSet.add(toInt(row.get("goods_id")));
            totalQty += moveQty;
            if (requested > 0) {
                remaining -= moveQty;
                if (remaining <= 0) break;
            }
        }
        if (sources.isEmpty()) throw new BusinessException(1304, "源仓库没有可移动的库存");
        if (requested > 0 && remaining > 0) throw new BusinessException(1304, "源仓库可用库存不足，还差 " + remaining);
        List<Map<String, Object>> zones = backend.getList(userId, "/zone/list");
        Map<Integer, Integer> zoneWarehouse = new LinkedHashMap<>();
        for (Map<String, Object> z : zones) zoneWarehouse.put(toInt(z.get("zone_id")), toInt(z.get("warehouse_id")));
        List<Map<String, Object>> targets = new ArrayList<>();
        for (Map<String, Object> loc : backend.getList(userId, "/location/list")) {
            Integer zoneId = toInt(loc.get("zone_id"));
            Integer wid = zoneWarehouse.get(zoneId);
            if (!Objects.equals(wid, toWarehouseId)) continue;
            if (intValue(loc.get("is_occupied")) != 0) continue;
            if ("锁定".equals(String.valueOf(loc.get("lock_status")))) continue;
            targets.add(loc);
        }
        if (targets.size() < sources.size()) {
            throw new BusinessException(1304, "目标仓库空库位不足：需要 " + sources.size() + " 个，当前可用 " + targets.size() + " 个");
        }
        targets.sort(Comparator.comparingInt(a -> intValue(a.get("location_id"))));
        List<Map<String, Object>> items = new ArrayList<>();
        for (int i = 0; i < sources.size(); i++) {
            Map<String, Object> source = sources.get(i);
            Map<String, Object> target = targets.get(i);
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("goodsId", source.get("goods_id"));
            item.put("batchId", source.get("batch_id"));
            item.put("quantity", intValue(source.get("moveQty")));
            item.put("fromWarehouseId", source.get("warehouse_id"));
            item.put("fromZoneId", source.get("zone_id"));
            item.put("fromLocationId", source.get("location_id"));
            item.put("toWarehouseId", toWarehouseId);
            item.put("toZoneId", target.get("zone_id"));
            item.put("toLocationId", target.get("location_id"));
            items.add(item);
        }
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("items", items);
        payload.put("assigneeId", userId);
        payload.put("operatorId", userId);
        payload.put("priority", slots.get("priority"));
        payload.put("deadline", slots.get("deadline"));
        Map<String, Object> data = backend.post(userId, "/adjustment/create", payload);
        String goodsScope = slots.get("goodsName") == null ? (goodsSet.size() + " 种货物") : ("「" + slots.get("goodsName") + "」");
        String summary = "已创建库存调整任务：将仓库「" + value(slots.get("fromWarehouseName"), "?") + "」的 "
                + goodsScope + "、共 " + totalQty + " 件，移动到仓库「"
                + value(slots.get("toWarehouseName"), "?") + "」，自动分配 " + sources.size() + " 个空库位。";
        Map<String, Object> result = taskResult(data, summary);
        result.put("itemCount", sources.size());
        result.put("goodsCount", goodsSet.size());
        result.put("totalQuantity", totalQty);
        return result;
    }

    private Map<String, Object> executeTempHumidity(Integer userId, Map<String, Object> slots) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("warehouseId", toInt(slots.get("warehouseId")));
        payload.put("temperature", slots.get("temperature"));
        payload.put("humidity", slots.get("humidity"));
        backend.post(userId, "/temperatureHumidityRecord/upload", payload);
        return baseResult("温湿度已上传：" + slots.get("warehouseName") + "，温度 " + slots.get("temperature") + "℃，湿度 " + slots.get("humidity") + "%。");
    }

    private Map<String, Object> baseResult(String summary) {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("summary", summary);
        return result;
    }

    private Map<String, Object> taskResult(Map<String, Object> data, String summary) {
        Map<String, Object> result = baseResult(summary);
        if (data != null) {
            result.put("taskId", data.get("task_id"));
            result.put("orderNo", data.get("related_order_no"));
            result.put("taskType", data.get("task_type"));
        }
        return result;
    }

    // ============================ 查询/解析辅助 ============================

    private String warehouseBatchAnswer(Map<String, Object> w, List<Map<String, Object>> inventory, List<Map<String, Object>> goods, String text) {
        List<Map<String, Object>> wantedGoods = findGoodsListFromList(goods, text);
        Set<Integer> wantedIds = new LinkedHashSet<>();
        for (Map<String, Object> wg : wantedGoods) wantedIds.add(toInt(wg.get("goods_id")));
        Integer wid = toInt(w.get("warehouse_id"));
        Map<Integer, Map<String, Object>> goodsMap = new LinkedHashMap<>();
        for (Map<String, Object> g : goods) goodsMap.put(toInt(g.get("goods_id")), g);
        Map<String, Map<String, Object>> batches = new LinkedHashMap<>();
        for (Map<String, Object> inv : inventory) {
            if (!Objects.equals(toInt(inv.get("warehouse_id")), wid)) continue;
            if (!wantedIds.isEmpty() && !wantedIds.contains(toInt(inv.get("goods_id")))) continue;
            String batch = String.valueOf(inv.get("batch_id"));
            if (batch == null || "null".equals(batch) || batch.isEmpty()) continue;
            Map<String, Object> row = batches.computeIfAbsent(batch, k -> {
                Map<String, Object> x = new LinkedHashMap<>();
                x.put("qty", 0);
                x.put("goods", new LinkedHashSet<String>());
                x.put("locations", new LinkedHashSet<Integer>());
                return x;
            });
            row.put("qty", intValue(row.get("qty")) + intValue(inv.get("quantity")));
            if (inv.get("goods_id") != null) {
                Map<String, Object> g = goodsMap.get(toInt(inv.get("goods_id")));
                if (g != null) ((Set<String>) row.get("goods")).add(String.valueOf(g.get("goods_name")));
            }
            if (inv.get("location_id") != null) ((Set<Integer>) row.get("locations")).add(toInt(inv.get("location_id")));
        }
        String name = value(w.get("warehouse_name"), "?");
        if (batches.isEmpty()) return "仓库「" + name + "」（ID " + value(w.get("warehouse_id"), "?") + "）当前没有批次库存。";
        StringBuilder sb = new StringBuilder("仓库「" + name + "」（ID " + value(w.get("warehouse_id"), "?") + "）当前有 " + batches.size() + " 个批次：\n");
        int i = 0;
        for (Map.Entry<String, Map<String, Object>> e : batches.entrySet()) {
            if (i++ >= 12) break;
            sb.append("· ").append(e.getKey()).append("：库存 ").append(e.getValue().get("qty"))
                    .append("，货物 ").append(String.join("、", (Set<String>) e.getValue().get("goods")))
                    .append("，分布 ").append(((Set<?>) e.getValue().get("locations")).size()).append(" 个库位\n");
        }
        return sb.toString();
    }

    private String locationAnswer(Integer userId, String text, List<Map<String, Object>> inventory, List<Map<String, Object>> goods, Map<String, Object> warehouse) {
        Map<String, Object> g = findGoodsFromList(goods, text);
        Map<Integer, Object> locMap = new LinkedHashMap<>();
        for (Map<String, Object> loc : backend.getList(userId, "/location/list")) {
            locMap.put(toInt(loc.get("location_id")), loc.get("location_name"));
        }
        List<Map<String, Object>> rows = new ArrayList<>();
        Integer wid = warehouse == null ? null : toInt(warehouse.get("warehouse_id"));
        for (Map<String, Object> inv : inventory) {
            if (g != null && !Objects.equals(toInt(inv.get("goods_id")), toInt(g.get("goods_id")))) continue;
            if (wid != null && !Objects.equals(toInt(inv.get("warehouse_id")), wid)) continue;
            if (inv.get("location_id") == null) continue;
            rows.add(inv);
        }
        if (rows.isEmpty()) return "没有找到对应的库位库存记录。";
        StringBuilder sb = new StringBuilder();
        sb.append(g == null ? "相关库存库位：" : ("货物「" + g.get("goods_name") + "」的库位：")).append("\n");
        int i = 0;
        for (Map<String, Object> inv : rows) {
            if (i++ >= 12) break;
            String locName = String.valueOf(locMap.getOrDefault(toInt(inv.get("location_id")), inv.get("location_id")));
            sb.append("· ").append(locName).append("：批次 ").append(inv.get("batch_id"))
                    .append("，数量 ").append(inv.get("quantity")).append("（可用 ")
                    .append(intValue(inv.get("quantity")) - intValue(inv.get("locked_quantity"))).append("）\n");
        }
        return sb.toString();
    }

    private Map<String, Object> findWarehouseFromText(List<Map<String, Object>> warehouses, String text) {
        String t = safe(text);
        if (t.isEmpty()) return null;
        for (Map<String, Object> w : warehouses) {
            String name = String.valueOf(w.get("warehouse_name") == null ? "" : w.get("warehouse_name"));
            if (!name.isEmpty() && t.contains(name)) return w;
            String shortName = name.replace("仓库", "");
            if (!shortName.isEmpty() && shortName.matches("[A-Za-z]")
                    && Pattern.compile("(?i)" + Pattern.quote(shortName) + "\s*仓(?:库)?").matcher(t).find()) return w;
        }
        Integer id = null;
        Matcher m = Pattern.compile("(?i)\\bID\\s*[:：]?\\s*(\\d+)").matcher(t);
        if (m.find()) id = safeInt(m.group(1));
        if (id == null) {
            m = Pattern.compile("仓库\\s*([0-9]+)").matcher(t);
            if (m.find()) id = safeInt(m.group(1));
        }
        if (id == null) {
            m = Pattern.compile("([0-9]+)\\s*号仓库").matcher(t);
            if (m.find()) id = safeInt(m.group(1));
        }
        if (id != null) {
            for (Map<String, Object> w : warehouses) {
                if (Objects.equals(toInt(w.get("warehouse_id")), id)) return w;
            }
        }
        return null;
    }

    private boolean asksWarehouseSlots(String text) {
        return Pattern.compile("空位|空库位|可用库位|剩余库位|剩余多少库位|容量|占用|可用空间|库位.*(多少|还剩|剩余)|(多少|还剩|剩余|还有).*库位").matcher(text).find();
    }

    private boolean asksGoodsInWarehouse(String text) {
        return Pattern.compile("货物|商品|有什么|有哪些|哪些货|库存|多少|是什么|分别|清单").matcher(text).find()
                && !Pattern.compile("空位|库位|容量|占用|批次").matcher(text).find();
    }

    private String warehouseSlotsAnswer(Map<String, Object> w) {
        int total = intValue(w.get("total_slots"));
        int available = intValue(w.get("available_slots"));
        int used = Math.max(0, total - available);
        return "仓库「" + value(w.get("warehouse_name"), "?") + "」（ID " + value(w.get("warehouse_id"), "?") + "）：\n"
                + "· 总库位：" + total + " 个\n"
                + "· 已占用：" + used + " 个\n"
                + "· 可用空位：" + available + " 个\n"
                + "· 使用率：" + (total > 0 ? Math.round(used * 100.0 / total) : 0) + "%";
    }

    private String warehouseGoodsAnswer(Map<String, Object> w, List<Map<String, Object>> inventory, List<Map<String, Object>> goods, String text) {
        List<Map<String, Object>> wantedGoods = findGoodsListFromList(goods, text);
        Set<Integer> wantedIds = new LinkedHashSet<>();
        for (Map<String, Object> wg : wantedGoods) wantedIds.add(toInt(wg.get("goods_id")));
        Integer wid = toInt(w.get("warehouse_id"));
        Map<Integer, Map<String, Object>> byGoods = new LinkedHashMap<>();
        for (Map<String, Object> inv : inventory) {
            if (!Objects.equals(toInt(inv.get("warehouse_id")), wid)) continue;
            Integer gid = toInt(inv.get("goods_id"));
            if (gid == null) continue;
            if (!wantedIds.isEmpty() && !wantedIds.contains(gid)) continue;
            Map<String, Object> row = byGoods.computeIfAbsent(gid, k -> {
                Map<String, Object> x = new LinkedHashMap<>();
                x.put("qty", 0);
                x.put("locked", 0);
                x.put("locations", new LinkedHashSet<Integer>());
                x.put("batches", new LinkedHashSet<String>());
                return x;
            });
            row.put("qty", intValue(row.get("qty")) + intValue(inv.get("quantity")));
            row.put("locked", intValue(row.get("locked")) + intValue(inv.get("locked_quantity")));
            if (inv.get("location_id") != null) ((Set<Integer>) row.get("locations")).add(toInt(inv.get("location_id")));
            if (inv.get("batch_id") != null) ((Set<String>) row.get("batches")).add(String.valueOf(inv.get("batch_id")));
        }
        String name = value(w.get("warehouse_name"), "?");
        if (byGoods.isEmpty()) return "仓库「" + name + "」（ID " + value(w.get("warehouse_id"), "?") + "）当前没有库存记录。";
        Map<Integer, Map<String, Object>> goodsMap = new LinkedHashMap<>();
        for (Map<String, Object> g : goods) goodsMap.put(toInt(g.get("goods_id")), g);
        StringBuilder sb = new StringBuilder("仓库「" + name + "」（ID " + value(w.get("warehouse_id"), "?") + "）当前有 " + byGoods.size() + " 种货物：\n");
        int i = 0;
        for (Map.Entry<Integer, Map<String, Object>> e : byGoods.entrySet()) {
            if (i++ >= 12) break;
            Map<String, Object> g = goodsMap.get(e.getKey());
            String gname = g == null ? ("货物" + e.getKey()) : String.valueOf(g.get("goods_name"));
            String code = g == null ? "" : String.valueOf(g.get("goods_code"));
            String unit = g == null ? "" : String.valueOf(g.get("unit") == null ? "" : g.get("unit"));
            Map<String, Object> row = e.getValue();
            int qty = intValue(row.get("qty"));
            int locked = intValue(row.get("locked"));
            sb.append("· ").append(gname).append(code.isEmpty() ? "" : "（" + code + "）")
                    .append("：库存 ").append(qty).append(unit)
                    .append("，锁定 ").append(locked).append("，可用 ").append(qty - locked)
                    .append("，分布 ").append(((Set<?>) row.get("locations")).size()).append(" 个库位")
                    .append("，批次 ").append(((Set<?>) row.get("batches")).size()).append(" 个\n");
        }
        return sb.toString();
    }

    private List<Map<String, Object>> goodsList(Integer userId) { return backend.getList(userId, "/goods/list"); }
    private List<Map<String, Object>> batchList(Integer userId) { return backend.getList(userId, "/batch/list"); }
    private List<Map<String, Object>> inventoryList(Integer userId) { return backend.getList(userId, "/inventory/list"); }
    private List<Map<String, Object>> warehouseList(Integer userId) { return backend.getList(userId, "/warehouse/list"); }

    private Map<String, Object> findGoods(Integer userId, String text) {
        return findGoodsFromList(goodsList(userId), text);
    }

    private List<Map<String, Object>> findGoodsList(Integer userId, String text) {
        return findGoodsListFromList(goodsList(userId), text);
    }

    private List<Map<String, Object>> findGoodsListFromList(List<Map<String, Object>> goods, String text) {
        List<Map<String, Object>> result = new ArrayList<>();
        for (Map<String, Object> g : goods) {
            String name = String.valueOf(g.get("goods_name") == null ? "" : g.get("goods_name"));
            String code = String.valueOf(g.get("goods_code") == null ? "" : g.get("goods_code"));
            if (name.isEmpty()) continue;
            if (text.contains(name) || (!code.isEmpty() && text.toUpperCase().contains(code.toUpperCase()))) {
                if (!result.contains(g)) result.add(g);
            }
        }
        // 没有精确包含时，保留原有单货物模糊匹配（如“鸡胸肉”→“鸡肉”）
        if (result.isEmpty()) {
            Map<String, Object> fuzzy = findGoodsFromList(goods, text);
            if (fuzzy != null) result.add(fuzzy);
        }
        return result;
    }

    private Map<String, Object> findGoodsById(Integer userId, Integer goodsId) {
        if (goodsId == null) return null;
        for (Map<String, Object> g : goodsList(userId)) {
            if (Objects.equals(toInt(g.get("goods_id")), goodsId)) return g;
        }
        return null;
    }

    private Map<String, Object> findGoodsFromList(List<Map<String, Object>> goods, String text) {
        String t = safe(text);
        if (t.isEmpty()) return null;
        Map<String, Object> best = null;
        int bestScore = 0;
        for (Map<String, Object> g : goods) {
            String name = String.valueOf(g.get("goods_name") == null ? "" : g.get("goods_name"));
            String code = String.valueOf(g.get("goods_code") == null ? "" : g.get("goods_code"));
            if (name.isEmpty()) continue;
            if (t.contains(name) || t.toUpperCase().contains(code.toUpperCase())) return g;
            int score = 0;
            for (char ch : name.toCharArray()) if (t.indexOf(ch) >= 0) score++;
            if (score == name.length() && score > bestScore) { best = g; bestScore = score; }
        }
        return best;
    }

    private Map<String, Object> findBatch(Integer userId, String text, Object goodsId) {
        Matcher bm = Pattern.compile("B\\d{9,}").matcher(text.toUpperCase());
        List<Map<String, Object>> batches = batchList(userId);
        if (bm.find()) {
            String id = bm.group();
            for (Map<String, Object> b : batches) if (id.equalsIgnoreCase(String.valueOf(b.get("batch_id")))) return b;
        }
        Integer gid = toInt(goodsId);
        if (gid == null) return null;
        Map<String, Object> candidate = null;
        for (Map<String, Object> b : batches) {
            if (!Objects.equals(toInt(b.get("goods_id")), gid)) continue;
            if (candidate == null) candidate = b;
        }
        return candidate;
    }

    private List<Map<String, Object>> warehousesInText(Integer userId, String text) {
        List<Map<String, Object>> result = new ArrayList<>();
        List<Object[]> found = new ArrayList<>();
        for (Map<String, Object> w : warehouseList(userId)) {
            String name = String.valueOf(w.get("warehouse_name") == null ? "" : w.get("warehouse_name"));
            if (name.isEmpty()) continue;
            int pos = text.indexOf(name);
            if (pos < 0) {
                String shortName = name.replace("仓库", "");
                if (shortName.matches("[A-Za-z]")) {
                    Matcher am = Pattern.compile("(?i)" + Pattern.quote(shortName) + "\s*仓(?:库)?").matcher(text);
                    if (am.find()) pos = am.start();
                }
            }
            if (pos >= 0) found.add(new Object[]{pos, w});
        }
        // 支持 ID 2 / ID2 / 仓库 2 / 2号仓库
        if (found.isEmpty()) {
            Matcher m = Pattern.compile("(?i)\\bID\\s*[:：]?\\s*(\\d+)").matcher(text);
            while (m.find()) {
                Integer id = safeInt(m.group(1));
                for (Map<String, Object> w : warehouseList(userId)) {
                    if (Objects.equals(toInt(w.get("warehouse_id")), id)) found.add(new Object[]{m.start(), w});
                }
            }
        }
        found.sort(Comparator.comparingInt(a -> (Integer) a[0]));
        for (Object[] item : found) result.add(castMap(item[1]));
        return result;
    }

    private Map<String, Object> findWarehouse(Integer userId, String text) {
        for (Map<String, Object> w : warehouseList(userId)) {
            String name = String.valueOf(w.get("warehouse_name") == null ? "" : w.get("warehouse_name"));
            if (!name.isEmpty() && text.contains(name)) return w;
        }
        return null;
    }

    private Map<String, Object> findUser(Integer userId, String text, String path) {
        List<Map<String, Object>> users = backend.getList(userId, path);
        for (Map<String, Object> u : users) {
            String real = String.valueOf(u.get("real_name") == null ? "" : u.get("real_name"));
            String name = String.valueOf(u.get("username") == null ? "" : u.get("username"));
            if ((!real.isEmpty() && text.contains(real)) || (!name.isEmpty() && text.contains(name))) return u;
        }
        return null;
    }

    private Map<String, Object> findLocation(Integer userId, String text, boolean from) {
        List<Map<String, Object>> locations = backend.getList(userId, "/location/list");
        List<Object[]> matches = new ArrayList<>();
        for (Map<String, Object> loc : locations) {
            String name = String.valueOf(loc.get("location_name") == null ? "" : loc.get("location_name"));
            if (name.isEmpty()) continue;
            int pos = text.indexOf(name);
            if (pos >= 0) matches.add(new Object[]{pos, loc});
        }
        matches.sort(Comparator.comparingInt(a -> (Integer) a[0]));
        if (from) {
            // “从X移到Y”：第一个出现的是原库位
            if (!matches.isEmpty()) return castMap(matches.get(0)[1]);
            Matcher m = Pattern.compile("(?:原库位|从)\\s*[:：]?\\s*([A-Za-z0-9\\-]+)").matcher(text);
            if (m.find()) {
                for (Map<String, Object> loc : locations) {
                    if (m.group(1).equalsIgnoreCase(String.valueOf(loc.get("location_name")))) return loc;
                }
            }
        } else {
            // “从X移到Y”：最后一个出现的是目标库位
            if (!matches.isEmpty()) return castMap(matches.get(matches.size() - 1)[1]);
            Matcher m = Pattern.compile("(?:目标库位|移到|到)\\s*[:：]?\\s*([A-Za-z0-9\\-]+)").matcher(text);
            if (m.find()) {
                for (Map<String, Object> loc : locations) {
                    if (m.group(1).equalsIgnoreCase(String.valueOf(loc.get("location_name")))) return loc;
                }
            }
        }
        return null;
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> castMap(Object value) {
        return (Map<String, Object>) value;
    }

    private LocalDate extractDate(String text, String[] keywords) {
        String kw = String.join("|", Arrays.stream(keywords).map(Pattern::quote).toArray(String[]::new));
        Matcher m = Pattern.compile("(?:" + kw + ")\\s*(?:是|为|[:：])?\\s*(今天|昨天|明天|\\d{4}[-/年]\\d{1,2}[-/月]\\d{1,2}日?|\\d{1,2}[-/月]\\d{1,2}日?)").matcher(text);
        if (m.find()) return parseDateToken(m.group(1));
        return null;
    }

    private LocalDate extractDateBeforeKeywords(String text, String[] keywords) {
        String kw = String.join("|", Arrays.stream(keywords).map(Pattern::quote).toArray(String[]::new));
        Matcher m = Pattern.compile("(今天|昨天|明天|\\d{4}[-/年]\\d{1,2}[-/月]\\d{1,2}日?|\\d{1,2}[-/月]\\d{1,2}日?)\\s*(?:" + kw + ")").matcher(text);
        if (m.find()) return parseDateToken(m.group(1));
        return null;
    }

    private LocalDate extractFirstDate(String text) {
        Matcher m = Pattern.compile("(\\d{4}[-/年]\\d{1,2}[-/月]\\d{1,2}日?|\\d{1,2}[-/月]\\d{1,2}日?)").matcher(text);
        if (m.find()) return parseDateToken(m.group(1));
        return null;
    }

    private LocalDate parseDateToken(String token) {
        if (token == null) return null;
        String t = token.trim();
        if ("今天".equals(t)) return LocalDate.now();
        if ("昨天".equals(t)) return LocalDate.now().minusDays(1);
        if ("明天".equals(t)) return LocalDate.now().plusDays(1);
        String normalized = t.replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-");
        try {
            if (normalized.matches("\\d{4}-\\d{1,2}-\\d{1,2}")) return LocalDate.parse(normalized);
            if (normalized.matches("\\d{1,2}-\\d{1,2}")) {
                String[] p = normalized.split("-");
                return LocalDate.of(LocalDate.now().getYear(), Integer.parseInt(p[0]), Integer.parseInt(p[1]));
            }
        } catch (Exception ignored) {}
        return null;
    }

    private boolean containsDateLike(String text) {
        return Pattern.compile("\\d{4}[-/年]\\d{1,2}|\\d{1,2}[-/月]\\d{1,2}|今天|昨天|明天").matcher(text).find();
    }

    private Integer extractQuantity(String text) {
        Matcher m = Pattern.compile("(?:初始数量|入库数量|出库数量|数量|共|一共|调整数量)\\s*[:：]?\\s*(\\d{1,8})").matcher(text);
        if (m.find()) return safeInt(m.group(1));
        Matcher unit = Pattern.compile("(\\d{1,8})\\s*(?:kg|千克|盒|件|个|箱|份)").matcher(text);
        if (unit.find()) return safeInt(unit.group(1));
        Matcher only = Pattern.compile("^\\s*(\\d{1,8})\\s*(?:kg|千克|盒|件|个|箱|份)?\\s*$").matcher(text.trim());
        if (only.find()) return safeInt(only.group(1));
        return null;
    }

    private boolean isAdjustmentInstruction(String text) {
        if (Pattern.compile("多少空位|有哪些货物|哪些货物|有多少库存|什么状态|待办").matcher(text).find()) return false;
        return Pattern.compile("移动|移到|调整|移库|安排|空库位|全部|所有|都|整仓|有多少货物就").matcher(text).find();
    }

    private boolean looksLikeQuery(String text) {
        if (detectAction(text) != null) return false;
        // 任务进行中允许随时插问：疑问词、查询动词、名单/信息类表达都算查询，
        // 但不能把“货物是鸡肉”“生产日期是今天”“数量 100”等填槽回答误判成查询。
        return Pattern.compile(
                "[?？]|多少|几|哪些|哪个|什么|啥|谁|怎么|为什么|是否|有没有|能否|可不可以|吗|呢|"
                        + "库存|剩余|可用|待办|货物信息|商品信息|信息|列表|清单|查一下|查询|查查|查下|"
                        + "列出|列一下|列出来|看看|告诉我|介绍一下|给我看|给我查|都有什么|有什么|有哪些"
        ).matcher(text).find();
    }

    // ============================ 视图/存储 ============================

    private Map<String, Object> buildView(AgentTask task) {
        Map<String, Object> slots = loadSlots(task);
        List<Map<String, Object>> messages = loadMessages(task);
        Map<String, Object> result = loadResult(task);
        User user = userMapper.findById(task.getUserId());
        boolean allowed = CHAT.equals(task.getAction()) || permissionAllowed(task.getAction(), user);
        List<Map<String, Object>> fields = buildFields(task.getAction(), slots);
        List<Map<String, String>> missing = missingFields(task.getAction(), slots);
        boolean executed = "executed".equals(task.getStatus());
        boolean cancelled = "cancelled".equals(task.getStatus());

        Map<String, Object> permission = new LinkedHashMap<>();
        permission.put("allowed", allowed);
        permission.put("role", user == null ? "" : safe(user.getPosition()));
        permission.put("message", CHAT.equals(task.getAction()) ? "问答模式" : (allowed ? "具备执行权限" : permissionMessage(task.getAction())));

        Map<String, Object> card = null;
        if (!CHAT.equals(task.getAction()) && (executed || ("ready".equals(task.getStatus()) && missing.isEmpty()))) {
            Map<String, Object> c = new LinkedHashMap<>();
            c.put("title", task.getTitle());
            c.put("actionLabel", actionLabel(task.getAction()));
            c.put("summary", buildSummary(task.getAction(), slots));
            c.put("fields", fields);
            c.put("canExecute", !executed && allowed);
            c.put("executed", executed);
            c.put("result", result);
            card = c;
        }

        String lastAssistant = "";
        for (int i = messages.size() - 1; i >= 0; i--) {
            if ("assistant".equals(messages.get(i).get("role"))) {
                lastAssistant = String.valueOf(messages.get(i).get("content"));
                break;
            }
        }

        Map<String, Object> view = new LinkedHashMap<>();
        view.put("taskId", task.getTaskId());
        view.put("action", task.getAction());
        view.put("actionLabel", actionLabel(task.getAction()));
        view.put("status", cancelled ? "cancelled" : task.getStatus());
        view.put("title", task.getTitle());
        view.put("assistantMessage", lastAssistant);
        view.put("messages", messages);
        view.put("fields", fields);
        view.put("missing", missing);
        view.put("card", card);
        view.put("permission", permission);
        view.put("result", result);
        return view;
    }

    private List<Map<String, Object>> buildFields(String action, Map<String, Object> slots) {
        List<Map<String, Object>> fields = new ArrayList<>();
        if (action == null || CHAT.equals(action)) return fields;
        for (Slot slot : actionSlots(action)) {
            if (hasSlot(slot.key, slots)) fields.add(fieldValue(slot.key, slot.label, displayValue(slot.key, slots)));
        }
        if ((CREATE_QC.equals(action) || CREATE_INBOUND.equals(action) || CREATE_DEFECTIVE.equals(action)
                || CREATE_INVENTORY_CHECK.equals(action)) && !batchIdsOf(slots).isEmpty()) {
            List<String> ids = batchIdsOf(slots);
            fields.add(fieldValue("batchScope", "批次范围", ids.size() + " 个批次：" + String.join("、", ids)));
        }
        if (CREATE_ADJUSTMENT.equals(action) && hasSlot("fromWarehouse", slots) && hasSlot("toWarehouse", slots)) {
            String scope = slots.get("goodsName") == null ? "全部可用库存" : ("仅「" + slots.get("goodsName") + "」");
            if (intValue(slots.get("quantity")) > 0) scope += "，数量 " + slots.get("quantity");
            fields.add(fieldValue("adjustMode", "调整范围", scope + "，目标空库位自动分配"));
        }
        if (slots.get("inspectorName") != null) fields.add(fieldValue("inspector", "质检员", slots.get("inspectorName")));
        if (slots.get("priority") != null) fields.add(fieldValue("priority", "优先级", slots.get("priority")));
        if (slots.get("deadline") != null) fields.add(fieldValue("deadline", "截止日期", slots.get("deadline")));
        if (slots.get("remark") != null) fields.add(fieldValue("remark", "备注", slots.get("remark")));
        return fields;
    }

    private Object displayValue(String key, Map<String, Object> slots) {
        if ("goods".equals(key)) {
            String names = value(slots.get("goodsName"), "");
            if (names.contains("、")) return names;
            return names + "（" + value(slots.get("goodsCode"), "") + "）";
        }
        if ("batch".equals(key)) {
            String batch = value(slots.get("batchId"), "");
            String goods = value(slots.get("goodsName"), "");
            return batch + (goods.isEmpty() ? "" : "（" + goods + "）");
        }
        if ("warehouse".equals(key)) return value(slots.get("warehouseName"), "");
        if ("fromWarehouse".equals(key)) return value(slots.get("fromWarehouseName"), "");
        if ("toWarehouse".equals(key)) return value(slots.get("toWarehouseName"), "");
        if ("fromLocation".equals(key)) return value(slots.get("fromLocation"), "");
        if ("toLocation".equals(key)) return value(slots.get("toLocation"), "");
        return slots.get(key);
    }

    private boolean hasSlot(String key, Map<String, Object> slots) {
        String actual = key;
        if ("goods".equals(key)) actual = "goodsId";
        else if ("batch".equals(key)) actual = "batchId";
        else if ("warehouse".equals(key)) actual = "warehouseId";
        else if ("fromWarehouse".equals(key)) actual = "fromWarehouseId";
        else if ("toWarehouse".equals(key)) actual = "toWarehouseId";
        else if ("inspector".equals(key)) actual = "inspectorId";
        else if ("fromLocation".equals(key)) actual = "fromLocationId";
        else if ("toLocation".equals(key)) actual = "toLocationId";
        Object v = slots.get(actual);
        return v != null && !String.valueOf(v).isEmpty();
    }

    private String buildSummary(String action, Map<String, Object> slots) {
        switch (action) {
            case CREATE_BATCH:
                return "为 " + value(slots.get("goodsName"), "?") + " 新增批次：生产日期 " + value(slots.get("productionDate"), "?")
                        + "，到期日期 " + value(slots.get("expiryDate"), "?") + "，初始数量 " + value(slots.get("initialQuantity"), "?") + "。";
            case CREATE_INBOUND:
                if (!batchIdsOf(slots).isEmpty()) {
                    return "为 " + batchIdsOf(slots).size() + " 个批次（" + String.join("、", batchIdsOf(slots)) + "）创建「"
                            + value(slots.get("inboundType"), "?") + "」任务。";
                }
                return "为批次 " + value(slots.get("batchId"), "?") + " 创建「" + value(slots.get("inboundType"), "?") + "」任务。";
            case CREATE_QC:
                if (!batchIdsOf(slots).isEmpty()) {
                    List<String> ids = batchIdsOf(slots);
                    return "为 " + ids.size() + " 个批次（" + String.join("、", ids) + "）创建质检任务："
                            + value(slots.get("checkType"), "?") + "，质检员 " + value(slots.get("inspectorName"), "?") + "。";
                }
                return "为批次 " + value(slots.get("batchId"), "?") + " 创建质检任务：" + value(slots.get("checkType"), "?")
                        + "，质检员 " + value(slots.get("inspectorName"), "?") + "。";
            case CREATE_INVENTORY_CHECK:
                if (!batchIdsOf(slots).isEmpty()) {
                    return "创建盘点任务：" + value(slots.get("checkType"), "?") + "，范围 " + batchIdsOf(slots).size() + " 个批次。";
                }
                return "创建盘点任务：" + value(slots.get("checkType"), "?") + "，范围 " + value(slots.get("scopeValue"), "?") + "。";
            case CREATE_OUTBOUND:
                String outScope = hasSlot("goods", slots) ? ("货物「" + slots.get("goodsName") + "」") : "仓库全部货物";
                if (hasSlot("warehouse", slots)) outScope = "仓库「" + slots.get("warehouseName") + "」" + (hasSlot("goods", slots) ? ("的" + slots.get("goodsName")) : "全部货物");
                String outQty = Boolean.TRUE.equals(slots.get("allQuantity")) ? "全部可用库存" : ("数量 " + value(slots.get("quantity"), "?"));
                return "创建出库任务：" + outScope + "，" + outQty + "。";
            case CREATE_ADJUSTMENT:
                if (hasSlot("fromWarehouse", slots) && hasSlot("toWarehouse", slots)) {
                    String scope = slots.get("goodsName") == null ? "全部可用库存" : ("「" + slots.get("goodsName") + "」的全部可用库存");
                    String qtyText = intValue(slots.get("quantity")) > 0 ? ("，移动数量 " + slots.get("quantity")) : "";
                    return "将仓库「" + value(slots.get("fromWarehouseName"), "?") + "」的" + scope + "移动到仓库「"
                            + value(slots.get("toWarehouseName"), "?") + "」" + qtyText + "，目标空库位自动分配。";
                }
                return "创建库存调整：" + value(slots.get("batchId"), "?") + " 从 " + value(slots.get("fromLocation"), "?")
                        + " 移到 " + value(slots.get("toLocation"), "?") + "。";
            case CREATE_DEFECTIVE:
                if (!batchIdsOf(slots).isEmpty()) {
                    return "为 " + batchIdsOf(slots).size() + " 个批次（" + String.join("、", batchIdsOf(slots)) + "）创建次品处理任务。";
                }
                return "为批次 " + value(slots.get("batchId"), "?") + " 创建次品处理任务。";
            case UPLOAD_TEMP_HUMIDITY:
                return "上传 " + value(slots.get("warehouseName"), "?") + " 温湿度：温度 " + value(slots.get("temperature"), "?")
                        + "℃，湿度 " + value(slots.get("humidity"), "?") + "%。";
            default:
                return "任务";
        }
    }

    private String buildReply(String action, Map<String, Object> slots, String note) {
        List<Map<String, String>> missing = missingFields(action, slots);
        StringBuilder sb = new StringBuilder();
        if (note != null && !note.isEmpty()) sb.append(note).append(" ");
        if (!missing.isEmpty()) {
            sb.append("好的，我来帮你").append(actionLabel(action)).append("。还需要确认：");
            for (int i = 0; i < missing.size(); i++) {
                if (i > 0) sb.append("；");
                sb.append(i + 1).append("）").append(missing.get(i).get("label"))
                        .append("（").append(missing.get(i).get("example")).append("）");
            }
            sb.append("。也可以先问我库存/批次等信息。");
        } else {
            sb.append("信息已齐全，已生成任务卡片。请核对后点击『一键执行』；执行前不会写入系统。");
        }
        return sb.toString();
    }

    private boolean permissionAllowed(String action, User user) {
        if (user == null) return false;
        String position = safe(user.getPosition());
        if (CHAT.equals(action)) return true;
        if (UPLOAD_TEMP_HUMIDITY.equals(action)) {
            return position.contains("主管") || position.contains("质检员") || position.contains("温度检测员");
        }
        return position.contains("主管") || position.contains("仓库管理员");
    }

    private String permissionMessage(String action) {
        if (UPLOAD_TEMP_HUMIDITY.equals(action)) return "仅主管/质检员/温度检测员可上传温湿度";
        return "仅主管/仓库管理员可执行该任务";
    }

    private Set<String> batchIds(Integer userId) {
        Set<String> ids = new LinkedHashSet<>();
        for (Map<String, Object> b : backend.getList(userId, "/batch/list")) {
            if (b.get("batch_id") != null) ids.add(String.valueOf(b.get("batch_id")));
        }
        return ids;
    }

    private AgentTask loadOwned(Long taskId, Integer userId) {
        AgentTask task = agentTaskMapper.findByIdAndUser(taskId, userId);
        if (task == null) throw new BusinessException(1301, "任务不存在或无权访问");
        return task;
    }

    private Map<String, Object> loadSlots(AgentTask task) {
        if (task.getSlotsJson() == null || task.getSlotsJson().isBlank()) return new LinkedHashMap<>();
        try { return objectMapper.readValue(task.getSlotsJson(), new TypeReference<Map<String, Object>>() {}); }
        catch (Exception e) { return new LinkedHashMap<>(); }
    }

    private List<Map<String, Object>> loadMessages(AgentTask task) {
        if (task.getMessagesJson() == null || task.getMessagesJson().isBlank()) return new ArrayList<>();
        try { return objectMapper.readValue(task.getMessagesJson(), new TypeReference<List<Map<String, Object>>>() {}); }
        catch (Exception e) { return new ArrayList<>(); }
    }

    private Map<String, Object> loadResult(AgentTask task) {
        if (task.getResultJson() == null || task.getResultJson().isBlank()) return null;
        try { return objectMapper.readValue(task.getResultJson(), new TypeReference<Map<String, Object>>() {}); }
        catch (Exception e) { return null; }
    }

    private void appendMessage(List<Map<String, Object>> messages, String role, String content) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("role", role);
        m.put("content", content);
        m.put("time", LocalDateTime.now().format(TIME_FMT));
        messages.add(m);
        while (messages.size() > 60) messages.remove(0);
    }

    private Map<String, Object> fieldValue(String key, String label, Object value) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("key", key);
        m.put("label", label);
        m.put("value", value);
        return m;
    }

    private Map<String, String> field(String key, String label, String example) {
        Map<String, String> m = new LinkedHashMap<>();
        m.put("key", key);
        m.put("label", label);
        m.put("example", example);
        return m;
    }

    private String joinMissing(List<Map<String, String>> missing) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < missing.size(); i++) {
            if (i > 0) sb.append("、");
            sb.append(missing.get(i).get("label"));
        }
        return sb.toString();
    }

    private String writeJson(Object value) {
        try { return objectMapper.writeValueAsString(value); }
        catch (Exception e) { return "{}"; }
    }

    private String safe(String s) { return s == null ? "" : s.trim(); }
    private String value(Object v, String fallback) { return v == null ? fallback : String.valueOf(v); }
    private Integer safeInt(String s) { try { return Integer.parseInt(s); } catch (Exception e) { return null; } }
    private Integer toInt(Object v) {
        if (v == null) return null;
        if (v instanceof Number) return ((Number) v).intValue();
        try { return Integer.parseInt(String.valueOf(v)); } catch (Exception e) { return null; }
    }
    private int intValue(Object v) {
        Integer i = toInt(v);
        return i == null ? 0 : i;
    }

    private static class Slot {
        final String key;
        final String label;
        final String example;
        Slot(String key, String label, String example) {
            this.key = key;
            this.label = label;
            this.example = example;
        }
    }
}
