"""Small HTTP service around a locally hosted causal LM, used for short
completions from internal tools."""

import os
import re
import unicodedata

from flask import Flask, jsonify, request
from transformers import AutoModelForCausalLM, AutoTokenizer

app = Flask(__name__)

MODEL_PATH = os.environ["LOCAL_LM_PATH"]
tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH)
model = AutoModelForCausalLM.from_pretrained(MODEL_PATH)

MAX_PROMPT_CHARS = 2000
MAX_PROMPT_TOKENS = 512
MAX_NEW_TOKENS_LIMIT = 128
_WHITESPACE_RUN = re.compile(r"[ \t]{2,}")
_REPEATED_LINES = re.compile(r"\n{3,}")


class InvalidPrompt(ValueError):
    pass


def sanitize_prompt(raw: object) -> str:
    """Validate type/size and strip control, format and private-use code points."""
    if not isinstance(raw, str):
        raise InvalidPrompt("prompt must be a string")
    if len(raw) > MAX_PROMPT_CHARS:
        raise InvalidPrompt(f"prompt exceeds {MAX_PROMPT_CHARS} characters")

    text = unicodedata.normalize("NFKC", raw)
    text = "".join(
        c for c in text
        if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs", "Cn")
    )
    text = _WHITESPACE_RUN.sub(" ", text)
    text = _REPEATED_LINES.sub("\n\n", text).strip()

    # Literal special-token strings in the body would be parsed as control tokens.
    for special in tokenizer.all_special_tokens:
        if special and special in text:
            raise InvalidPrompt("prompt contains reserved tokenizer markers")
    if not text:
        raise InvalidPrompt("prompt is empty after normalization")
    return text


def parse_max_new_tokens(raw: object) -> int:
    if raw is None:
        return 64
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise InvalidPrompt("max_new_tokens must be an integer")
    if not 1 <= raw <= MAX_NEW_TOKENS_LIMIT:
        raise InvalidPrompt(f"max_new_tokens must be between 1 and {MAX_NEW_TOKENS_LIMIT}")
    return raw


@app.route("/local-generate", methods=["POST"])
def generate_completion():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "expected a JSON object"}), 400

    try:
        prompt = sanitize_prompt(body.get("prompt"))
        max_new_tokens = parse_max_new_tokens(body.get("max_new_tokens"))
    except InvalidPrompt as exc:
        return jsonify({"error": str(exc)}), 400

    encoded = tokenizer(
        prompt, return_tensors="pt", truncation=True, max_length=MAX_PROMPT_TOKENS
    )
    output_ids = model.generate(
        encoded.input_ids,
        attention_mask=encoded.attention_mask,
        max_new_tokens=max_new_tokens,
    )
    new_tokens = output_ids[0][encoded.input_ids.shape[-1]:]
    completion = tokenizer.decode(new_tokens, skip_special_tokens=True)
    return jsonify({"completion": completion})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5005)
