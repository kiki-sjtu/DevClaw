from __future__ import annotations
import time
from obs.metrics import SANDBOX_CREATE_DURATION
import asyncio
import uuid
from pathlib import Path

from infra.settings import get_settings          # 统一配置：镜像名、资源限制、runtime 等
from infra.logging import get_logger              # 结构化日志
from sandbox.docker_sandbox import DockerSandbox  # 容器操作封装（execute / upload / download）

logger = get_logger()



async def _run(cmd: list[str]) -> tuple[int, str]:
    """Run a Docker lifecycle command off the event loop."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,       # 捕获标准输出
        stderr=asyncio.subprocess.STDOUT,     # stderr 重定向到 stdout，统一处理
    )
    out, _ = await proc.communicate()

    return (
        proc.returncode if proc.returncode is not None else -1,
        out.decode("utf-8", errors="replace"),
    )



async def create_one_sandbox() -> DockerSandbox:
    """Start a network-isolated workspace with a read-only root filesystem."""
    start = time.perf_counter()
    s = get_settings()

    name = f"devclaw-sbx-{uuid.uuid4().hex[:12]}"

    workdir = s.sandbox_workdir

    tmpfs_opt = f"{workdir}:rw,exec,size=512m,uid=1000"

    code, out = await _run([
        "docker", "run",
        "-d",                                       # 后台运行（detached），不阻塞当前进程
        "--name", name,                             # 容器名，后续通过它操作容器

        "--runtime", s.sandbox_runtime,             # runc / runsc(gVisor) / kata(microVM)

        "--network", "none",                        # 彻底断网，无 eth0，只有 lo

        "--cap-drop", "ALL",                        # 丢弃全部 Linux capabilities
        "--security-opt", "no-new-privileges",      # 禁止通过 setuid / setgid / execve 提权

        "--read-only",                              # 根文件系统只读，容器内无法篡改系统文件
        "--tmpfs", tmpfs_opt,                       # 工作目录挂 tmpfs，这是唯一可写区域
        "--tmpfs", "/tmp:rw,exec,size=128m,uid=1000",

        "--memory", s.sandbox_mem_limit,            # 内存上限（如 "1g"），OOM 时内核直接杀进程
        "--memory-swap", s.sandbox_mem_limit,       # swap 设成和 memory 一样，实际上禁用 swap
        "--pids-limit", str(s.sandbox_pids_limit),  # 最大进程/线程数（如 256），防 fork 炸弹
        "--cpus", s.sandbox_cpus,                   # CPU 配额（如 "1.0" = 1 核），防 CPU 独占

        "--user", "1000:1000",                      # 以 uid=1000 / gid=1000 运行，非 root

        "-w", workdir,                              # 设置容器内默认工作目录
        s.sandbox_image,                            # 使用的镜像（预装 Python 与测试依赖）
        "sleep", "infinity",                        # 入口命令：无限睡眠，保持容器常驻
    ])

    if code != 0:
        raise RuntimeError(f"起沙箱容器失败：{out}")

    logger.info("加固容器已起：{}（runtime={}）", name, s.sandbox_runtime)

    SANDBOX_CREATE_DURATION.observe(time.perf_counter() - start)

    return DockerSandbox(container_id=name, workdir=workdir)



async def seed_project(sandbox, root=None):
    """Copy only the example workspace, as the unprivileged container user."""
    root = root or Path(__file__).resolve().parents[1]
    files = [root / "AGENTS.md"]
    for directory in ("app", "tests", "skills"):
        files.extend(p for p in (root / directory).rglob("*")
                     if p.is_file() and p.suffix in {".py", ".md"} and not p.is_symlink())
    payload = [(sandbox.workdir + "/" + f.relative_to(root).as_posix(), f.read_bytes())
               for f in files]
    results = await asyncio.to_thread(sandbox.upload_files, payload)
    if len(results) != len(payload) or any(r.error for r in results):
        raise RuntimeError("Failed to populate isolated workspace")


async def destroy_sandbox(sandbox):
    code, _ = await _run(["docker", "rm", "-f", sandbox.container_id])
    if code:
        logger.error("Docker cleanup failed for {}", sandbox.container_id)
