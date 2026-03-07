# 构建命令： docker build -t nekro-agent-ffmpeg:latest -f bilidown_plugin/Dockerfile .
FROM kromiose/nekro-agent:latest
WORKDIR /app
RUN uv sync
RUN sed -i 's/deb.debian.org/mirrors.aliyun.com/g' /etc/apt/sources.list && \
    sed -i 's/security.debian.org/mirrors.aliyun.com\/debian-security/g' /etc/apt/sources.list
RUN apt update && apt install -y \
    ffmpeg \
    && apt clean \
    && rm -rf /var/lib/apt/lists/*
ENTRYPOINT ["uv", "run", "--no-sync", "bot", "--env=prod"]