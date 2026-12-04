#!/usr/bin/env python3
"""Convert uploaded card-style MD manuals into format-3 knowledge-point JSON + lexicon."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

UPLOAD = Path("/cursor/stores/self/uploads")
OUT = Path("/agent/repos/manuals")
BUILT = date.today().isoformat()

HAN = re.compile(r"[\u3400-\u9fff]+")
HAN2_10 = re.compile(r"[\u3400-\u9fff]{2,10}")
HAN3 = re.compile(r"[\u3400-\u9fff]{3,}")
HAN2P = re.compile(r"[\u3400-\u9fff]{2,}")
TECH_TAIL = re.compile(
    r"(?:系统|液压|空速|发电机|起落架|襟翼|缝翼|刹车|燃油|驾驶舱|指示|程序|活门|阀门|警告|高度|速度|压力|温度|模式|电门|组件|环路|油箱|泵|刻度|翼尖|自动驾驶|推力|汇流条|重量|着陆)$"
)
LEX_EDGE = re.compile(r"^[的了是在有与和及到得着过也就都还被把比]+|[的了是在与和及到得着过也就都还]+$")
LEX_BAD = re.compile(
    r"^(?:可以|如果|或者|以及|进行|一个|这个|那个|时候|之后|之前|根据|由于|通过|对于|下页|接下|如下|以上|以下|同时|已经|可能|应当|应该|不要|不是|没有|所有|任何|其他|其中|然后|但是|因为|所以|只是|还是|或者|并且)"
)
FILLER = re.compile(r"^[的了是在有与和及到得着过也就都还可如或以及]$")
LEX_SEEDS = [
    "不可靠空速", "空速不可靠", "空速指示不可靠", "指示空速不可靠", "记忆项目",
    "绿液压系统", "绿液压", "绿系统",
    "黄液压系统", "黄液压", "黄系统", "蓝液压系统", "蓝液压", "蓝系统", "备用速度刻度",
    "液压系统", "不可靠指示", "着陆重量", "最大着陆重量", "起飞重量", "最大起飞重量",
    "零燃油重量", "最大零燃油重量", "可用推力", "最大可用推力", "机头高", "改出逻辑",
    "电气系统", "应急发电机", "冲压空气涡轮", "重力下起落架", "烟雾抽排", "紧急下降",
]


def clip(s: str, n: int = 48) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip())
    return s if len(s) <= n else s[: n - 1] + "…"


def clean_title(s: str) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip())
    s = s.strip(" •·:-")
    s = re.sub(r"\s*\([^)]*Card[^)]*\)\s*$", "", s, flags=re.I)
    s = re.sub(r"卡片$", "", s).strip(" •·:-")
    # Keep Chinese core; drop trailing English parentheticals for ld/secT display
    s = re.sub(r"\s*\([^)]*\)\s*$", "", s)
    return s.strip(" •·:-")


def zh_aliases(blob: str) -> list[str]:
    if not blob:
        return []
    parts = re.split(r"[,，、/;／|｜]+", blob)
    out = []
    for p in parts:
        p = p.strip().strip("[]【】 ")
        if not p or re.search(r"[A-Za-z]", p):
            continue
        for m in HAN2_10.findall(p):
            if 2 <= len(m) <= 10:
                out.append(m)
    # unique preserve order
    seen = set()
    uniq = []
    for x in out:
        if x not in seen:
            seen.add(x)
            uniq.append(x)
    return uniq


def extract_alias_field(body: str) -> str:
    m = re.search(
        r"【检索词库/别名】[：:\s]*\[?([^】\n【]{0,300})\]?",
        body,
    )
    if m:
        # stop before next field markers
        raw = re.split(r"(?:适用机型|修复期限|放行条件|触发条件|核心处置|维度内容)", m.group(1))[0]
        return raw
    m = re.search(r"检索词库\s*/\s*别名矩阵\s*([^硬维度\n]{0,300})", body)
    if m:
        return re.split(r"(?:硬性|系统描述|控制逻辑|物理限制|标准处置)", m.group(1))[0]
    # SOP five-vector style: collect Formal Terms / Crew Slang / Typos lines
    bits = []
    for lab in ("中文正式技术术语", "驾驶舱口语化俗称", "音似/错别字/别名"):
        mm = re.search(lab + r"[^：:]*[：:]\s*([^•\n]{0,300})", body)
        if mm:
            bits.append(mm.group(1))
    return "、".join(bits)


def extract_src(body: str, manual: str) -> str:
    m = re.search(r"【出处元数据】[：:]\s*([^•【\n]{0,200})", body)
    if m:
        return "手册来源：" + m.group(1).strip()
    m = re.search(r"手册来源[：:]\s*([^\n•]{0,120})", body)
    if m:
        src = m.group(1).strip()
        src = re.split(r"[。；;]", src)[0].strip()
        if 3 <= len(src) <= 100:
            return "手册来源：" + src
    return f"手册来源：A330 {manual}"


def guess_tags(manual: str, title: str, body: str, card_id: str) -> str:
    tags = [f"#{manual}"]
    blob = f"{title}\n{body}\n{card_id}"
    head = (title + "\n" + body[:180])
    if re.search(r"技术缩略语与别名词库|Acronym Matrix|专业缩略语对照", head) or card_id.endswith("GLOSSARY-001"):
        tags += ["#GLOSSARY", "#名词解释"]
    if re.search(r"\bMEL\b|放行|修复期限|NIL|No-Go|不可放行|签派", blob):
        tags += ["#MEL", "#LIM"]
    if re.search(r"硬性限制|门限|严禁|WARNING|最大时间|少于\s*\d", blob):
        tags += ["#LIM", "#HARD_LIMITS"]
    if re.search(r"步骤|标准程序|复位|喊话|检查单|Memory|处置动作|操作要领", blob):
        tags += ["#SOP", "#PRO"]
    if re.search(r"热失控|烟雾|紧急下降|FAULT|应急构型", blob) or "-ABN-" in card_id or card_id.startswith("ABN-"):
        tags += ["#ABN"]
    if re.search(r"机制|逻辑|拓扑|原理|架构|位置计算", blob) or card_id.startswith("DSC-"):
        tags += ["#DSC"]
    seen = set()
    out = []
    for t in tags:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return " ".join(out)


def make_chunk(n: int, card_id: str, title: str, body: str, manual: str, ch: str, ch_t: str) -> dict:
    aliases = zh_aliases(extract_alias_field(body))
    ld_parts = [clean_title(title)] + aliases[:8]
    ld = "、".join(dict.fromkeys([p for p in ld_parts if p]))
    src = extract_src(body, manual)
    # Keep searchable aliases near the front of body for typed search, without English-only noise.
    alias_line = ""
    raw_alias = extract_alias_field(body)
    zh_only = [a for a in re.split(r"[,，、/;／|｜]+", raw_alias) if a.strip() and not re.fullmatch(r"[A-Za-z0-9./+\- ]+", a.strip())]
    if zh_only:
        alias_line = "检索别名：" + "、".join(x.strip() for x in zh_only[:20]) + "\n"
    text = f"{clean_title(title)}\n{alias_line}{body.strip()}".strip()
    # Soft-normalize excessive whitespace but keep ASCII diagram newlines
    if text.count("\n") <= 2:
        text = re.sub(r"[ \t]+", " ", text)
    tags = guess_tags(manual, title, body, card_id)
    return {
        "pg": n + 1,
        "k": "kp",
        "t": text,
        "n": n,
        "id": card_id,
        "ld": clip(ld, 80),
        "ch": ch,
        "chT": ch_t,
        "sec": card_id,
        "secT": clip(clean_title(title), 80),
        "src": src,
        "tags": tags,
        "kp": 1,
    }


def pack(name: str, source: str, chunks: list[dict]) -> dict:
    return {
        "format": 3,
        "coalesce": 1,
        "unit": "knowledge-point",
        "name": name,
        "source": source,
        "built": BUILT,
        "pages": len(chunks),
        "chunks": chunks,
    }


# ---------- parsers ----------

def parse_fctm(text: str) -> list[dict]:
    """Split on 卡片编号：CARD-…; title is text before bullet."""
    ids = list(re.finditer(r"卡片编号：(CARD-[A-Z0-9\-]+)", text))
    chunks = []
    for i, m in enumerate(ids):
        card_id = m.group(1)
        start = m.start()
        # walk back to section heading like 1.1 / 2.3 / 5.1
        back = text[max(0, start - 120) : start]
        hm = re.search(r"(\d+\.\d+)\s+(.+)$", back)
        if hm:
            title = f"{hm.group(1)} {clean_title(hm.group(2))}"
        else:
            title = card_id
        end = ids[i + 1].start() if i + 1 < len(ids) else len(text)
        # include from heading if found
        body_start = start
        if hm:
            body_start = start - (len(back) - hm.start())
        body = text[body_start:end].strip()
        # chapter from first digit
        ch = card_id.split("-")[1] if "-" in card_id else "FCTM"
        chunks.append(make_chunk(i, card_id, title, body, "FCTM", ch, f"FCTM {ch}"))
    return chunks


def parse_fcom(text: str) -> list[dict]:
    # Card starts are "N.N 卡片：". Source may glue Ident ME-31-00006649 + 4.2 → …000066494.2 卡片：
    starts = []
    for m in re.finditer(r"卡片：", text):
        pre = text[max(0, m.start() - 16) : m.start()]
        sm = re.search(r"([1-9]\.\d)\s*$", pre)
        if not sm:
            continue
        sec = sm.group(1)
        # body/title start at section number
        sec_pos = m.start() - (len(pre) - sm.start())
        starts.append((sec_pos, sec, m.end()))
    gloss = re.search(r"(?<![.\d])5\.\s+全手册技术缩略语与别名词库总表", text)
    chunks = []
    for i, (pos, sec, title_at) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else (gloss.start() if gloss else len(text))
        if gloss and pos < gloss.start() < end:
            end = gloss.start()
        rest = text[title_at : title_at + 160]
        core = re.split(r"维度内容|检索词库", rest)[0]
        core = re.sub(r"\s*\([^)]*\)", " ", core)
        title = f"{sec} {clean_title(core)}"
        body = text[pos:end].strip()
        # If glued Ident ate the real 4.2 boundary, prefix a clean heading for readability
        if i > 0 and not re.match(rf"{re.escape(sec)}\s+卡片：", body):
            body = f"{sec} 卡片：{body}"
        theme = "DSC"
        if sec.startswith("2."):
            theme = "NOR"
        elif sec.startswith("3."):
            theme = "ABN"
        elif sec.startswith("4."):
            theme = "MEL"
        cid = f"{theme}-{sec.replace('.', '-')}"
        chunks.append(make_chunk(i, cid, title, body, "FCOM", theme, f"FCOM {theme}"))
    if gloss:
        body = text[gloss.start() :].strip()
        chunks.append(
            make_chunk(
                len(chunks),
                "FCOM-GLOSSARY-001",
                "全手册技术缩略语与别名词库总表",
                body,
                "FCOM",
                "GLOSS",
                "FCOM 缩略语",
            )
        )
    return chunks


def parse_qrh(text: str) -> list[dict]:
    # Real cards: N.N … followed eventually by 【检索词库/别名】 (skip architecture §1)
    candidates = list(re.finditer(r"(?<!\d)(\d+\.\d+)\s+", text))
    cards = []
    for m in candidates:
        num = m.group(1)
        if num.startswith("1."):
            continue  # architecture / standards
        window = text[m.start() : m.start() + 220]
        if "【检索词库/别名】" not in window and "检索词库" not in window:
            # allow a bit further
            window2 = text[m.start() : m.start() + 400]
            if "【检索词库/别名】" not in window2:
                continue
        # title until Card) or 卡片 or first •
        tm = re.match(
            r"\d+\.\d+\s+(.+?(?:卡片|Card))(?:\s*\([^)]*\))?",
            text[m.start() : m.start() + 180],
            flags=re.I,
        )
        if tm:
            title = f"{num} {tm.group(1)}"
            title = re.sub(r"\s*\([^)]*Card[^)]*\)", "", title, flags=re.I)
        else:
            title = f"{num} QRH卡片"
        cards.append((m.start(), num, clean_title(title)))
    # de-dupe by start
    uniq = []
    seen_pos = set()
    for c in cards:
        if c[0] in seen_pos:
            continue
        seen_pos.add(c[0])
        uniq.append(c)
    chunks = []
    for i, (pos, num, title) in enumerate(uniq):
        end = uniq[i + 1][0] if i + 1 < len(uniq) else len(text)
        body = text[pos:end].strip()
        major = num.split(".")[0]
        theme = {"2": "ABN", "3": "RES", "4": "NOR", "5": "NOR", "6": "MEL"}.get(major, "QRH")
        cid = f"QRH-{theme}-{num.replace('.', '-')}"
        chunks.append(make_chunk(i, cid, title, body, "QRH", theme, f"QRH {theme}"))
    return chunks


def parse_mel(text: str) -> list[dict]:
    # Skip the architecture example "例如 ### 卡片 21-28-09C"
    starts = []
    for m in re.finditer(
        r"卡片\s+([A-Z0-9][A-Z0-9./\-]*|[A-Z]{2,}[A-Z0-9\-_/]*)\s*[：:]\s*([^•【]{2,100}?)"
        r"(?=\s*[•·]|\s*【|$)",
        text,
    ):
        # skip schema example inside architecture
        ctx = text[max(0, m.start() - 30) : m.start()]
        if "例如" in ctx or "###" in ctx or "H3 标题" in ctx:
            continue
        starts.append(m)
    chunks = []
    for i, m in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        item = m.group(1).strip()
        title = f"{item} {m.group(2).strip()}"
        body = text[m.start() : end].strip()
        cid = f"MEL-{re.sub(r'[^A-Z0-9\-]+', '-', item).strip('-')}"
        ch = item.split("-")[0] if "-" in item else item[:4]
        chunks.append(make_chunk(i, cid, title, body, "MEL", ch, f"MEL ATA {ch}"))
    return chunks


def parse_sop(text: str) -> list[dict]:
    starts = list(re.finditer(r"(\d+\.\d+)\s+卡片\s+(\d+)\s*[：:]\s*", text))
    chunks = []
    for i, m in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        num = m.group(2)
        # Title until "1. 头部"; drop English parentheticals mid-title
        tail = text[m.end() : m.end() + 160]
        tm = re.match(r"(.+?)(?=\s*1\.\s*头部|\s*1\.\s*章节|$)", tail)
        title_core = tm.group(1).strip() if tm else tail.strip()
        title_core = re.sub(r"\s*\([A-Za-z][^)]*\)", "", title_core)
        title_core = re.sub(r"\s*\([^)]*Pattern[^)]*\)", "", title_core, flags=re.I)
        title = f"卡片 {num}：{clean_title(title_core)}"
        body = text[m.start() : end].strip()
        major = m.group(1).split(".")[0]
        theme = {"2": "NOR", "3": "NAV", "4": "ABN", "5": "MEL"}.get(major, "SOP")
        cid = f"SOP-{theme}-{num}"
        chunks.append(make_chunk(i, cid, title, body, "SOP", theme, f"SOP {theme}"))
    return chunks


# ---------- lexicon (mirror extractLexFromChunks + materialize filter) ----------

def lex_trim(g: str) -> str:
    return LEX_EDGE.sub("", g or "")


def lex_noisy(t: str) -> bool:
    if not t or len(t) < 4:
        return False
    if "不可靠" in t:
        return False
    return bool(re.search(r"[的了是在与和]", t[1:-1]))


def lex_add(df: dict, term: str, w: int):
    if not term or not (2 <= len(term) <= 10):
        return
    if LEX_BAD.match(term):
        return
    if len(term) <= 2 and FILLER.match(term):
        return
    if re.search(r"[A-Za-z]", term):
        return
    if not HAN.fullmatch(term):
        return
    if lex_noisy(term):
        return
    df[term] = df.get(term, 0) + w


def extract_lex_from_chunks(chunks: list[dict]) -> tuple[dict, set]:
    df: dict[str, int] = {}
    titled: set[str] = set()
    for c in chunks:
        for title in (c.get("chT"), c.get("secT"), c.get("subT"), c.get("ld")):
            if not title:
                continue
            for x in HAN2_10.findall(title):
                lex_add(df, x, 8)
                titled.add(x)
            if c.get("k") == "kp" or c.get("kp") == 1:
                for run in HAN3.findall(title):
                    for n in range(min(6, len(run)), 2, -1):
                        for j in range(0, len(run) - n + 1):
                            g = lex_trim(run[j : j + n])
                            if len(g) >= 3:
                                lex_add(df, g, 6)
                                titled.add(g)
        t = (c.get("ld") or "") + " " + (c.get("t") or "")
        runs = HAN2P.findall(t)
        for s in runs:
            for n in range(min(8, len(s)), 2, -1):
                for j in range(0, len(s) - n + 1):
                    g = lex_trim(s[j : j + n])
                    if len(g) >= 3 and TECH_TAIL.search(g):
                        lex_add(df, g, 2)
            for n in range(min(8, len(s)), 3, -1):
                for j in range(0, len(s) - n + 1):
                    g2 = lex_trim(s[j : j + n])
                    if "不可靠" in g2 and (
                        TECH_TAIL.search(g2)
                        or re.search(r"空速|指示|速度|系统|程序|飞行|姿态", g2)
                        or g2 == "不可靠"
                    ):
                        lex_add(df, g2, 3)
                    if re.search(r"(?:记忆项目|记忆项|检查单|处置程序|应急程序|操作程序|非正常程序)$", g2):
                        lex_add(df, g2, 3)
    # synonyms for 不可靠
    for term in list(df.keys()):
        k = term.find("不可靠")
        if k > 0 and len(term) <= 8:
            syn = "不可靠" + term[:k] + term[k + 3 :]
            if 4 <= len(syn) <= 10:
                lex_add(df, syn, max(4, df.get(term, 0) // 2))
                titled.add(syn)
        if "空速" in term and "不可靠" in term:
            titled.add(term)
        if len(term) >= 4 and term.endswith("不可靠"):
            titled.add(term)
    return df, titled


def build_lexicon(manuals: dict[str, list[dict]]) -> dict:
    store_df: dict[str, int] = {}
    store_titled: dict[str, int] = {}
    sources: dict[str, int] = {}
    for name, chunks in manuals.items():
        df, titled = extract_lex_from_chunks(chunks)
        for term, w in df.items():
            store_df[term] = max(store_df.get(term, 0), w)
        for term in titled:
            store_titled[term] = 1
        sources[name] = 1
    for seed in LEX_SEEDS:
        store_titled[seed] = 1
        store_df[seed] = max(28, store_df.get(seed, 0))
    # materialize filter (drop English / weak)
    final_df = {}
    for term, w in store_df.items():
        if re.search(r"[A-Za-z]", term) or not HAN.fullmatch(term):
            continue
        if w < 2 and term not in store_titled:
            continue
        if len(term) == 2 and w < 4 and term not in store_titled:
            continue
        if lex_noisy(term) and term not in store_titled:
            continue
        final_df[term] = w
    titled_out = {t: 1 for t in store_titled if t in final_df or t in LEX_SEEDS}
    for seed in LEX_SEEDS:
        titled_out[seed] = 1
        final_df[seed] = max(28, final_df.get(seed, 0))
    return {
        "format": "manuals-lexicon",
        "v": 2,
        "replace": True,
        "builtFrom": "a330-card-kp-only",
        "exported": BUILT,
        "termCount": len(final_df),
        "df": final_df,
        "titled": titled_out,
        "sources": sources,
        "updated": f"{BUILT}T00:00:00.000Z",
    }


def main():
    specs = [
        ("FCTM.md", "A330-FCTM", "FCTM.md", parse_fctm),
        ("FCOM.md", "A330-FCOM", "FCOM.md", parse_fcom),
        ("QRH.md", "A330-QRH", "QRH.md", parse_qrh),
        ("MEL.md", "A330-MEL", "MEL.md", parse_mel),
        ("SOP.md", "A330-SOP", "SOP.md", parse_sop),
    ]
    all_chunks: dict[str, list[dict]] = {}
    report = []
    for fname, name, source, parser in specs:
        text = (UPLOAD / fname).read_text(encoding="utf-8")
        chunks = parser(text)
        if not chunks:
            raise SystemExit(f"No chunks parsed from {fname}")
        pack_obj = pack(name, source, chunks)
        out_path = OUT / f"{name}.manual.json"
        out_path.write_text(json.dumps(pack_obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        all_chunks[name] = chunks
        report.append(f"{name}: {len(chunks)} cards → {out_path.name}")
        print(report[-1])
        for c in chunks[:3]:
            print(f"  - {c['id']}: {c['secT'][:60]}")
        if len(chunks) > 3:
            print(f"  … +{len(chunks)-3} more")

    lex = build_lexicon(all_chunks)
    (OUT / "lexicon.json").write_text(json.dumps(lex, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"lexicon: termCount={lex['termCount']} sources={list(lex['sources'])}")

    # write brief conversion notes for coordinator
    notes = OUT / "tools" / "_last_convert_report.txt"
    notes.write_text("\n".join(report + [f"lexicon termCount={lex['termCount']}"]) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
