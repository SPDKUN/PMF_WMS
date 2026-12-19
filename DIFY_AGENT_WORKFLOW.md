# Dify Agent 任务模式工作流说明

## 1. 应用信息

- 地址：http://localhost
- 账号：admin@example.com / <DIFY_ADMIN_PASSWORD>
- 应用名：WMS Agent 任务模式（Dify演示）
- app_id：dd00c4d7-0b52-4316-8a3e-93973549bf02
- 模式：Workflow（工作流）
- 状态：已发布、已实测

## 2. 工作流结构

~~~text
Start（message / task_id / execute）
  → 选择 Agent 接口（Code：根据 task_id 和 execute 拼 API 地址）
  → 调用 Agent API（HTTP Request）
  → 整理任务结果（Code：解析 taskId/status/assistantMessage/card）
  → End（answer / task_id / status）
~~~

### 输入变量

| 变量 | 必填 | 说明 |
|---|---|---|
| message | 是 | 自然语言任务或追问，例如“我要新增一个批次” |
| task_id | 否 | 第一次留空；后续把上一轮输出的任务 ID 填进来 |
| execute | 否 | 填“是”表示调用一键执行；否则留空或填“否” |

### 输出变量

| 变量 | 说明 |
|---|---|
| answer | 整理后的 AI 回复 + 任务卡片摘要 + 待补字段 |
| task_id | 新建/继续的任务 ID |
| status | collecting / ready / executed |

## 3. 它调用什么

Dify 通过 HTTP 调用 PMF_WMS 自研 Agent API：

- 新建任务：POST http://host.docker.internal:8088/agent/task
- 继续任务：POST http://host.docker.internal:8088/agent/task/{taskId}/message
- 一键执行：POST http://host.docker.internal:8088/agent/task/{taskId}/execute

Dify 只负责流程编排和结果展示；任务解析、槽位、权限、业务校验仍然由 PMF_WMS 的 AgentService 完成。

## 4. 演示步骤（推荐 90 秒）

### 第一次：新建任务

打开 Dify → 工作室 → WMS Agent 任务模式（Dify演示）→ 测试运行：

- message：我要新增一个批次
- task_id：留空
- execute：否

输出示例：

~~~text
任务ID：215
状态：collecting
好的，我来帮你新增批次。还需要确认：1）货物...
~~~

### 第二次：任务中插问

用上一步的 task_id，再运行一次：

- message：有什么货物
- task_id：215
- execute：否

输出会显示货物列表，同时任务 ID 保持不变，说明 Dify 在帮我们串多轮状态。

### 第三次：补齐字段

- message：货物是鸡肉，今天生产，2026-12-31到期，数量100
- task_id：215
- execute：否

输出状态变成 ready，并显示任务卡片字段。

### 第四次：执行

- message：执行任务
- task_id：215
- execute：是

输出状态 executed，并显示已创建的批次号。

> 演示时不要用已经执行过的旧 task_id；每次从“我要新增一个批次”重新开始一个任务。

## 5. 实测结果

已实测通过：

1. 新建“鸡肉批次 100”任务，状态 ready；
2. 使用 task_id 调用执行接口，状态 executed；
3. 创建批次 B20261128002（鸡肉），状态待检；
4. Dify 工作流执行记录、HTTP 节点、Code 节点、End 输出均正常。

## 6. 现场兜底

| 情况 | 处理 |
|---|---|
| Dify 打不开 | 运行 DIFY_START.ps1，等 30 秒 |
| Agent API 调用失败 | 检查后端 8088 是否运行；WSL relay 8088 是否 active |
| 输出“任务ID：无” | 第一次运行 task_id 留空是正常的；后续要复制任务 ID |
| execute=是 没执行 | 确认 task_id 不为空、任务状态是 ready |
| 页面 502 | 检查 Dify API 容器和 localhost:80 代理 |

## 7. 注意

- 工作流里带有本地演示 JWT，属于本机演示配置，不要上传公开仓库；
- Dify 只是 Agent 的编排/展示层，不是主系统依赖；
- 工作流的多轮状态通过 task_id 传递，这是有意设计的“任务状态机”展示，不是 Dify 自主记忆。
