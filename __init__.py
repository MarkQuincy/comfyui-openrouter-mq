"""ComfyUI entry point for the OpenRouter node pack."""

if __package__:  # loaded by ComfyUI as a package
    from .comfy_openrouter.context_node import OpenRouterContext
    from .comfy_openrouter.generate_node import OpenRouterGenerate
    from .comfy_openrouter.prompt_node import OpenRouterPrompt
    from .comfy_openrouter.report_node import OpenRouterCostReport
    from .comfy_openrouter.routes import register as register_routes
    from .comfy_openrouter.speak_node import OpenRouterSpeak
    from .comfy_openrouter.video_node import OpenRouterVideo
    from .comfy_openrouter.writer_node import OpenRouterPromptWriter
else:  # pytest imports the repo root __init__.py as a plain module
    from comfy_openrouter.context_node import OpenRouterContext
    from comfy_openrouter.generate_node import OpenRouterGenerate
    from comfy_openrouter.prompt_node import OpenRouterPrompt
    from comfy_openrouter.report_node import OpenRouterCostReport
    from comfy_openrouter.routes import register as register_routes
    from comfy_openrouter.speak_node import OpenRouterSpeak
    from comfy_openrouter.video_node import OpenRouterVideo
    from comfy_openrouter.writer_node import OpenRouterPromptWriter

register_routes()  # balance + refresh routes; does nothing outside ComfyUI

NODE_CLASS_MAPPINGS = {
    "OpenRouterPrompt": OpenRouterPrompt,
    "OpenRouterPromptWriter": OpenRouterPromptWriter,
    "OpenRouterContext": OpenRouterContext,
    "OpenRouterGenerate": OpenRouterGenerate,
    "OpenRouterSpeak": OpenRouterSpeak,
    "OpenRouterVideo": OpenRouterVideo,
    "OpenRouterCostReport": OpenRouterCostReport,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "OpenRouterPrompt": "OpenRouter Prompt",
    "OpenRouterPromptWriter": "OpenRouter Prompt Writer",
    "OpenRouterContext": "OpenRouter Context",
    "OpenRouterGenerate": "OpenRouter Generate",
    "OpenRouterSpeak": "OpenRouter Speak",
    "OpenRouterVideo": "OpenRouter Video",
    "OpenRouterCostReport": "OpenRouter Cost Report",
}

WEB_DIRECTORY = "./web"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
