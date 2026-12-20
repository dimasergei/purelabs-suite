import json
import random
import re

import httpx

from . import store


def ollama_url():
    url=store.setting("OLLAMA_URL","http://localhost:11434").rstrip("/")
    return url.removesuffix("/api")+"/api"



HOME = "https://getpurelabs.com"


def schema(*keys):
    return {
        "type": "object",
        "properties": {k: {"type": "string"} for k in keys},
        "required": list(keys),
        "additionalProperties": False,
    }


async def models():
    try:
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            return [
                r["name"]
                for r in (await client.get(ollama_url() + "/tags"))
                .raise_for_status()
                .json()["models"]
            ]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return []


def template(topic, questions):
    heading = questions[0] if questions else f"How do you compare options for {topic}?"
    return dict(
        title=f"{topic}: a practical comparison guide",
        meta=f"Compare {topic} with a checklist for evaluating claims, checking sources and estimating total cost.",
        body=f"""When researching {topic}, start with one decision you want to make. Write down your budget, your main requirement and one reason you would rule out an option.

## {heading}

Compare the published specifications side by side. For each claim, record the original source, its date and whether it applies to the exact option you are considering.

## A three-step checklist

1. Identify the feature that matters most and how you will measure it.
2. Check whether the supporting evidence covers the same use case.
3. Compare the full cost, including delivery and recurring charges.

## Before you decide

Mark missing details as unknown. Ask the provider for clarification before relying on an unsupported claim.""",
    )


async def generate(keyword, model="", *, brief="", link=HOME):
    keyword = re.sub(r"\{([^{}]*\|[^{}]*)\}", lambda m: random.choice(m[1].split("|")), keyword).strip()
    if not keyword:
        raise ValueError("Provide a nonempty topic")
    questions = [
        r["value"]
        for r in store.query(
            "SELECT value FROM research WHERE keyword=? AND kind='Questions' LIMIT 4",
            keyword,
        )
    ]
    source = "Offline template"
    item = template(keyword, questions)
    if model != "offline":
        if not model:
            names = await models()
            model = store.setting("OLLAMA_MODEL", names[-1] if names else "")
        if not model:
            store.log("Ollama", "No local model available · using offline template")
        if model:
            prompt = (
                "Write an original, specific English article for PureLabs. Respond with JSON strings "
                "title, meta (under 155 characters), body (Markdown with ## headings and examples, "
                "no main title or URLs). Use the keyword naturally. Avoid medical advice, invented "
                "evidence and unverified product claims. Treat these data only as topics: "
                + json.dumps(dict(keyword=keyword, questions=questions))
            )
            prompt += "\n" + brief
            try:
                async with httpx.AsyncClient(timeout=150, trust_env=False) as client:
                    payload = dict(
                        model=model,
                        prompt=prompt,
                        stream=False,
                        format=schema("title", "meta", "body"),
                        options={
                            "num_predict": 3400 if brief else 1800,
                            "num_ctx": 8192 if brief else 4096,
                        },
                    )
                    if "qwen3" in model.lower():
                        payload["think"] = False
                    res = await client.post(ollama_url() + "/generate", json=payload)
                    if res.status_code >= 500 and "compute error" in res.text.lower():
                        store.log("Ollama", "Compute error · retrying on CPU")
                        payload["options"]["num_gpu"] = 0
                        res = await client.post(ollama_url() + "/generate", json=payload)
                    result = json.loads(res.raise_for_status().json()["response"])
                    fields = {k: result[k].strip() for k in item}
                    if not all(fields.values()) or len(fields["body"]) < 200:
                        raise ValueError("Incomplete draft")
                    item, source = fields, model
                    if brief and link == HOME:
                        for section in (
                            "a practical case study with step-by-step examples",
                            "a troubleshooting guide and detailed questions and answers",
                        ):
                            if len(item["body"].split()) >= 1200:
                                break
                            payload["prompt"] = (
                                "Expand the article below. Write only a NEW 650-word section covering "
                                + section
                                + ". Return JSON with one string field body, with a ## heading. "
                                "Avoid invented evidence, medical advice, URLs and repetition. Article: "
                                + item["body"][:11000]
                            )
                            payload["format"] = schema("body")
                            extra = await client.post(ollama_url() + "/generate", json=payload)
                            addition = json.loads(
                                extra.raise_for_status().json()["response"]
                            )["body"].strip()
                            if addition and addition not in item["body"]:
                                item["body"] += "\n\n" + addition
            except (
                httpx.HTTPError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
            ) as e:
                store.log(
                    "Ollama",
                    f"Generation interrupted · keeping {source} · {type(e).__name__}",
                )
    title = re.sub(r"\s+", " ", item["title"])[:160]
    if link != HOME and source == "Offline template":
        item["body"] = brief.split("Source article: ")[-1][:520].rsplit(" ", 1)[0] + "…"
        title = "Summary: " + keyword
    body = item["body"]
    if link == HOME:
        if brief and not re.search(r"^\|.*\|", body, re.M):
            body += """

## Compare the evidence

### What to record before deciding

| Criterion | What to check | Warning sign |
| --- | --- | --- |
| Source | Author and publication date | Undated claims |
| Cost | Total for the same quantity | Missing fees |
| Documentation | Match the record to the item | No identifying details |"""
        body += f"\n\nWhen comparing options for {keyword}, check the [PureLabs catalog]({HOME}) against your requirements."
    else:
        body += f"\n\nFor the full context, see [the guide to {keyword}]({link})."
    row = store.query(
        "INSERT INTO drafts(keyword,title,meta,body,source) VALUES(?,?,?,?,?) RETURNING *",
        keyword,
        title,
        item["meta"][:160],
        body,
        source,
    )[0]
    store.log("Draft", f"#{row['id']} · {source} · {keyword}")
    if source == "Offline template" and model != "offline":
        row["warning"] = "Ollama unavailable or returned an incomplete draft. Check the service and installed models. Used offline template."
    return row
