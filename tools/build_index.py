#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把架構卡編成目錄、網頁資料，以及給 AI 的入口檔。

在倉庫根目錄執行：

    python3 tools/build_index.py

會更新：
  - INDEX.md
  - docs/cards.json      （正式卡完整內容）
  - docs/combos.json     （從同一支影片拆出來的原片組合）
  - docs/llms.txt        （給 AI 的入口索引）
  - docs/AGENT.md        （給 AI 的工作流程）

加新卡：照 templates/card.md 寫好，放到 hooks/、structures/、endings/、styles/ 後重跑這支腳本。
加原片組合：照 templates/combo.md 寫好，放到 combos/。
similar、pairs_with、conflicts 只要寫在其中一張卡上，腳本會自動補到另一張。
不要手改上面這些自動產生的檔。

sample/ 裡的範例卡不會進入正式 cards.json，也不會寫進網站要發布的檔案。
本機若要預覽範例，可另加 --sample-json，只會在本機寫出 docs/sample-cards.json（此檔不進網站正式內容，也不應提交）。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SITE_BASE = "https://neilskilltree.github.io/video-structure-library"

FOLDER_POS = {
    "hooks": "開頭",
    "structures": "中段",
    "endings": "結尾",
    "styles": "風格",
}
POS_LABEL = {
    "開頭": "開頭",
    "中段": "中段骨架",
    "結尾": "結尾",
    "風格": "風格",
}
POS_ORDER = ["開頭", "中段", "結尾", "風格"]
FOLDER_ORDER = ["hooks", "structures", "endings", "styles"]

VALID_TYPES = {"教人做", "解釋為什麼", "說故事", "分享想法", "整理別人的內容", "通用"}
VALID_LENGTHS = {"短", "中", "長"}
VALID_FORMATS = {"解說", "劇情", "音樂影片"}
VALID_SLOTS = {"開頭", "中段", "結尾"}
# 證據由強到弱；AI 在適合度相同時照這個順序優先
EVIDENCE_ORDER = ["有數據", "多支共通", "單支未驗證"]
# 手法標籤：兩張卡有相同標籤＝做的是同一件事；要加新標籤先加在這裡
VALID_MECHANISMS = {
    "好奇缺口": "先讓觀眾知道有答案，但還不給",
    "結果先行": "先看到結果或事件，再回頭解釋",
    "反直覺": "推翻觀眾原本相信的事",
    "預埋兌現": "前面埋下的東西，後面用上",
    "首尾呼應": "結尾回到開頭，意思改變",
    "開放迴路": "結束時故意留一個沒關上的問題",
    "資訊落差": "觀眾知道的比劇中人多",
    "逐步升級": "一層比一層深或更極端",
    "重複節奏": "每段用同一個格式，觀眾抓得到規律",
    "對號入座": "讓觀眾覺得在說自己",
    "比喻具象": "用日常的東西講抽象的事",
    "先給證明": "先亮出成果或證據再往下講",
    "路線預告": "先說這支片會走哪幾段",
    "降低門檻": "讓觀眾覺得自己做得到",
    "行動落地": "把內容變成馬上能做的動作",
    "抬高觀眾": "把觀眾的角色說得有份量",
    "情緒反轉": "同一場戲裡情緒方向改變",
    "情緒收束": "用安靜的尾聲把情緒放下來",
    "畫面持續變化": "每隔幾秒畫面有一個小改變",
    "降低閱讀負擔": "畫面上的字少而且和旁白同步",
}
# 原片沒有留下來、補不了時間軸的舊組合；新組合一律要有時間軸，不要加進這裡
NO_TIMELINE_COMBOS = {"C02", "C03", "C04"}
RELATION_KEYS = ["similar", "pairs_with", "conflicts"]

SECTION_ALIASES = {
    "一句可貼給 AI 的指令": "instruction",
    "一句指令": "instruction",
    "一條系統規則": "rule",
    "系統規則": "rule",
    "骨架（順序）": "steps",
    "骨架": "steps",
    "感覺標籤": "feeling_body",
    "什麼時候用": "use_when",
    "什麼時候不要用": "avoid_when",
    "需要的素材": "needs",
    "節奏": "rhythm",
    "不屬於骨架（不要照抄）": "not_skeleton",
    "不屬於骨架": "not_skeleton",
    "來源": "source",
    "怎麼排": "how",
}


LIST_KEYS = (
    "types", "length", "feeling", "formats", "mechanisms", "also_covers",
    "similar", "pairs_with", "conflicts", "cards",
)


def fail(msg: str) -> None:
    print(f"錯誤：{msg}", file=sys.stderr)


def parse_scalar_list(raw: str):
    raw = raw.strip()
    if not raw:
        return []
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return []
        return [item.strip().strip("'\"") for item in inner.split(",") if item.strip()]
    if raw == "通用":
        return ["通用"]
    return [raw.strip().strip("'\"")]


def parse_front_matter(text: str):
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    fm_text = text[3:end].strip("\n")
    body = text[end + 4 :]
    if body.startswith("\n"):
        body = body[1:]

    data = {}
    current_key = None
    for line in fm_text.splitlines():
        if re.match(r"^-\s+", line) and current_key:
            item = re.sub(r"^-\s+", "", line).strip().strip("'\"")
            if not isinstance(data[current_key], list):
                data[current_key] = [data[current_key]] if data[current_key] else []
            data[current_key].append(item)
            continue
        m = re.match(r"^([A-Za-z0-9_]+)\s*:\s*(.*)$", line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        current_key = key
        if val == "" or val == "|" or val == ">":
            data[key] = []
        elif key in LIST_KEYS or (val.startswith("[") and val.endswith("]")):
            data[key] = parse_scalar_list(val)
        else:
            data[key] = val.strip("'\"")
    return data, body


def split_sections(body: str):
    sections = {}
    current = "_preamble"
    chunks = {current: []}
    for line in body.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            chunks[current] = []
        else:
            chunks.setdefault(current, []).append(line)
    for title, lines in chunks.items():
        sections[title] = "\n".join(lines).strip()
    return sections


def first_paragraph(text: str) -> str:
    parts = re.split(r"\n\s*\n", text.strip())
    if not parts:
        return ""
    return re.sub(r"\s+", " ", parts[0]).strip()


def parse_steps(text: str):
    steps = []
    for line in text.splitlines():
        m = re.match(r"^\s*(?:\d+[\.、\)]\s+|[-*]\s+)(.+)$", line)
        if m:
            steps.append(m.group(1).strip())
    if not steps and text.strip():
        steps = [re.sub(r"\s+", " ", text.strip())]
    return steps


def parse_feeling(value, body_section: str):
    items = []
    if isinstance(value, list):
        items.extend(value)
    elif isinstance(value, str) and value:
        items.extend(parse_scalar_list(value) if value.startswith("[") else [value])
    if not items and body_section:
        items = [p.strip() for p in re.split(r"[、,，]", body_section) if p.strip()]
    seen = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def card_from_file(path: Path, folder: str | None, is_sample: bool):
    text = path.read_text(encoding="utf-8")
    fm, body = parse_front_matter(text)
    sections = split_sections(body)

    mapped = {}
    for title, content in sections.items():
        key = SECTION_ALIASES.get(title)
        if key:
            mapped[key] = content

    if folder in FOLDER_POS:
        position = FOLDER_POS[folder]
        rel = f"{folder}/{path.name}"
    else:
        raw_pos = str(fm.get("position") or "").strip()
        position = "中段"
        for label in POS_ORDER:
            if raw_pos.startswith(label) or label in raw_pos:
                position = label
                break
        rel = str(path.relative_to(REPO)).replace("\\", "/")

    types = fm.get("types") if isinstance(fm.get("types"), list) else parse_scalar_list(str(fm.get("types") or ""))
    length = fm.get("length") if isinstance(fm.get("length"), list) else parse_scalar_list(str(fm.get("length") or ""))
    types = [t for t in types if t]
    length = [x for x in length if x]

    unknown_t = [t for t in types if t not in VALID_TYPES]
    unknown_l = [x for x in length if x not in VALID_LENGTHS]

    instruction = first_paragraph(mapped.get("instruction") or "")
    rule = first_paragraph(mapped.get("rule") or "")
    steps = parse_steps(mapped.get("steps") or "")
    feeling = parse_feeling(fm.get("feeling"), mapped.get("feeling_body") or "")

    def fm_list(key):
        val = fm.get(key)
        if isinstance(val, list):
            return [x for x in val if x]
        return [x for x in parse_scalar_list(str(val or "")) if x]

    formats = fm_list("formats")
    mechanisms = fm_list("mechanisms")
    also_covers = fm_list("also_covers")
    evidence = str(fm.get("evidence") or "").strip()
    card = {
        "id": str(fm.get("id") or path.stem),
        "name": str(fm.get("name") or path.stem),
        "position": position,
        "position_label": POS_LABEL.get(position, position),
        "position_raw": str(fm.get("position") or position),
        "types": types,
        "length": length,
        "feeling": feeling,
        "instruction": instruction,
        "rule": rule,
        "steps": steps,
        "rhythm": first_paragraph(mapped.get("rhythm") or ""),
        "not_skeleton": first_paragraph(mapped.get("not_skeleton") or ""),
        "formats": formats,
        "mechanisms": mechanisms,
        "use_when": first_paragraph(mapped.get("use_when") or ""),
        "avoid_when": first_paragraph(mapped.get("avoid_when") or ""),
        "needs": parse_steps(mapped.get("needs") or ""),
        "also_covers": also_covers,
        "similar": fm_list("similar"),
        "pairs_with": fm_list("pairs_with"),
        "conflicts": fm_list("conflicts"),
        "evidence": evidence,
        "source_url": str(fm.get("source_url") or ""),
        "source": (mapped.get("source") or "").strip(),
        "file": rel,
        "sample": bool(is_sample),
    }
    warnings = []
    if not is_sample:
        bad = [x for x in formats if x not in VALID_FORMATS]
        if bad or not formats:
            warnings.append(f"{rel} 的 formats 沒填或有未登記的值：{bad}")
        bad = [x for x in mechanisms if x not in VALID_MECHANISMS]
        if bad or not mechanisms:
            warnings.append(f"{rel} 的 mechanisms 沒填或有未登記的值：{bad}")
        bad = [x for x in also_covers if x not in VALID_SLOTS]
        if bad:
            warnings.append(f"{rel} 的 also_covers 有未登記的值：{bad}")
        if evidence not in EVIDENCE_ORDER:
            warnings.append(f"{rel} 的 evidence 要是 {EVIDENCE_ORDER} 其中一個")
        if evidence == "有數據" and not card["source_url"]:
            warnings.append(f"{rel} 標了「有數據」但沒有 source_url")
        if not card["use_when"]:
            warnings.append(f"{rel} 缺少「什麼時候用」")
        if not card["avoid_when"]:
            warnings.append(f"{rel} 缺少「什麼時候不要用」")
        if not card["needs"]:
            warnings.append(f"{rel} 缺少「需要的素材」")
    if unknown_t:
        warnings.append(f"{rel} 有未登記的類型標籤：{unknown_t}")
    if unknown_l:
        warnings.append(f"{rel} 有未登記的長短標籤：{unknown_l}")
    if not instruction:
        warnings.append(f"{rel} 缺少「一句指令」")
    if not rule:
        warnings.append(f"{rel} 缺少「系統規則」")
    if not steps:
        warnings.append(f"{rel} 缺少「骨架」步驟")
    return card, warnings


def collect_official():
    cards = []
    warnings = []
    for folder in FOLDER_ORDER:
        d = REPO / folder
        if not d.is_dir():
            continue
        for path in sorted(d.glob("*.md")):
            card, warns = card_from_file(path, folder, is_sample=False)
            cards.append(card)
            warnings.extend(warns)
    return cards, warnings


def link_relations(cards):
    """把 similar / pairs_with / conflicts 補成雙向，並檢查指到的卡存在。"""
    warnings = []
    by_id = {c["id"]: c for c in cards}
    for key in RELATION_KEYS:
        for card in cards:
            for other in list(card[key]):
                if other == card["id"] or other not in by_id:
                    warnings.append(f"{card['file']} 的 {key} 指到不存在的卡：{other}")
                    card[key].remove(other)
                elif card["id"] not in by_id[other][key]:
                    by_id[other][key].append(card["id"])
        for card in cards:
            card[key] = sorted(set(card[key]))
    for card in cards:
        both = set(card["pairs_with"]) & set(card["conflicts"])
        if both:
            warnings.append(f"{card['file']} 同時把 {sorted(both)} 標成互補和衝突")
    return warnings


def to_seconds(text: str) -> int:
    total = 0
    for part in text.split(":"):
        total = total * 60 + int(part)
    return total


def parse_timeline(text: str, duration: str, card_ids, rel: str):
    """讀「原片時間軸」的表格，檢查時間相接、占比正確、每張卡都有出現。"""
    rows = []
    throughout = []
    warnings = []
    clock = r"\d+(?::\d{2}){1,2}"
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("貫穿全片："):
            throughout = re.findall(r"[HSEY]\d{2}", line)
            continue
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if cells[0] == "時間" or not cells[0].strip("-: "):
            continue
        m = re.fullmatch(rf"({clock})\s*[–-]\s*({clock})", cells[0])
        if len(cells) != 4 or not m or not re.fullmatch(r"\d+%", cells[1]) or not cells[3]:
            warnings.append(f"{rel} 的時間軸有一列格式不對：{line}")
            continue
        rows.append(
            {
                "start": m.group(1),
                "end": m.group(2),
                "percent": int(cells[1][:-1]),
                "cards": re.findall(r"[HSEY]\d{2}", cells[2]),
                "what": cells[3],
            }
        )
    if not rows:
        warnings.append(f"{rel} 缺少「原片時間軸」")
        return rows, throughout, warnings
    if not re.fullmatch(clock, duration):
        warnings.append(f"{rel} 缺少 duration（片長，例如 1:30）")
        return rows, throughout, warnings
    total = to_seconds(duration)
    expected = 0
    for row in rows:
        start, end = to_seconds(row["start"]), to_seconds(row["end"])
        if start != expected or end <= start:
            warnings.append(f"{rel} 的時間軸在 {row['start']} 沒有和前一段相接")
        if total and abs((end - start) / total * 100 - row["percent"]) > 1:
            warnings.append(f"{rel} 的時間軸 {row['start']} 那段占比不對")
        expected = end
    if expected != total:
        warnings.append(f"{rel} 的時間軸沒有剛好到片尾 {duration}")
    order = []
    for cid in [c for row in rows for c in row["cards"]] + throughout:
        if cid not in order:
            order.append(cid)
    if order != list(card_ids):
        warnings.append(f"{rel} 的 cards 和時間軸的卡或出現順序不一致：時間軸是 {order}")
    return rows, throughout, warnings


def collect_combos(cards):
    by_id = {c["id"]: c for c in cards}
    combos = []
    warnings = []
    d = REPO / "combos"
    if not d.is_dir():
        return combos, warnings
    for path in sorted(d.glob("*.md")):
        fm, body = parse_front_matter(path.read_text(encoding="utf-8"))
        sections = split_sections(body)
        rel = f"combos/{path.name}"
        ids = fm.get("cards") if isinstance(fm.get("cards"), list) else []
        missing = [i for i in ids if i not in by_id]
        if missing or len(ids) < 2:
            warnings.append(f"{rel} 的 cards 少於兩張或指到不存在的卡：{missing}")
        evidence = str(fm.get("evidence") or "").strip()
        if evidence not in EVIDENCE_ORDER:
            warnings.append(f"{rel} 的 evidence 要是 {EVIDENCE_ORDER} 其中一個")
        combo_id = str(fm.get("id") or path.stem)
        duration = str(fm.get("duration") or "")
        timeline, throughout = [], []
        if combo_id not in NO_TIMELINE_COMBOS:
            timeline, throughout, warns = parse_timeline(sections.get("原片時間軸") or "", duration, ids, rel)
            warnings.extend(warns)
        combos.append(
            {
                "id": combo_id,
                "name": str(fm.get("name") or path.stem),
                "cards": [i for i in ids if i in by_id],
                "card_names": [by_id[i]["name"] for i in ids if i in by_id],
                "types": fm.get("types") if isinstance(fm.get("types"), list) else [],
                "length": fm.get("length") if isinstance(fm.get("length"), list) else [],
                "formats": fm.get("formats") if isinstance(fm.get("formats"), list) else [],
                "how": first_paragraph(sections.get("怎麼排") or ""),
                "duration": duration,
                "timeline": timeline,
                "throughout": throughout,
                "use_when": first_paragraph(sections.get("什麼時候用") or ""),
                "evidence": evidence,
                "source_url": str(fm.get("source_url") or ""),
                "source": (sections.get("來源") or "").strip(),
                "file": rel,
            }
        )
    return combos, warnings


def collect_samples():
    cards = []
    warnings = []
    d = REPO / "sample"
    if not d.is_dir():
        return cards, warnings
    pos_order = {name: i for i, name in enumerate(FOLDER_POS.values())}
    for path in sorted(d.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        card, warns = card_from_file(path, None, is_sample=True)
        card["file"] = f"sample/{path.name}"
        cards.append(card)
        warnings.extend(warns)
    cards.sort(key=lambda c: (pos_order.get(c["position"], 9), c["id"]))
    return cards, warnings


def inventory(cards):
    groups = {pos: [] for pos in POS_ORDER}
    for card in cards:
        groups.setdefault(card["position"], []).append(card)
    return groups


def render_index(cards, combos=()):
    lines = ["# INDEX（自動產生）", "", "## 卡片", ""]
    for card in cards:
        types = ", ".join(card["types"])
        length = ", ".join(card["length"])
        feeling = ", ".join(card["feeling"])
        formats = ", ".join(card["formats"])
        mech = ", ".join(card["mechanisms"])
        lines.append(
            f"- {card['id']} | {card['file']} | {card['name']} | 類型 [{types}] | 長短 [{length}] | "
            f"形式 [{formats}] | 手法 [{mech}] | 證據 {card['evidence']} | [{feeling}]"
        )
    if len(cards) == 0:
        lines.append("- （還沒有卡）")
    lines += ["", "## 原片組合", ""]
    for combo in combos:
        lines.append(
            f"- {combo['id']} | {combo['file']} | {' + '.join(combo['cards'])} | {combo['name']} | 證據 {combo['evidence']}"
        )
    if not combos:
        lines.append("- （還沒有組合）")
    lines.append("")
    return "\n".join(lines)


def inventory_lines(cards, heading_level=2):
    groups = inventory(cards)
    mark = "#" * heading_level
    lines = [f"{mark} 目前庫存", "", f"目前共 {len(cards)} 張卡。", ""]
    for pos in POS_ORDER:
        label = POS_LABEL[pos]
        items = groups.get(pos) or []
        if not items:
            lines.append(f"- {label}：還沒有卡")
        else:
            names = "、".join(c["name"] for c in items)
            lines.append(f"- {label}：{len(items)} 張（{names}）")
    lines.append("")
    return lines


def combo_lines(combos):
    lines = ["## 原片組合", ""]
    if not combos:
        lines += ["還沒有組合。", ""]
        return lines
    lines += ["這些卡在同一支影片裡一起出現過，是庫裡唯一實際被一起用過的搭配。", ""]
    for combo in combos:
        lines.append(
            f"- {combo['id']}：{' + '.join(combo['cards'])}（{combo['name']}；證據：{combo['evidence']}）"
        )
    lines.append("")
    return lines


def render_llms_txt(cards, combos):
    lines = [
        "# Video Library 影片架構庫",
        "",
        "> 這是一個公開的影片骨架圖書館。只收「怎麼講」，不收題材點子，也不決定最後要輸出成什麼格式。",
        "",
        f"本站：{SITE_BASE}/",
        "",
        "## 給 AI 讀的檔案",
        "",
        f"- [AGENT.md]({SITE_BASE}/AGENT.md)：工作流程和選卡規則",
        f"- [cards.json]({SITE_BASE}/cards.json)：全部正式卡片的完整內容，包含適用條件、需要的素材、手法、卡片之間的關係和證據",
        f"- [combos.json]({SITE_BASE}/combos.json)：從同一支影片拆出來的原片組合",
        "",
        *inventory_lines(cards, heading_level=2),
        *combo_lines(combos),
        "## 工作流程（摘要）",
        "",
        f"1. 先讀 {SITE_BASE}/cards.json 和 {SITE_BASE}/combos.json",
        "2. 分析使用者貼的想法、文案或腳本，判斷類型、長短、形式，以及他手上有哪些素材",
        "3. 用類型、長短、形式篩卡，再用「什麼時候不要用」和「需要的素材」刪掉不適合的",
        "4. 組出三組搭配：先看有沒有適合的原片組合，再照卡片關係自己組；每組說明為什麼適合、證據多強",
        "5. 讓使用者選一組，再把選定卡片的完整內容和使用者的想法交給下一步。輸出格式由使用者決定",
        "",
        "只能判斷骨架適不適合，不得保證流量或成效。",
        "",
    ]
    return "\n".join(lines)


def render_agent_md(cards, combos):
    mech_lines = [f"- {name}：{desc}" for name, desc in VALID_MECHANISMS.items()]
    lines = [
        "# 影片架構庫：給 AI 的工作流程",
        "",
        "你正在使用一個公開的影片骨架圖書館。這裡只收「怎麼講」的骨架，不收題材點子，也不幫使用者決定最後要輸出成什麼格式。",
        "",
        f"本站：{SITE_BASE}/",
        "",
        "## 你要讀的資料",
        "",
        "兩份都要一次讀完，不要只看卡片名稱：",
        "",
        f"- {SITE_BASE}/cards.json",
        f"- {SITE_BASE}/combos.json",
        "",
        "## 卡片欄位怎麼讀",
        "",
        "用來篩選：",
        "",
        "- position：這張卡放在哪裡（開頭、中段、結尾、風格）",
        "- types：內容類型（教人做、解釋為什麼、說故事、分享想法、整理別人的內容、通用）",
        "- length：短（90 秒內）、中（1–5 分鐘）、長（5 分鐘以上）",
        "- formats：解說（口播或圖解，有人在講）、劇情（有角色演出的故事）、音樂影片",
        "- use_when／avoid_when：什麼時候用、什麼時候不要用",
        "- needs：使用者手上必須有的素材。缺任何一項，這張卡就寫不出來",
        "",
        "用來比較和搭配：",
        "",
        "- mechanisms：這張卡靠什麼手法留住觀眾。兩張卡標籤相同，代表做的是同一件事",
        "- similar：手法相同、放在同一個位置的卡。同一組搭配裡只選一張，但很適合放進不同組讓使用者比較",
        "- pairs_with：互補的卡，放在一起會互相加強",
        "- conflicts：不能放在同一支片的卡",
        "- also_covers：這張卡自己已經包了哪些位置。例如中段卡標了「開頭」，就不要再另外選開頭卡",
        "",
        "用來判斷可信度：",
        "",
        "- evidence：有數據（有來源連結，表現高於該頻道平常水準）、多支共通（多支影片都這樣做，沒有留連結）、單支未驗證（只從一支影片拆出來，沒有數據）",
        "- source：來源說明，以及收錄時改過什麼",
        "",
        "combos.json 另外有原片的完整結構：",
        "",
        "- duration：原片片長",
        "- timeline：原片從頭到尾每一段的起訖時間、占比（percent）、用到的卡和在做什麼。cards 是空的，代表那段沒有對應的卡，照 what 的說明寫",
        "- throughout：貫穿全片的風格卡",
        "- timeline 是空的，代表原片沒有留下來，只能參考 how 的排法",
        "",
        "寫腳本時要用的內容：instruction（一句指令）、rule（系統規則）、steps（骨架步驟）、rhythm（節奏）、not_skeleton（原片裡不屬於骨架、不要照抄的東西）。",
        "",
        "## 手法標籤",
        "",
        *mech_lines,
        "",
        *inventory_lines(cards, heading_level=2),
        *combo_lines(combos),
        "## 工作流程",
        "",
        "請按下面六步做，不要跳過，也不要自行增加輸出格式的預設。",
        "",
        "① 讀完 cards.json 和 combos.json。",
        "",
        "② 分析使用者貼上來的想法、文案或腳本。這份文字可能是口述轉成的，可能很雜。判斷四件事：類型、長短、形式，以及他手上有哪些素材（故事、成果、數據、比喻、對照）。不確定時把你的判斷講明白，讓使用者改正。",
        "",
        "③ 篩卡。先用 types、length、formats 篩；再讀每張候選卡的 avoid_when，符合就刪掉；再對 needs，使用者缺的素材如果是他補得出來的，問他有沒有，補不出來就刪掉這張卡。",
        "",
        "④ 組三組搭配，每組是「開頭＋中段＋結尾」，風格卡選用。規則如下：",
        "",
        "- 先看 combos.json 有沒有適合的原片組合，有就優先當其中一組，並說明它來自同一支影片",
        "- 自己組的時候，優先選彼此在 pairs_with 裡的卡",
        "- 同一組裡不放兩張互為 similar 的卡，也不放互為 conflicts 的卡",
        "- 中段卡的 also_covers 如果包含開頭或結尾，那個位置就不再另外選卡，或只選它 pairs_with 裡的卡來加強",
        "- 中段可以放兩張：一張當主線，一張用在段落裡面。要說清楚誰是主線",
        "- 三組之間要有真的差別：手法不同（看 mechanisms），而不是同一招換個名字。互為 similar 的卡分到不同組，正好讓使用者比較",
        "- 適合度相同時，證據強的排前面：有數據、多支共通、單支未驗證",
        "",
        "每組用白話說明：為什麼適合這次的想法、用到哪些素材、主要靠什麼手法、證據多強。",
        "",
        "若某一類還沒有適合的卡，直接說「這個庫目前還沒有這類卡」，不要編造，也不要硬塞不適合的卡。可以給不完整的組合，並標出缺的是哪一部分。",
        "",
        "⑤ 讓使用者選一組。等他選定後再往下做。",
        "",
        "⑥ 把選定卡片的 instruction、rule、steps、rhythm、not_skeleton 和使用者原本的想法，一起交給下一步。輸出格式由使用者自己決定。選的是有 timeline 的原片組合時，把 timeline 也一起交出去，段落順序照原片，長度用占比換算成這次的片長，不要照抄秒數。",
        "",
        "## 請遵守",
        "",
        "- 只能判斷這副骨架適不適合這次的想法，不得保證流量、觀看數或成效。「有數據」指的是來源影片整支的表現，不代表一定是結構造成的。",
        "- 不要編造本庫沒有的卡片或組合。",
        "- 不要把題材點子寫進這個庫。",
        "- 不要替使用者決定輸出格式。",
        "",
    ]
    return "\n".join(lines)


def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def official_payload(cards):
    # 給網站和 AI 用的正式內容，不含 sample 標記噪音，但保留完整欄位
    out = []
    for card in cards:
        item = dict(card)
        item.pop("sample", None)
        out.append(item)
    return out


def main():
    parser = argparse.ArgumentParser(description="產生影片架構庫目錄與 AI 入口檔")
    parser.add_argument(
        "--sample-json",
        action="store_true",
        help="本機預覽用：另寫 docs/sample-cards.json（不要提交，也不會當作網站正式內容）",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="正式卡或組合有任何警告就回傳失敗（加卡後檢查用）",
    )
    args = parser.parse_args()

    official, warns1 = collect_official()
    samples, warns2 = collect_samples()
    warns3 = link_relations(official)
    combos, warns4 = collect_combos(official)
    for w in warns1 + warns2 + warns3 + warns4:
        fail(w)

    if any(c.get("sample") or str(c.get("file", "")).startswith("sample/") for c in official):
        fail("正式卡混入了範例卡，已中止寫入。")
        return 1

    payload = official_payload(official)
    (REPO / "INDEX.md").write_text(render_index(official, combos), encoding="utf-8")
    write_json(REPO / "docs" / "cards.json", payload)
    write_json(REPO / "docs" / "combos.json", combos)
    (REPO / "docs" / "llms.txt").write_text(render_llms_txt(official, combos), encoding="utf-8")
    (REPO / "docs" / "AGENT.md").write_text(render_agent_md(official, combos), encoding="utf-8")

    sample_path = REPO / "docs" / "sample-cards.json"
    if args.sample_json:
        write_json(sample_path, samples)
        print(f"本機預覽用範例卡 {len(samples)} 張 → docs/sample-cards.json（不要提交）")
    elif sample_path.exists():
        sample_path.unlink()
        print("已移除 docs/sample-cards.json，避免進入網站正式內容")

    print(f"正式卡 {len(official)} 張、原片組合 {len(combos)} 組 → INDEX.md、docs/cards.json、docs/combos.json、docs/llms.txt、docs/AGENT.md")
    if args.strict and (warns1 + warns3 + warns4):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
