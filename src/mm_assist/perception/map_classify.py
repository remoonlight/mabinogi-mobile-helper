"""地图文字过滤。"""

from __future__ import annotations


from mm_assist.perception.list_ocr import normalize_text
from mm_assist.perception.ocr import OcrLine




def _blob(lines: list[OcrLine]) -> str:
    return normalize_text("".join(L.text for L in lines))
