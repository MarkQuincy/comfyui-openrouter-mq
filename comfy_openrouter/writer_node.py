"""OpenRouter Prompt Writer node: task + images -> one medium-length prompt.

A cheap vision chat model looks at the images and the task and writes the prompt.
``write()`` holds the logic and works on pixels tuples, so it is testable without
torch. Same inputs give the cached prompt without a new (paid) call.
"""

import hashlib
import json
import logging
import time

from . import models as model_list
from .client import supported_params
from .generate_node import NO_MODELS, SEED_MAX, find_model, make_client, model_choices
from .images import data_url, encode_png, pixel_hash
from .prompt_node import CATEGORY

log = logging.getLogger("comfyui-openrouter")

CACHE_FILE = model_list.USER_DIR / "prompt_cache.json"
CACHE_MAX = 500
MAX_SIDE = 1024  # images are shrunk to this before sending (fewer tokens, lower cost)
# Room for "thinking" models: their reasoning counts against this limit. Only the
# tokens actually used are billed.
MAX_TOKENS = 4000
REASONING = {"effort": "low", "exclude": True}  # sent only to models that list "reasoning"

INSTRUCTIONS = """\
You write prompts for AI image and video generation models.
You get a task and usually one or more reference images. Look at the images closely and \
understand what in them matters for the task (subject, identity, clothing, pose, setting, \
light, style, camera). Then write ONE prompt that tells the generation model exactly what \
to produce to fulfil the task.
Rules:
- 60 to 150 words, plain descriptive sentences, concrete and literal.
- Describe what should be in the result, not what is in the images, unless it should stay.
- Mention what must stay the same from the references (face, outfit, colors) when relevant.
- Include composition, lighting and style details that fit the task.
- No negative phrasing lists, no quality-tag spam, no explanations, no headings.
- Write in English unless the task asks for another language.
Reply with the prompt text only."""


# -- cache ---------------------------------------------------------------------------


def cache_key(model_id, instructions, task, seed, hashes):
    raw = json.dumps([model_id, instructions, task, seed, list(hashes)], ensure_ascii=True)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def load_cache(path=None):
    try:
        data = json.loads((path or CACHE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_cache(cache, path=None):
    path = path or CACHE_FILE
    newest = sorted(cache.items(), key=lambda kv: kv[1].get("at", 0))[-CACHE_MAX:]
    model_list._write_json(path, dict(newest))


# -- logic ---------------------------------------------------------------------------


def clean(text):
    """Strip whitespace and quotes the model put around the whole prompt."""
    text = text.strip()
    for left, right in (('"', '"'), ("'", "'"), ("“", "”"), ("```", "```")):
        if len(text) > len(left) + len(right) and text.startswith(left) \
                and text.endswith(right):
            text = text[len(left):-len(right)].strip()
    return text


def build_payload(model_info, task, seed, pixels_list, instructions=INSTRUCTIONS):
    content = [{"type": "text", "text": task.strip()}]
    content += [{"type": "image_url", "image_url": {"url": data_url(encode_png(p))}}
                for p in pixels_list]
    payload = {
        "model": model_info["id"],
        "messages": [{"role": "system", "content": instructions.strip()},
                     {"role": "user", "content": content}],
        "max_tokens": MAX_TOKENS,
    }
    supported = supported_params(model_info)
    if "seed" in supported:
        payload["seed"] = seed
    if "reasoning" in supported:  # keep thinking short so the answer fits
        payload["reasoning"] = dict(REASONING)
    return payload


def write(client, model_info, task, seed, pixels_list, cache_path=None):
    """Returns ``(prompt, info)``. Uses the cache when the same inputs were run before."""
    if not task or not task.strip():
        raise ValueError("Task is empty: describe what you want the prompt for")
    instructions = INSTRUCTIONS
    hashes = [pixel_hash(p) for p in pixels_list]
    key = cache_key(model_info["id"], instructions, task, seed, hashes)
    cache = load_cache(cache_path)
    info = {"model": model_info["id"], "seed": seed, "images": len(pixels_list)}

    hit = cache.get(key)
    if isinstance(hit, dict) and hit.get("prompt"):
        return hit["prompt"], {**info, "cost_usd": 0.0, "cached": True}

    text, cost, finish = client.chat(build_payload(model_info, task, seed, pixels_list))
    prompt = clean(text)
    if not prompt:
        if finish == "length":
            raise RuntimeError(f"{model_info['id']} used all {MAX_TOKENS} tokens (probably on "
                               f"thinking) and wrote no prompt; try a non-thinking model")
        raise RuntimeError(f"{model_info['id']} returned no text "
                           f"(finish: {finish or 'unknown'}); try another model")
    cache[key] = {"prompt": prompt, "model": model_info["id"], "cost_usd": cost,
                  "at": time.time()}
    save_cache(cache, cache_path)
    return prompt, {**info, "cost_usd": cost, "cached": False}


def info_text(info):
    cost = info["cost_usd"]
    lines = [f"model: {info['model']}",
             "cost: " + ("unknown" if cost is None else f"${cost:.5f}")
             + (" (cached, no call)" if info["cached"] else ""),
             f"seed: {info['seed']}",
             f"images: {info['images']}"]
    return "\n".join(lines)


def shrink(tensor, max_side=MAX_SIDE):
    """Scale a ComfyUI IMAGE batch down so its longest side is ``max_side``."""
    import torch.nn.functional as F  # ships with ComfyUI

    h, w = tensor.shape[1], tensor.shape[2]
    if max(h, w) <= max_side:
        return tensor
    scale = max_side / max(h, w)
    size = (max(1, round(h * scale)), max(1, round(w * scale)))
    out = F.interpolate(tensor.movedim(-1, 1), size=size, mode="area")
    return out.movedim(1, -1)


class OpenRouterPromptWriter:
    CATEGORY = CATEGORY
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("prompt", "info")
    FUNCTION = "run"
    OUTPUT_NODE = True  # so the written prompt and cost show on the node

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "task": ("STRING", {"multiline": True, "default": "", "tooltip":
                         "What you want, e.g. 'full-body photo of this woman walking "
                         "in a park, same face and dress'."}),
                "model": (model_choices(make_client(), kind="chat"),),
                "seed": ("INT", {"default": 0, "min": 0, "max": SEED_MAX,
                                 "control_after_generate": True, "tooltip":
                                 "Randomize: a new prompt every run. Fixed: same task and "
                                 "images reuse the saved prompt, no new call."}),
            },
            "optional": {
                "ref_1": ("IMAGE",),
                "ref_2": ("IMAGE",),
                "ref_3": ("IMAGE",),
                "ref_4": ("IMAGE",),
            },
        }

    @classmethod
    def VALIDATE_INPUTS(cls, model):
        if model == NO_MODELS:
            return "No OpenRouter models available: set OPENROUTER_API_KEY and restart ComfyUI"
        return True

    def run(self, task, model, seed,
            ref_1=None, ref_2=None, ref_3=None, ref_4=None):
        from .images import tensor_to_pixels

        client = make_client()
        if client is None:
            raise RuntimeError("OPENROUTER_API_KEY is not set (set it and restart ComfyUI)")
        model_info = find_model(model_list.id_from_label(model), client, kind="chat")

        pixels_list = []
        for ref in (ref_1, ref_2, ref_3, ref_4):
            if ref is not None:
                pixels_list.extend(tensor_to_pixels(shrink(ref)))

        prompt, info = write(client, model_info, task, seed, pixels_list)
        log.info("[OpenRouter] prompt writer (%s): %s", info["model"],
                 "cached" if info["cached"] else "new")
        ui = {"openrouter": [{"cost_usd": info["cost_usd"], "model": info["model"]}],
              "openrouter_prompt": [prompt]}
        return {"ui": ui, "result": (prompt, info_text(info))}
