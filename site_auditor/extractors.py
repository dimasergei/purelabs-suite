"""Named per-audit HTML extraction rules, evaluated on the same DOM as SEO checks."""

from itertools import islice
from typing import Literal

import regex
import soupsieve
from lxml import etree
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Extractor(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=50, pattern=r"^[\w][\w .-]*$")
    kind: Literal["css", "xpath", "regex"]
    expression: str = Field(min_length=1, max_length=300)
    attribute: str = Field("", max_length=80)

    @model_validator(mode="after")
    def validate_rule(self):
        try:
            if self.kind == "css":
                soupsieve.compile(self.expression)
            elif self.kind == "xpath":
                etree.XPath(self.expression, regexp=False)(etree.Element("html"))
            else:
                regex.compile(self.expression)
        except (
            ValueError,
            soupsieve.SelectorSyntaxError,
            NotImplementedError,
            etree.XPathError,
            regex.error,
            RecursionError,
            OverflowError,
        ) as exc:
            raise ValueError(
                f"{self.name} has an invalid {self.kind} expression"
            ) from exc
        return self


def value(item):
    if isinstance(item, etree._Element):
        item = " ".join(item.itertext())
    elif isinstance(item, list):
        item = " ".join(item)
    return str(item).strip()[:1000]


def extract(rules, page, doc, source):
    if not rules:
        return
    if isinstance(source, bytes):
        source = source.decode(doc.original_encoding or "utf-8", errors="replace")
    tree = None
    for rule in rules:
        page.extracted[rule.name] = []
        try:
            if rule.kind == "css":
                items = (
                    tag.get(rule.attribute, "")
                    if rule.attribute
                    else tag.get_text(" ", strip=True)
                    for tag in doc.select(rule.expression, limit=25)
                )
            elif rule.kind == "xpath":
                if tree is None:
                    tree = etree.HTML(source, parser=etree.HTMLParser(no_network=True))
                if tree is None:
                    continue
                items = etree.XPath(rule.expression, regexp=False)(tree)
                if not isinstance(items, list):
                    items = [items]
            else:
                matches = regex.finditer(rule.expression, source, timeout=0.1)
                items = (match.group(1 if match.re.groups else 0) for match in matches)
            page.extracted[rule.name] = [
                value(item) for item in islice(items, 25) if item is not None
            ]
        except (TimeoutError, etree.LxmlError, ValueError, RecursionError):
            page.issues.append("Extraction failed · " + rule.name)
