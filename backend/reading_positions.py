"""Compare exported source labels and their owners with the saved reading order."""

ROLE = "{http://www.idpf.org/2007/ops}type"
OWNERS = {"p", "li", "figure", "h1", "h2", "h3", "h4", "h5", "h6"}


def page_list_matches(nav, targets):
    lists = [node for node in nav.findall(".//{*}nav") if node.get(ROLE) == "page-list"]
    if len(lists) != 1:
        return False
    # KEPUB wraps numeric labels in position spans. Several labels can
    # legitimately share a single paragraph, so compare ordered pairs.
    printed = [("".join(link.itertext()).strip(), link.get("href"))
               for link in lists[0].findall(".//{*}a")]
    return printed == [(str(page), targets[page]) for page in sorted(targets)]


def markers_match(root, blocks, heading, fixed, seen):
    """A resolvable ID on the wrong paragraph silently opens another screen."""
    body = root.find("{*}body")
    markers = {node for node in body.iter() if node.get("id", "").startswith("page-")
               or node.get(ROLE) == "pagebreak" or node.get("role") == "doc-pagebreak"}
    # A separate cover has no assigned source block in the reading spine.
    if not blocks or not blocks[0].get("source_page"):
        return not markers

    if fixed:
        # A split spread has two files with the same page ID. The page list
        # visits the first half in reading order, while both keep their ID.
        if len(markers) != 1:
            return False
        section = markers.pop()
        return (section.tag.endswith("}section") and section.get(ROLE) == "chapter"
                and section.get("id") == f'page-{blocks[0]["source_page"]}'
                and section.find(".//{*}img") is not None)

    owners = [node for node in body.iter() if node.tag.rsplit("}", 1)[-1] in OWNERS]
    # The exporter can add a chapter heading above the first saved block.
    offset = int(heading is not None)
    if len(owners) != len(blocks) + offset:
        return False
    for index, block in enumerate(blocks, offset):
        page = block["source_page"]
        if page in seen:
            continue
        seen.add(page)
        owner = owners[index]
        if not len(owner) or (owner.text or "").strip():
            return False
        marker = owner[0]
        if (marker not in markers or not marker.tag.endswith("}span")
                or marker.get("id") != f"page-{page}" or marker.get("aria-label") != str(page)
                or marker.get(ROLE) != "pagebreak" or marker.get("role") != "doc-pagebreak"
                or "hidden" in marker.attrib or marker.get("aria-hidden") == "true"):
            return False
        markers.remove(marker)
    return not markers
