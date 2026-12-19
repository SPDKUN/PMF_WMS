// 知识库 / RAG / GraphRAG 前端公共工具：接口字段归一化与错误提示。
// 后端 Spring 统一返回 { code, msg, data }，这里对字段名做兼容，避免后端字段微调导致页面空白。

// 从对象中按候选字段名依次取值
export function pick(obj, keys, fallback = null) {
  if (!obj || typeof obj !== 'object') return fallback
  for (const key of keys) {
    if (obj[key] !== undefined && obj[key] !== null && obj[key] !== '') return obj[key]
  }
  return fallback
}

// 统一从 {code,msg,data} 的 data 中取出数组（兼容直接数组 / list / records ...）
export function extractList(data, depth = 0) {
  if (!data) return []
  if (Array.isArray(data)) return data
  if (typeof data !== 'object') return []
  const keys = ['list', 'records', 'rows', 'items', 'documents', 'kbs', 'knowledgeBases', 'data']
  for (const key of keys) {
    if (Array.isArray(data[key])) return data[key]
  }
  // 兼容 { data: { records: [...] } } 这类再包一层的结构
  if (depth < 3 && data.data && typeof data.data === 'object' && !Array.isArray(data.data)) {
    return extractList(data.data, depth + 1)
  }
  return []
}

// 知识库对象归一化
export function normalizeKb(raw) {
  return {
    id: Number(pick(raw, ['kbId', 'kb_id', 'knowledgeBaseId', 'knowledge_base_id', 'id'], 0)),
    name: String(pick(raw, ['name', 'kbName', 'kb_name', 'title'], '未命名知识库')),
    description: String(pick(raw, ['description', 'desc', 'remark'], '')),
    docCount: Number(pick(raw, ['docCount', 'doc_count', 'documentCount', 'docNum'], 0)) || 0,
    createdAt: pick(raw, ['createdAt', 'created_at', 'createTime'], ''),
    updatedAt: pick(raw, ['updatedAt', 'updated_at', 'updateTime'], ''),
    raw,
  }
}

// 取文件扩展名（小写，不含点）
export function fileExt(filename) {
  if (!filename || typeof filename !== 'string') return ''
  const idx = filename.lastIndexOf('.')
  if (idx < 0) return ''
  return filename.slice(idx + 1).toLowerCase()
}

// 知识库文档对象归一化
export function normalizeDoc(raw) {
  const filename = String(
    pick(raw, ['filename', 'fileName', 'file_name', 'originalName', 'originalFilename', 'name'], '未命名文档')
  )
  let fileType = pick(raw, ['fileType', 'file_type', 'type', 'ext', 'extension'], '')
  if (!fileType) fileType = fileExt(filename)
  return {
    docId: Number(pick(raw, ['docId', 'doc_id', 'documentId', 'document_id', 'fileId', 'id'], 0)),
    filename,
    fileType: String(fileType || '-').toUpperCase(),
    size: Number(pick(raw, ['size', 'fileSize', 'file_size', 'bytes'], 0)) || 0,
    status: raw ? pick(raw, ['status', 'parseStatus', 'parse_status'], undefined) : undefined,
    chunkCount: pick(raw, ['chunkCount', 'chunk_count', 'chunks', 'chunkNum', 'chunk_num', 'chunksCount'], null),
    createdAt: String(
      pick(raw, ['createdAt', 'created_at', 'uploadTime', 'upload_time', 'createTime', 'updatedAt', 'updateTime'], '')
    ),
    raw,
  }
}

// 日期时间格式化：把 Spring 的 2026-11-21T10:00:00 / 带毫秒时区 统一成 2026-11-21 10:00:00
export function formatDateTime(value) {
  if (!value) return ''
  if (typeof value === 'string') {
    const match = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})/.exec(value)
    if (match) return match[1] + ' ' + match[2]
    return value
  }
  return String(value)
}

// 字节数格式化
export function formatSize(bytes) {
  const n = Number(bytes)
  if (!n || n < 0) return '-'
  if (n < 1024) return n + ' B'
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB'
  if (n < 1024 * 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + ' MB'
  return (n / 1024 / 1024 / 1024).toFixed(2) + ' GB'
}

// 图谱接口数据归一化为 ECharts graph 可直接使用的 { nodes, links }
// 兼容 Spring 包装 { code,data:{nodes,edges} }、graph-service 原始 { ok,nodes,edges }、{ graph:{...} }
export function normalizeGraph(payload) {
  let root = payload
  for (let i = 0; i < 3 && root && typeof root === 'object'; i++) {
    if (Array.isArray(root.nodes) || Array.isArray(root.edges) || Array.isArray(root.links)) break
    if (root.graph && typeof root.graph === 'object') {
      root = root.graph
      continue
    }
    if (root.data && typeof root.data === 'object' && !Array.isArray(root.data)) {
      root = root.data
      continue
    }
    break
  }
  const rawNodes =
    root && (Array.isArray(root.nodes) ? root.nodes : Array.isArray(root.vertices) ? root.vertices : [])
  const rawEdges =
    root && (Array.isArray(root.edges) ? root.edges : Array.isArray(root.links) ? root.links : [])

  const nodes = []
  const nodeMap = new Map()
  rawNodes.forEach((n, index) => {
    const id = String(pick(n, ['id', 'entity_id', 'entityId'], index))
    if (nodeMap.has(id)) return
    const category = String(pick(n, ['category', 'type', 'entityType'], '实体'))
    const value = Number(pick(n, ['value', 'weight', 'count'], 1)) || 1
    const node = {
      id,
      name: String(pick(n, ['name', 'label', 'entity'], id)),
      category,
      value,
      degree: 0,
      raw: n,
    }
    nodeMap.set(id, node)
    nodes.push(node)
  })

  const links = []
  rawEdges.forEach((e) => {
    const source = String(pick(e, ['source', 'from', 'source_id'], ''))
    const target = String(pick(e, ['target', 'to', 'target_id'], ''))
    if (!nodeMap.has(source) || !nodeMap.has(target)) return
    const weight = Number(pick(e, ['weight', 'value', 'count'], 1)) || 1
    const label = String(pick(e, ['label', 'relation', 'type'], '共现'))
    nodeMap.get(source).degree += 1
    nodeMap.get(target).degree += 1
    links.push({ source, target, value: weight, label, raw: e })
  })
  return { nodes, links }
}

// RAG 引用归一化
export function normalizeCitations(list) {
  if (!Array.isArray(list)) return []
  return list.map((c) => ({
    filename: String(
      pick(c, ['filename', 'fileName', 'file_name', 'docName', 'doc_name'], '') ||
        ('文档 ' + (pick(c, ['doc_id', 'docId'], '') || ''))
    ),
    text: String(pick(c, ['text', 'snippet', 'content', 'chunk'], '')),
    score: pick(c, ['score', 'similarity'], null),
    chunkId: pick(c, ['chunk_id', 'chunkId'], ''),
  }))
}

// GraphRAG 图谱命中信息归一化
export function normalizeGraphInfo(graph) {
  if (!graph) return null
  if (typeof graph === 'string') {
    const text = graph.trim()
    return text ? { text, nodeCount: null, edgeCount: null, names: [], context: '' } : null
  }
  if (typeof graph !== 'object') return null
  const { nodes, links } = normalizeGraph(graph)
  const context = typeof graph.context === 'string' ? graph.context : ''
  if (!nodes.length && !links.length) {
    const text = context.trim()
    return text ? { text, nodeCount: null, edgeCount: null, names: [], context: '' } : null
  }
  return {
    nodeCount: nodes.length,
    edgeCount: links.length,
    names: nodes.slice(0, 8).map((n) => n.name),
    context,
    text: '',
  }
}

// 从请求异常中提取后端提示；blob 响应（如下载出错）也能解析出 msg。
export async function getErrorMessage(error, fallback = '操作失败，请稍后重试') {
  if (!error) return fallback
  const respData = error.response && error.response.data
  let backendMsg = ''
  if (respData instanceof Blob) {
    try {
      const text = await respData.text()
      const json = JSON.parse(text)
      backendMsg = (json && (json.msg || json.message || json.error)) || ''
    } catch (e) {
      backendMsg = ''
    }
  } else if (respData && typeof respData === 'object') {
    backendMsg = respData.msg || respData.message || respData.error || ''
  } else if (typeof respData === 'string') {
    backendMsg = respData
  }
  if (!backendMsg) backendMsg = (error && (error.msg || error.message)) || ''
  if (backendMsg && !/^network error$/i.test(backendMsg) && !/timeout/i.test(backendMsg)) {
    return backendMsg
  }
  return fallback
}
