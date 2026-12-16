from deepagents import HarnessProfile, register_harness_profile


QWEN_PROFILE_VERSION = "qwen-profile-v1"


def _qwen_profile() -> HarnessProfile:
    return HarnessProfile(
        excluded_middleware={"AnthropicPromptCachingMiddleware"},

        system_prompt_suffix=(
            "（模型适配规则）输出与产出务必简洁、严格遵循团队格式；"
            "调用工具时一次只做一件明确的事，参数完整、路径用绝对路径。"
        ),

        tool_description_overrides={
            "write_todos": "把任务拆成有序清单并随进展更新；每条只写一个可执行步骤。",
        },
    )


def register_qwen_profiles() -> None:
    """注册 qwen 的 Harness Profile（在应用/脚本启动早期调用一次）。

    用 provider 级 key 'openai' 注册——因为 qwen 走 OpenAI 兼容接口
    （model_provider='openai'）。只想对某个具体模型生效就用 model 级 key 'openai:qwen-max'。
    """
    register_harness_profile("openai", _qwen_profile())
