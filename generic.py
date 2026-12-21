"""General-purpose deterministic utilities for AI agents (batch 2).

Three paid tools that address universal agent bottlenecks rather than a
single language market:
- html_to_markdown: supplied HTML -> clean Markdown/text/metadata
  (no URL fetching, so no SSRF surface and no scraping-ToS issue)
- json_fix: repair common LLM JSON output failures + optional
  JSON-Schema-subset validation with error paths
- csv_check: CSV/TSV preflight (delimiter, ragged rows, duplicates,
  column types/null rates) + typed JSON records

Stdlib only, no network, no storage, bounded inputs and outputs.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

MAX_HTML_CHARS = 50_000
MAX_JSON_CHARS = 50_000
MAX_CSV_CHARS = 50_000

# ------------------------------------------------------------ html -> md

_SKIP_TAGS = {"script", "style", "noscript", "svg", "iframe", "form",
              "nav", "footer", "header", "aside", "button", "select",
              "textarea", "input", "canvas", "video", "audio", "map"}
_BLOCK_TAGS = {"p", "div", "section", "article", "main", "figure",
               "figcaption", "address", "details", "summary"}
_HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_VOID_TAGS = {"br", "hr", "img", "meta", "link", "input", "col", "wbr"}


def _is_hidden(attrs: dict) -> bool:
    if "hidden" in attrs or attrs.get("aria-hidden") == "true":
        return True
    style = re.sub(r"\s+", "", (attrs.get("style") or "").lower())
    return "display:none" in style or "visibility:hidden" in style


class _MarkdownParser(HTMLParser):
    def __init__(self, base_url: str = ""):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title = ""
        self.meta: dict[str, str] = {}
        self.lang = None
        self.canonical = None
        self.links: list[dict] = []
        self.images: list[dict] = []
        self.headings: list[dict] = []
        self._skip_depth = 0
        self._in_title = False
        self._title_parts: list[str] = []
        self._out: list[str] = []
        self._list_stack: list[list] = []  # [kind, counter]
        self._link_stack: list[str | None] = []
        self._pre_depth = 0
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._heading: int | None = None
        self._heading_parts: list[str] = []
        self.hidden_element_count = 0

    # -- helpers
    def _emit(self, text: str) -> None:
        if self._cell is not None:
            self._cell.append(text)
        else:
            self._out.append(text)

    def _tail(self, n: int = 2) -> str:
        # Last n chars of _out without joining the whole buffer (joining on
        # every tag made conversion quadratic in the number of elements).
        tail = ""
        for chunk in reversed(self._out):
            tail = chunk + tail
            if len(tail) >= n:
                break
        return tail[-n:]

    def _blank_line(self) -> None:
        if self._cell is not None:
            return
        tail = self._tail()
        if tail and not tail.endswith("\n\n"):
            self._out.append("\n" if tail.endswith("\n") else "\n\n")

    def _abs(self, url: str) -> str:
        url = (url or "").strip()
        if not url or url.startswith(("data:", "javascript:", "mailto:", "tel:")):
            return url
        return urljoin(self.base_url, url) if self.base_url else url

    # -- parser events
    def handle_starttag(self, tag, attrs_list):
        attrs = dict(attrs_list)
        if tag == "html":
            self.lang = attrs.get("lang")
            return
        if tag == "title":
            self._in_title = True
            return
        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or "").lower()
            if key and attrs.get("content"):
                self.meta[key] = attrs["content"].strip()
            return
        if tag == "link" and (attrs.get("rel") or "").lower() == "canonical":
            self.canonical = self._abs(attrs.get("href") or "")
            return
        if self._skip_depth:
            if tag not in _VOID_TAGS:
                self._skip_depth += 1
            return
        if _is_hidden(attrs):
            self.hidden_element_count += 1
        if tag in _SKIP_TAGS or _is_hidden(attrs):
            if tag not in _VOID_TAGS:
                self._skip_depth = 1
            return
        if tag in _HEADINGS:
            self._blank_line()
            self._heading = _HEADINGS[tag]
            self._heading_parts = []
            self._emit("#" * self._heading + " ")
        elif tag in _BLOCK_TAGS or tag == "blockquote":
            self._blank_line()
            if tag == "blockquote":
                self._emit("> ")
        elif tag == "br":
            self._emit("\n")
        elif tag == "hr":
            self._blank_line()
            self._emit("---")
            self._blank_line()
        elif tag in ("ul", "ol"):
            self._blank_line()
            self._list_stack.append([tag, 0])
        elif tag == "li":
            indent = "  " * max(0, len(self._list_stack) - 1)
            if self._list_stack and self._list_stack[-1][0] == "ol":
                self._list_stack[-1][1] += 1
                marker = f"{self._list_stack[-1][1]}. "
            else:
                marker = "- "
            tail = self._tail(1)
            if tail and tail != "\n":
                self._out.append("\n")
            self._emit(indent + marker)
        elif tag == "a":
            href = self._abs(attrs.get("href") or "")
            self._link_stack.append(href or None)
            if href:
                self._emit("[")
        elif tag == "img":
            src = self._abs(attrs.get("src") or "")
            alt = (attrs.get("alt") or "").strip()
            if src and not src.startswith("data:"):
                if len(self.images) < 500:
                    self.images.append({"src": src, "alt": alt})
                self._emit(f"![{alt}]({src})")
            elif alt:
                self._emit(alt)
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag == "code" and not self._pre_depth:
            self._emit("`")
        elif tag == "pre":
            self._blank_line()
            self._pre_depth += 1
            self._emit("```\n")
        elif tag == "table":
            self._blank_line()
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
            self.title = " ".join("".join(self._title_parts).split())
            return
        if self._skip_depth:
            if tag not in _VOID_TAGS:
                self._skip_depth -= 1
            return
        if tag in _HEADINGS:
            text = " ".join("".join(self._heading_parts).split())
            if text and len(self.headings) < 500:
                self.headings.append({"level": _HEADINGS[tag], "text": text})
            self._heading = None
            self._blank_line()
        elif tag in _BLOCK_TAGS or tag == "blockquote":
            self._blank_line()
        elif tag in ("ul", "ol"):
            if self._list_stack:
                self._list_stack.pop()
            self._blank_line()
        elif tag == "li":
            self._emit("\n")
        elif tag == "a":
            href = self._link_stack.pop() if self._link_stack else None
            if href:
                self._emit(f"]({href})")
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag == "code" and not self._pre_depth:
            self._emit("`")
        elif tag == "pre":
            self._pre_depth = max(0, self._pre_depth - 1)
            self._emit("\n```")
            self._blank_line()
        elif tag in ("td", "th") and self._cell is not None:
            cell = " ".join("".join(self._cell).split()).replace("|", "\\|")
            if self._row is not None:
                self._row.append(cell)
            self._cell = None
        elif tag == "tr" and self._table is not None and self._row is not None:
            if any(self._row):
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            rows, self._table = self._table, None
            if rows:
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                self._emit("| " + " | ".join(rows[0]) + " |\n")
                self._emit("| " + " | ".join(["---"] * width) + " |\n")
                for row in rows[1:]:
                    self._emit("| " + " | ".join(row) + " |\n")
                self._blank_line()

    def handle_data(self, data):
        if self._in_title:
            self._title_parts.append(data)
            return
        if self._skip_depth:
            return
        if self._heading is not None:
            self._heading_parts.append(data)
        if self._pre_depth:
            self._emit(data)
            return
        text = re.sub(r"\s+", " ", data)
        if text.strip():
            self._emit(text)
        elif text and self._out and self._tail(1) not in (" ", "\n"):
            self._emit(" ")

    def markdown(self) -> str:
        text = "".join(self._out)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        # Drop empty emphasis/link artifacts left by skipped content.
        text = text.replace("****", "").replace("** **", " ")
        text = re.sub(r"\[\s*\]\([^)]*\)", "", text)
        return text.strip()


def html_to_markdown(data: dict) -> dict:
    """Convert supplied HTML to clean Markdown + metadata. No fetching."""
    if not isinstance(data, dict):
        raise ValueError("JSON object required")
    html = data.get("html")
    if not isinstance(html, str) or not html.strip():
        raise ValueError("html is required")
    if len(html) > MAX_HTML_CHARS:
        raise ValueError(f"html exceeds {MAX_HTML_CHARS} characters")
    base_url = data.get("base_url") or ""
    if base_url:
        if not isinstance(base_url, str) or len(base_url) > 2048 or \
                urlparse(base_url).scheme not in ("http", "https"):
            raise ValueError("base_url must be an http(s) URL")
    max_chars = data.get("max_chars", 20_000)
    if not isinstance(max_chars, int) or isinstance(max_chars, bool) \
            or not 100 <= max_chars <= 50_000:
        raise ValueError("max_chars must be an integer 100-50000")

    parser = _MarkdownParser(base_url)
    try:
        parser.feed(html)
        parser.close()
    except Exception as exc:  # HTMLParser is forgiving; belt and braces
        raise ValueError(f"could not parse HTML: {exc}") from None
    markdown = parser.markdown()
    truncated = len(markdown) > max_chars
    if truncated:
        markdown = markdown[:max_chars].rstrip()
    plain = re.sub(r"[#>*`\-]+", " ", markdown)
    plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", plain)
    plain = " ".join(plain.split())
    # Links actually present in the Markdown, de-duplicated, capped.
    seen, links = set(), []
    for text, href in re.findall(r"\[([^\]]*)\]\(([^)]+)\)", markdown):
        if href not in seen:
            seen.add(href)
            links.append({"text": text.strip(), "href": href})
        if len(links) >= 200:
            break
    zero_width = len(re.findall(r"[\u200b-\u200f\u202a-\u202e\ufeff]", html))
    instruction_hits = []
    for pattern in (r"ignore (all )?(previous|prior|above) instructions",
                    r"disregard (all )?(previous|prior|above)",
                    r"you are now\b", r"system prompt",
                    r"send (the )?(api[_ ]?key|password|secret)",
                    r"이전 지시를 무시", r"시스템 프롬프트"):
        if re.search(pattern, markdown, re.IGNORECASE):
            instruction_hits.append(pattern)
    description = (parser.meta.get("description")
                   or parser.meta.get("og:description") or "")
    title = parser.title or parser.meta.get("og:title", "")
    est_html_tokens = max(1, len(html) // 4)
    est_md_tokens = max(1, len(markdown) // 4)
    return {
        "title": title,
        "description": description,
        "lang": parser.lang,
        "canonical": parser.canonical,
        "markdown": markdown,
        "text": plain[:max_chars],
        "headings": parser.headings[:100],
        "links": links,
        "images": parser.images[:100],
        "safety_signals": {
            "hidden_element_count": parser.hidden_element_count,
            "zero_width_char_count": zero_width,
            "instruction_phrase_patterns": instruction_hits,
            "note": "Screening signals only, not a safety guarantee.",
        },
        "stats": {
            "html_chars": len(html),
            "markdown_chars": len(markdown),
            "word_count": len(plain.split()) if plain else 0,
            "estimated_html_tokens": est_html_tokens,
            "estimated_markdown_tokens": est_md_tokens,
            "estimated_token_reduction_pct": round(
                100 * (1 - est_md_tokens / est_html_tokens), 1)
            if est_html_tokens else 0,
            "truncated": truncated,
        },
        "disclaimer": ("Conversion of supplied HTML only; no URL was "
                       "fetched. Token counts are character-based estimates."),
    }


# ------------------------------------------------------------ json repair

def _extract_json_candidate(text: str) -> tuple[str, list[str]]:
    repairs = []
    stripped = text.strip()
    fence = re.search(r"```(?:json)?\s*\n?(.*?)(?:```|$)", stripped,
                      re.DOTALL | re.IGNORECASE)
    if fence and ("{" in fence.group(1) or "[" in fence.group(1)):
        repairs.append("removed_markdown_fence")
        stripped = fence.group(1).strip()
    starts = [i for i in (stripped.find("{"), stripped.find("[")) if i >= 0]
    if not starts:
        return stripped, repairs
    start = min(starts)
    if start > 0:
        repairs.append("stripped_leading_prose")
    # Scan for the balanced end, respecting strings (both quote kinds).
    depth, in_str, esc, quote = 0, False, False, ""
    for i in range(start, len(stripped)):
        ch = stripped[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                in_str = False
            continue
        if ch in "\"'":
            in_str, quote = True, ch
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                if stripped[i + 1:].strip():
                    repairs.append("stripped_trailing_prose")
                return stripped[start:i + 1], repairs
    return stripped[start:], repairs  # truncated; closed later


def _transform_outside_strings(text: str, fn) -> str:
    """Apply fn to segments outside double-quoted strings."""
    parts, buf, in_str, esc = [], [], False, False
    for ch in text:
        if in_str:
            buf.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
                parts.append("".join(buf))
                buf = []
        elif ch == '"':
            if buf:
                parts.append(fn("".join(buf)))
                buf = []
            buf.append(ch)
            in_str = True
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf) if in_str else fn("".join(buf)))
    return "".join(parts)


def _repair_json_text(text: str) -> tuple[str, list[str]]:
    repairs: list[str] = []
    candidate, found = _extract_json_candidate(text)
    repairs.extend(found)

    def note(name, before, after):
        if before != after and name not in repairs:
            repairs.append(name)
        return after

    # Single-quoted strings -> double-quoted (only when it looks like JSON
    # structure, i.e. a quote right after { [ , or :).
    def single_to_double(s: str) -> str:
        return re.sub(r"(?<=[{\[,:])\s*'([^'\\]*(?:\\.[^'\\]*)*)'",
                      lambda m: ' "' + m.group(1).replace('"', '\\"') + '"',
                      s)
    candidate = note("single_quotes_to_double", candidate,
                     single_to_double(candidate))

    def strip_comments(s: str) -> str:
        s = re.sub(r"/\*.*?\*/", " ", s, flags=re.DOTALL)
        return re.sub(r"//[^\n]*", "", s)
    candidate = note("removed_comments", candidate,
                     _transform_outside_strings(candidate, strip_comments))

    def python_literals(s: str) -> str:
        s = re.sub(r"\bTrue\b", "true", s)
        s = re.sub(r"\bFalse\b", "false", s)
        s = re.sub(r"\bNone\b", "null", s)
        s = re.sub(r"\bNaN\b", "null", s)
        s = re.sub(r"-?\bInfinity\b", "null", s)
        return s
    candidate = note("python_or_nan_literals", candidate,
                     _transform_outside_strings(candidate, python_literals))

    def unquoted_keys(s: str) -> str:
        return re.sub(r"([{,]\s*)([A-Za-z_$][A-Za-z0-9_$]*)\s*:",
                      r'\1"\2":', s)
    candidate = note("quoted_unquoted_keys", candidate,
                     _transform_outside_strings(candidate, unquoted_keys))

    def trailing_commas(s: str) -> str:
        return re.sub(r",\s*([}\]])", r"\1", s)
    candidate = note("removed_trailing_commas", candidate,
                     _transform_outside_strings(candidate, trailing_commas))

    # Escape raw control characters inside strings.
    def escape_controls(s: str) -> str:
        out, in_str, esc = [], False, False
        for ch in s:
            if in_str and not esc and ord(ch) < 0x20:
                out.append({"\n": "\\n", "\r": "\\r", "\t": "\\t"}.get(
                    ch, f"\\u{ord(ch):04x}"))
                continue
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\" and in_str:
                esc = True
            elif ch == '"':
                in_str = not in_str
        return "".join(out)
    candidate = note("escaped_control_characters", candidate,
                     escape_controls(candidate))

    # Close truncated strings/containers.
    stack, in_str, esc = [], False, False
    for ch in candidate:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]" and stack:
            stack.pop()
    if in_str or stack:
        if esc:
            candidate += "\\"
        if in_str:
            candidate += '"'
        candidate += "".join("}" if c == "{" else "]"
                              for c in reversed(stack))
        repairs.append("closed_truncated_json")
    return candidate, repairs


def _pattern_is_risky(pattern: str) -> bool:
    """Heuristic ReDoS guard for caller-supplied schema patterns.

    Python re has no timeout, so patterns with nested quantifiers
    ((a+)+, (a*)*, (a|aa)+) or backreferences are refused instead of
    evaluated; ordinary anchored patterns still work.
    """
    if len(pattern) > 200 or "\\1" in pattern or "(?P=" in pattern:
        return True
    # A quantified group whose body itself contains a quantifier or an
    # alternation is the classic catastrophic-backtracking shape.
    return bool(re.search(r"\([^()]*[+*][^()]*\)\s*[+*{]", pattern)
                or re.search(r"\([^()]*\|[^()]*\)\s*[+*]", pattern))


def _schema_errors(value, schema, path="$", errors=None, depth=0):
    """Validate against a bounded JSON-Schema subset; return error list.

    The schema itself is caller-supplied, so every schema field is
    type-checked before use: a malformed schema yields schema errors,
    never an exception (which would surface as a paid 500).
    """
    if errors is None:
        errors = []
    if depth > 20 or len(errors) >= 50 or not isinstance(schema, dict):
        return errors

    def bad(field):
        errors.append({"path": path,
                       "error": f"invalid schema: {field} has wrong type"})

    expected = schema.get("type")
    type_ok = {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "number": isinstance(value, (int, float))
        and not isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
        "null": value is None,
    }
    if expected is not None and expected not in type_ok:
        bad("type")
        return errors
    if expected in type_ok and not type_ok[expected]:
        errors.append({"path": path, "error": f"expected {expected}",
                       "actual": type(value).__name__})
        return errors
    if "enum" in schema:
        if not isinstance(schema["enum"], list):
            bad("enum")
        elif value not in schema["enum"]:
            errors.append({"path": path, "error": "not in enum",
                           "allowed": schema["enum"][:20]})
    if isinstance(value, dict):
        required = schema.get("required", [])
        if not isinstance(required, list) or not all(
                isinstance(k, str) for k in required):
            bad("required")
            required = []
        for key in required[:100]:
            if key not in value:
                errors.append({"path": f"{path}.{key}",
                               "error": "required property missing"})
        props = schema.get("properties", {})
        if not isinstance(props, dict):
            bad("properties")
            props = {}
        for key, subschema in list(props.items())[:100]:
            if key in value:
                _schema_errors(value[key], subschema,
                               f"{path}.{key}", errors, depth + 1)
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append({"path": f"{path}.{key}",
                                   "error": "additional property"})
    if isinstance(value, list):
        for field, cmp_msg in (("minItems", "too few items"),
                               ("maxItems", "too many items")):
            bound = schema.get(field)
            if bound is None:
                continue
            if not isinstance(bound, int) or isinstance(bound, bool):
                bad(field)
            elif (field == "minItems" and len(value) < bound) or \
                    (field == "maxItems" and len(value) > bound):
                errors.append({"path": path, "error": cmp_msg})
        if isinstance(schema.get("items"), dict):
            for i, item in enumerate(value[:200]):
                _schema_errors(item, schema["items"],
                               f"{path}[{i}]", errors, depth + 1)
    if isinstance(value, str):
        for field, cmp_msg in (("minLength", "string too short"),
                               ("maxLength", "string too long")):
            bound = schema.get(field)
            if bound is None:
                continue
            if not isinstance(bound, int) or isinstance(bound, bool):
                bad(field)
            elif (field == "minLength" and len(value) < bound) or \
                    (field == "maxLength" and len(value) > bound):
                errors.append({"path": path, "error": cmp_msg})
        pattern = schema.get("pattern")
        if pattern is not None:
            if not isinstance(pattern, str):
                bad("pattern")
            elif _pattern_is_risky(pattern):
                errors.append({"path": path,
                               "error": "pattern too complex to evaluate "
                                        "safely (nested quantifier or "
                                        "backreference)"})
            else:
                try:
                    if not re.search(pattern, value[:10000]):
                        errors.append({"path": path,
                                       "error": "pattern mismatch"})
                except re.error:
                    errors.append({"path": path, "error": "invalid pattern"})
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        for field, cmp_msg in (("minimum", "below minimum"),
                               ("maximum", "above maximum")):
            bound = schema.get(field)
            if bound is None:
                continue
            if not isinstance(bound, (int, float)) \
                    or isinstance(bound, bool) or not math.isfinite(bound):
                bad(field)
            elif (field == "minimum" and value < bound) or \
                    (field == "maximum" and value > bound):
                errors.append({"path": path, "error": cmp_msg})
    return errors


def _max_depth(text: str) -> int:
    depth = peak = 0
    in_str = esc = False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
            peak = max(peak, depth)
        elif ch in "}]":
            depth = max(0, depth - 1)
    return peak


def _all_finite(value, depth=0) -> bool:
    if depth > 120:
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(_all_finite(v, depth + 1) for v in value.values())
    if isinstance(value, list):
        return all(_all_finite(v, depth + 1) for v in value)
    return True


def json_fix(data: dict) -> dict:
    """Repair common LLM JSON failures; optionally validate a schema."""
    if not isinstance(data, dict):
        raise ValueError("JSON object required")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text is required")
    if len(text) > MAX_JSON_CHARS:
        raise ValueError(f"text exceeds {MAX_JSON_CHARS} characters")
    schema = data.get("schema")
    if schema is not None and not isinstance(schema, dict):
        raise ValueError("schema must be an object")

    repaired_text, repairs = _repair_json_text(text)
    # Bound nesting before the recursive parser sees it: 50k of "[[[[..."
    # would otherwise raise RecursionError (a paid 500, not a verdict).
    if _max_depth(repaired_text) > 100:
        return {"ok": False, "repairs_applied": repairs,
                "error": {"message": "JSON nesting exceeds 100 levels",
                          "position": None, "line": None, "column": None},
                "disclaimer": "Repair is conservative and deterministic; "
                              "unrecoverable input is reported, not invented."}
    try:
        value = json.loads(repaired_text)
    except (json.JSONDecodeError, RecursionError) as exc:
        msg = getattr(exc, "msg", "JSON nesting too deep")
        return {"ok": False, "repairs_applied": repairs,
                "error": {"message": msg,
                          "position": getattr(exc, "pos", None),
                          "line": getattr(exc, "lineno", None),
                          "column": getattr(exc, "colno", None)},
                "disclaimer": "Repair is conservative and deterministic; "
                              "unrecoverable input is reported, not invented."}
    if not _all_finite(value):
        return {"ok": False, "repairs_applied": repairs,
                "error": {"message": "non-finite number (Infinity/NaN) is "
                                     "not valid JSON",
                          "position": None, "line": None, "column": None},
                "disclaimer": "Repair is conservative and deterministic; "
                              "unrecoverable input is reported, not invented."}
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False)
    result = {"ok": True, "repaired": bool(repairs),
              "repairs_applied": repairs, "value": value,
              "canonical_json": canonical,
              "value_type": type(value).__name__}
    if schema is not None:
        errors = _schema_errors(value, schema)
        result["schema_valid"] = not errors
        result["schema_errors"] = errors
    result["disclaimer"] = ("Repair is conservative and deterministic; "
                            "schema validation covers a bounded subset "
                            "(type/required/properties/items/enum/length/"
                            "range/pattern).")
    return result


# ------------------------------------------------------------ csv check

def _infer_cell(raw: str):
    text = raw.strip()
    if text == "":
        return None, "null"
    low = text.lower()
    if low in ("true", "false"):
        return low == "true", "boolean"
    if re.fullmatch(r"[+-]?\d+", text) and len(text.lstrip("+-")) <= 30:
        return int(text), "integer"
    if re.fullmatch(r"[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?", text) \
            and any(c in text for c in ".eE"):
        number = float(text)
        if math.isfinite(number):
            return number, "number"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            date.fromisoformat(text)
            return text, "date"
        except ValueError:
            pass
    return raw, "string"


def csv_check(data: dict) -> dict:
    """CSV/TSV preflight + typed JSON records. Bounded, deterministic."""
    if not isinstance(data, dict):
        raise ValueError("JSON object required")
    text = data.get("csv")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("csv is required")
    if len(text) > MAX_CSV_CHARS:
        raise ValueError(f"csv exceeds {MAX_CSV_CHARS} characters")
    max_rows = data.get("max_rows", 100)
    if not isinstance(max_rows, int) or isinstance(max_rows, bool) \
            or not 0 <= max_rows <= 1000:
        raise ValueError("max_rows must be an integer 0-1000")
    delimiter = data.get("delimiter")
    if delimiter is not None and delimiter not in (",", "\t", ";", "|"):
        raise ValueError("delimiter must be one of , \\t ; |")
    has_header = data.get("has_header", True)
    if not isinstance(has_header, bool):
        raise ValueError("has_header must be a boolean")

    sample = text[:8192]
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(
                sample, delimiters=",\t;|").delimiter
        except csv.Error:
            counts = {d: sample.count(d) for d in ",\t;|"}
            delimiter = max(counts, key=counts.get) if max(counts.values()) \
                else ","
    issues: list[dict] = []
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter,
                               strict=True))
    except csv.Error as exc:
        return {"ok": False, "delimiter": delimiter,
                "issues": [{"type": "parse_error", "detail": str(exc)}],
                "disclaimer": "Strict CSV parsing failed; fix quoting "
                              "before importing."}
    rows = [r for r in rows if r != []]
    if not rows:
        raise ValueError("csv has no rows")
    if len(rows) > 5000:
        raise ValueError("csv exceeds 5000 rows")
    width = max(len(r) for r in rows)
    if width > 50:
        raise ValueError("csv exceeds 50 columns")

    if has_header:
        headers = [h.strip() or f"column_{i + 1}"
                   for i, h in enumerate(rows[0])]
        body = rows[1:]
        seen: dict[str, int] = {}
        for h in headers:
            seen[h] = seen.get(h, 0) + 1
        for h, count in seen.items():
            if count > 1:
                issues.append({"type": "duplicate_header", "header": h,
                               "count": count})
        # De-duplicate header names for record keys, deterministically.
        used: dict[str, int] = {}
        unique_headers = []
        for h in headers:
            used[h] = used.get(h, 0) + 1
            unique_headers.append(h if used[h] == 1 else f"{h}_{used[h]}")
        headers = unique_headers
    else:
        headers = [f"column_{i + 1}" for i in range(width)]
        body = rows

    ragged = []
    normalized = []
    for i, row in enumerate(body):
        line = i + (2 if has_header else 1)
        if len(row) != len(headers):
            ragged.append({"line": line, "expected": len(headers),
                           "actual": len(row)})
        normalized.append((row + [""] * len(headers))[:len(headers)])
    if ragged:
        issues.append({"type": "ragged_rows", "count": len(ragged),
                       "examples": ragged[:10]})
    blank = sum(1 for r in normalized if all(not c.strip() for c in r))
    if blank:
        issues.append({"type": "blank_rows", "count": blank})
    seen_rows, duplicates = set(), 0
    for r in normalized:
        key = tuple(r)
        if key in seen_rows:
            duplicates += 1
        seen_rows.add(key)
    if duplicates:
        issues.append({"type": "duplicate_rows", "count": duplicates})

    columns = []
    typed_rows = []
    for row in normalized:
        typed_rows.append([_infer_cell(c) for c in row])
    for idx, header in enumerate(headers):
        cells = [r[idx] for r in typed_rows]
        types: dict[str, int] = {}
        for _, kind in cells:
            types[kind] = types.get(kind, 0) + 1
        non_null = {k: v for k, v in types.items() if k != "null"}
        dominant = max(non_null, key=non_null.get) if non_null else "null"
        if dominant == "integer" and non_null.get("number"):
            dominant = "number"
        numeric = [v for v, k in cells if k in ("integer", "number")]
        distinct = {str(v) for v, _ in cells if v is not None}
        columns.append({
            "name": header, "inferred_type": dominant,
            "type_counts": types,
            "null_count": types.get("null", 0),
            "null_rate": round(types.get("null", 0) / len(cells), 4)
            if cells else 0,
            "distinct_count": len(distinct),
            "min": min(numeric) if numeric else None,
            "max": max(numeric) if numeric else None,
            "examples": [v for v, _ in cells if v is not None][:3],
        })
    formula = sum(1 for row in normalized for cell in row
                  if cell.lstrip()[:1] in ("=", "+", "-", "@", "\t", "\r")
                  and len(cell.lstrip()) > 1
                  and not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)",
                                       cell.lstrip()))
    if formula:
        issues.append({"type": "formula_like_cells", "count": formula,
                       "note": "Cells starting with = + - @ can execute "
                               "as spreadsheet formulas on import; "
                               "neutralize before opening in a sheet."})
    records = [{headers[i]: typed_rows[r][i][0]
                for i in range(len(headers))}
               for r in range(min(len(normalized), max_rows))]
    return {
        "ok": not any(i["type"] == "parse_error" for i in issues),
        "delimiter": delimiter,
        "has_header": has_header,
        "row_count": len(normalized),
        "column_count": len(headers),
        "headers": headers,
        "issues": issues,
        "columns": columns,
        "records": records,
        "records_truncated": len(normalized) > max_rows,
        "disclaimer": ("Preflight only: types are inferred from values, "
                       "dates stay ISO strings, and ragged rows are "
                       "padded/truncated in records."),
    }
