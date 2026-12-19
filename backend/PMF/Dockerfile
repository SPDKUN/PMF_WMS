# ==========================================================================
# PMF_WMS 后端镜像（Spring Boot 3.5.4 / Java 17）
# 多阶段构建：
#   1) build   —— maven:3.9-eclipse-temurin-17（JDK 17）拉依赖并打包
#   2) runtime —— eclipse-temurin:17-jre（Ubuntu 基础镜像，自带 bash，
#                 docker-compose.yml 中的健康检查用 bash 的 /dev/tcp 探测端口）
# 构建上下文：backend/PMF（见 .dockerignore）
# ==========================================================================

# ---------- 阶段 1：构建 ----------
FROM maven:3.9-eclipse-temurin-17 AS build
WORKDIR /build

# 先只拷贝 pom.xml 并预下载依赖，利用 Docker 层缓存：
# 源码变化时无需重新下载依赖，只有 pom.xml 变化才会让下面这层失效
COPY pom.xml ./
RUN mvn -q -B -DskipTests dependency:go-offline

# 再拷贝源码（含 src/main/java 下的 MyBatis XML，pom.xml 的 resources 已配置将其打入 jar）
COPY src ./src
RUN mvn -q -B -DskipTests package

# ---------- 阶段 2：运行 ----------
FROM eclipse-temurin:17-jre
# 时区与字符集：与项目 application.yaml 中 Asia/Shanghai 一致，避免日志/数据库时间偏差
ENV TZ=Asia/Shanghai \
    LANG=C.UTF-8

WORKDIR /app
# 构建产物固定为 target/PMF-0.0.1-SNAPSHOT.jar（pom.xml 的 artifactId/version）
COPY --from=build /build/target/PMF-0.0.1-SNAPSHOT.jar /app/app.jar

EXPOSE 8088
# 单实例端口由 docker-compose.yml 的 SERVER_PORT 覆盖（backend-a=8088 / backend-b=8089）
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
