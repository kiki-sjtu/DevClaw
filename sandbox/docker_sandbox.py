"""Docker CLI adapter. Files are transferred via stdin/stdout as the container user."""
from __future__ import annotations

import subprocess


from deepagents.backends.sandbox import BaseSandbox
from deepagents.backends.protocol import (
    ExecuteResponse,
    FileUploadResponse,
    FileDownloadResponse,
)

from infra.logging import get_logger

logger = get_logger()


class DockerSandbox(BaseSandbox):
    """在一个加固 Docker 容器里执行命令、传输文件。

    本类只负责"使用"容器（执行命令、上传下载文件），
    容器的"生死"（创建、seed、销毁）由 docker_manager.py 负责。
    """

    def __init__(self, container_id: str, workdir: str = "/home/agent"):
        """
        参数
        ----
        container_id : str
            容器名称或 ID，由 docker_manager.create_one_sandbox() 生成，
            格式如 "devclaw-sbx-a1b2c3d4e5f6"。
        workdir : str
            容器内的默认工作目录，execute 执行命令时会 cd 到这里。
            默认 /home/agent，与 docker_manager 中 tmpfs 挂载点一致。
        """
        self.container_id = container_id
        self.workdir = workdir

    # ---------- 必须实现 1：唯一标识 ----------

    @property
    def id(self) -> str:
        """返回容器名作为沙箱的唯一标识，供框架层做路由和日志关联。"""
        return self.container_id

    # ---------- 必须实现 2：执行命令（同步）----------

    def execute(self, command: str, *, timeout: int | None = None, output_limit: int = 8000) -> ExecuteResponse:
        """在容器里跑一条 shell 命令，返回 ExecuteResponse。

        参数
        ----
        command : str
            要执行的 shell 命令字符串，会传给容器内的 sh -lc 执行。
            sh -l 表示以 login shell 启动，会加载 /etc/profile 等环境变量；
            -c 表示后面跟的是要执行的命令字符串。
        timeout : int | None
            命令超时秒数。超时后 subprocess.run 会抛 TimeoutExpired 异常，
            防止恶意代码（如死循环）无限占用资源。None 表示不限时。

        返回
        ----
        ExecuteResponse
            - output    : 命令输出文本（stdout + stderr 合并）
            - exit_code : 进程退出码，0 表示成功
            - truncated : 输出是否被截断
        """
        # docker exec -w 指定在容器内哪个目录下执行命令
        # sh -lc 把 command 当作一整条 shell 命令来跑，支持管道、重定向等语法
        proc = subprocess.run(
            ["docker", "exec", "-w", self.workdir, self.container_id, "sh", "-lc", command],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,   # 把 stderr 合并到 stdout，简化输出处理
            timeout=timeout or 90,
        )

        # 解码输出文本，遇到无法解码的字节用 U+FFFD (�) 替换，不会抛异常
        text = proc.stdout.decode("utf-8", errors="replace")

        # 判断是否需要截断：按调用方的长度预算保留尾部
        # 保留尾部而非头部，因为尾部通常包含错误信息和最终结果，对 agent 更有用
        # 这样做也避免巨量输出灌爆 LLM 的上下文窗口
        truncated = len(text) > output_limit

        return ExecuteResponse(
            output=text[-output_limit:],
            exit_code=proc.returncode,
            truncated=truncated,
        )

    # ---------- 必须实现 3：上传文件 ----------

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        """Write stdin as the non-root user so later edits have the correct owner."""
        script = ("from pathlib import Path; import sys; p=Path(sys.argv[1]); "
                  "p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(sys.stdin.buffer.read())")
        results = []
        for path, data in files:
            p = subprocess.run(["docker", "exec", "-i", self.container_id, "python", "-I",
                                "-c", script, path], input=data, capture_output=True, timeout=30)
            results.append(FileUploadResponse(path=path, error="permission_denied" if p.returncode else None))
        return results

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        results = []
        for path in paths:
            p = subprocess.run(["docker", "exec", self.container_id, "cat", "--", path],
                               capture_output=True, timeout=30)
            results.append(FileDownloadResponse(path=path, content=None if p.returncode else p.stdout,
                                                error="file_not_found" if p.returncode else None))
        return results
