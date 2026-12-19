"""统一错误类型：所有 HTTP 错误都输出 {"ok":false,"code":...,"message":...}。"""


class GraphError(Exception):
    """业务/接口异常，带 HTTP 状态码与契约错误码。"""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class StoreUnavailable(GraphError):
    """图存储不可用（Neo4j 连不上且未启用 SQLite 回退）。"""

    def __init__(self, message: str = "图数据库不可用"):
        super().__init__(503, "GRAPH_UNAVAILABLE", message)
