"""M7: Prompt Writer (fake transport, no torch, no money)."""

import pytest

from comfy_openrouter import models as model_list
from comfy_openrouter import writer_node as w
from comfy_openrouter.client import OpenRouterClient
from comfy_openrouter.images import pixel_hash
from fakes import FAKE_CHAT_MODELS, FakeTransport

PRICEY, CHEAP = FAKE_CHAT_MODELS[0], FAKE_CHAT_MODELS[1]
IMG = (2, 1, "RGB", bytes([255, 0, 0, 0, 0, 255]))
TASK = "Full-body shot of this woman walking in a park, same face and dress."


def client_with(fake):
    return OpenRouterClient("k", transport=fake, sleep=lambda s: None)


@pytest.fixture
def cache(tmp_path):
    return tmp_path / "prompt_cache.json"


def chat_posts(fake):
    return [c for c in fake.posts() if c[1].endswith("/chat/completions")]


def test_vision_models_cheapest_first_routers_left_out():
    keep = model_list.vision_chat_models(FAKE_CHAT_MODELS)
    assert [m["id"] for m in keep] == ["fake/vision-pricey", "fake/vision-cheap"]
    assert model_list.dropdown(keep, kind="chat") == ["fake / vision-cheap",
                                                      "fake / vision-pricey"]
    # favorites still come first
    assert model_list.dropdown(keep, ["fake/vision-pricey"], kind="chat")[0] == \
        "★ fake / vision-pricey"


def test_request_shape_and_answer(cache):
    fake = FakeTransport()
    prompt, info = w.write(client_with(fake), PRICEY, TASK, 7, [IMG], cache)
    assert prompt == "A full-body photo of the same woman walking in a sunny park."
    assert info["cost_usd"] == 0.0002 and info["cached"] is False and info["images"] == 1
    (_, url, _, payload), = chat_posts(fake)
    assert payload["model"] == "fake/vision-pricey"
    assert payload["seed"] == 7  # model lists seed
    assert payload["reasoning"] == {"effort": "low", "exclude": True}  # lists reasoning
    assert payload["max_tokens"] == w.MAX_TOKENS
    system, user = payload["messages"]
    assert system == {"role": "system", "content": w.INSTRUCTIONS}
    assert user["content"][0] == {"type": "text", "text": TASK}
    assert user["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_seed_not_sent_when_unsupported(cache):
    fake = FakeTransport()
    w.write(client_with(fake), CHEAP, TASK, 3, [], cache)
    (_, _, _, payload), = chat_posts(fake)
    assert "seed" not in payload and "reasoning" not in payload
    assert payload["messages"][1]["content"] == [{"type": "text", "text": TASK}]


def test_same_inputs_use_cache_without_a_call(cache):
    fake = FakeTransport()
    first, _ = w.write(client_with(fake), PRICEY, TASK, 1, [IMG], cache)
    again, info = w.write(client_with(fake), PRICEY, TASK, 1, [IMG], cache)
    assert again == first and info["cached"] is True and info["cost_usd"] == 0.0
    assert len(chat_posts(fake)) == 1
    # another seed, image or task -> a new call
    w.write(client_with(fake), PRICEY, TASK, 2, [IMG], cache)
    w.write(client_with(fake), PRICEY, TASK, 1, [], cache)
    w.write(client_with(fake), PRICEY, TASK + "!", 1, [IMG], cache)
    assert len(chat_posts(fake)) == 4


def test_cache_keeps_newest_entries(cache, monkeypatch):
    monkeypatch.setattr(w, "CACHE_MAX", 2)
    fake = FakeTransport()
    for seed in range(3):
        w.write(client_with(fake), PRICEY, TASK, seed, [], cache)
    assert len(w.load_cache(cache)) == 2


def test_empty_task_and_empty_answer_are_errors(cache):
    fake = FakeTransport()
    with pytest.raises(ValueError):
        w.write(client_with(fake), PRICEY, "  ", 1, [IMG], cache)
    fake.chat_answer = "   "
    with pytest.raises(RuntimeError, match="no text"):
        w.write(client_with(fake), PRICEY, TASK, 1, [IMG], cache)
    fake.chat_finish = "length"  # a thinking model used up max_tokens
    with pytest.raises(RuntimeError, match="thinking"):
        w.write(client_with(fake), PRICEY, TASK, 1, [IMG], cache)
    assert w.load_cache(cache) == {}  # nothing cached for a failed run


def test_clean_strips_wrapping_quotes():
    assert w.clean(' "a cat" ') == "a cat"
    assert w.clean("“a cat”") == "a cat"
    assert w.clean("```\na cat\n```") == "a cat"
    assert w.clean('a "quoted" word') == 'a "quoted" word'


def test_cache_key_uses_pixel_hashes():
    k1 = w.cache_key("m", "i", "t", 1, [pixel_hash(IMG)])
    assert k1 == w.cache_key("m", "i", "t", 1, [pixel_hash(IMG)])
    assert k1 != w.cache_key("m", "i", "t", 1, [])


def test_node_definition_and_info_text():
    inputs = w.OpenRouterPromptWriter.INPUT_TYPES()
    assert list(inputs["required"]) == ["task", "model", "seed"]
    assert list(inputs["optional"]) == ["ref_1", "ref_2", "ref_3", "ref_4"]
    assert w.OpenRouterPromptWriter.RETURN_NAMES == ("prompt", "info")
    text = w.info_text({"model": "fake/x", "cost_usd": 0.0, "cached": True, "seed": 1,
                        "images": 2})
    assert "cached, no call" in text and "images: 2" in text
