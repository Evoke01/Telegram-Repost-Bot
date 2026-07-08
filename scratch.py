import re
def _limit(text: str, limit: int) -> str:
    body = text or ""
    if len(body) <= limit: return body
    suffix = "\n..."
    max_body = limit - len(suffix)
    truncated = body[:max_body]
    for cut in range(len(truncated), 0, -1):
        candidate = truncated[:cut]
        open_count = candidate.count("<") - candidate.count(">")
        if open_count <= 0:
            tags = re.findall(r"<(/?[a-zA-Z0-9-]+)[^>]*>", candidate)
            open_tags = []
            for tag in tags:
                if tag.startswith("/"):
                    if open_tags and open_tags[-1] == tag[1:]:
                        open_tags.pop()
                else:
                    open_tags.append(tag)
            closing_tags = "".join(f"</{tag}>" for tag in reversed(open_tags))
            return candidate.rstrip() + suffix + closing_tags
    return suffix.lstrip()

print(repr(_limit("<b>hello world</b>, this is a test", 15)))
print(repr(_limit("<i><b>hello</b> world</i>, this is a test", 20)))
print(repr(_limit("<tg-emoji emoji-id=\"123\">hello</tg-emoji>", 30)))
