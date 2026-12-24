"""Pure-Python deterministic static PNG renderer for validated DiagramSpec v1.0.

Uses Pillow (already installed) with zero subprocesses, zero network access,
zero temporary files, and strict dimension limits.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.diagrams.schemas import DiagramNode, DiagramSpec

MAX_IMAGE_WIDTH = 1600
MAX_IMAGE_HEIGHT = 2400


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path(r"C:\Windows\Fonts\arial.ttf"),
    )
    for path in candidates:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _truncate(text: str, max_chars: int = 34) -> str:
    clean = " ".join(text.split())
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 1].rstrip() + "…"


def render_diagram_png(spec: DiagramSpec) -> tuple[bytes, int, int]:
    """Render a validated DiagramSpec v1.0 to a deterministic PNG byte stream.

    Returns ``(png_bytes, width_px, height_px)``.
    """
    if not isinstance(spec, DiagramSpec):
        raise TypeError("render_diagram_png requires a validated DiagramSpec.")

    is_lr = spec.layout == "LR" or spec.diagram_type == "timeline"
    box_w = 240
    box_h = 64
    gap = 64
    pad = 40
    header_h = 56
    n = max(1, len(spec.nodes))

    if is_lr:
        width = min(MAX_IMAGE_WIDTH, max(480, pad * 2 + n * box_w + max(0, n - 1) * gap))
        height = min(MAX_IMAGE_HEIGHT, max(240, header_h + pad * 2 + box_h + 24))
    else:
        width = min(MAX_IMAGE_WIDTH, max(520, pad * 2 + box_w + 180))
        height = min(
            MAX_IMAGE_HEIGHT,
            max(240, header_h + pad * 2 + n * box_h + max(0, n - 1) * gap),
        )

    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font_title = _load_font(18)
    font_label = _load_font(14)
    font_meta = _load_font(11)

    # Header
    draw.text((pad, 16), _truncate(spec.title, 60), fill=(20, 20, 20), font=font_title)
    draw.text(
        (pad, 38),
        (
            f"{spec.diagram_type.replace('_', ' ').title()} · "
            f"{len(spec.nodes)} nodes · {len(spec.edges)} edges"
        ),
        fill=(107, 114, 128),
        font=font_meta,
    )

    # Optional group frame when groups are present
    if spec.groups:
        draw.rounded_rectangle(
            (pad - 12, header_h + 8, width - pad + 12, height - 16),
            radius=12,
            outline=(197, 213, 203),
            width=2,
        )

    # Layout positions (clamped inside canvas)
    positions: dict[str, tuple[int, int]] = {}
    avail_w = max(box_w, width - pad * 2)
    avail_h = max(box_h, height - header_h - pad * 2)
    step_x = max(1, (avail_w - box_w) // max(1, n - 1)) if is_lr and n > 1 else box_w + gap
    step_y = max(1, (avail_h - box_h) // max(1, n - 1)) if not is_lr and n > 1 else box_h + gap

    for i, node in enumerate(spec.nodes):
        if is_lr:
            x = pad + (i * min(box_w + gap, step_x) if n > 1 else 0)
            y = header_h + pad
        else:
            x = (width - box_w) // 2
            y = header_h + pad + (i * min(box_h + gap, step_y) if n > 1 else 0)
        positions[node.node_id] = (x, y)

    # Edges
    for edge in spec.edges:
        src = positions.get(edge.from_node)
        dst = positions.get(edge.to_node)
        if src is None or dst is None:
            continue
        if is_lr:
            x1, y1 = src[0] + box_w, src[1] + box_h // 2
            x2, y2 = dst[0], dst[1] + box_h // 2
        else:
            x1, y1 = src[0] + box_w // 2, src[1] + box_h
            x2, y2 = dst[0] + box_w // 2, dst[1]
        draw.line((x1, y1, x2, y2), fill=(75, 85, 99), width=2)
        # Arrowhead
        if is_lr:
            draw.polygon([(x2, y2), (x2 - 9, y2 - 5), (x2 - 9, y2 + 5)], fill=(75, 85, 99))
        else:
            draw.polygon([(x2, y2), (x2 - 5, y2 - 9), (x2 + 5, y2 - 9)], fill=(75, 85, 99))
        if edge.label:
            mx = (x1 + x2) // 2 + 8
            my = (y1 + y2) // 2 - 8
            draw.text((mx, my), _truncate(edge.label, 20), fill=(75, 85, 99), font=font_meta)

    # Nodes
    for node in spec.nodes:
        x, y = positions[node.node_id]
        _draw_node(draw, node, x, y, box_w, box_h, font_label)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    png_bytes = buf.getvalue()
    if not png_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Generated image is not a valid PNG.")
    return png_bytes, width, height


def _draw_node(
    draw: ImageDraw.ImageDraw,
    node: DiagramNode,
    x: int,
    y: int,
    w: int,
    h: int,
    font: Any,
) -> None:
    radius = 28 if node.kind == "start_end" else 10
    fill = (244, 248, 245) if node.kind in {"service", "database", "concept"} else (249, 250, 251)
    outline = (31, 95, 74)
    draw.rounded_rectangle((x, y, x + w, y + h), radius=radius, fill=fill, outline=outline, width=2)
    label = _truncate(node.label, 28)
    bbox = draw.textbbox((0, 0), label, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text((x + (w - tw) // 2, y + (h - th) // 2 - 1), label, fill=(20, 20, 20), font=font)
